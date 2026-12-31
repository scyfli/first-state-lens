"""Official Delaware General Assembly roll calls, with each member's recorded vote.

Source: Delaware General Assembly, https://legis.delaware.gov (keyless), the feeds behind
  /Chambers/House/RollCall and /Chambers/Senate/RollCall
  List:  POST /json/RollCall/GetAllRollCallsByChamberId   (assemblyId, chamberId; 100 rows a page)
  Votes: POST /json/RollCall/GetRollCallVoteByRollCallId  (rollCallId)
License: public record of the State of Delaware.
Cadence: weekly. The newest pages of the list are read every run; sheets on file are read again on
  the schedule in due_again, or at once when their totals change.
Output: <out>/rolls-<session>.json and <out>/rolls-<session>-manifest.json

Neutrality: votes are copied as the legislature records them. Nothing here scores a member,
compares members, or labels a vote. The feed names members by the short name used on the
roll call sheet; its AssemblyMemberId is the same for everyone, so it is not used.

Run: python -m etl.sources.de_roll_calls --session 153 --out lawmakers/data
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import requests

from etl.sources.de_legis_bills import ms_date

BASE = "https://legis.delaware.gov"
LIST_URL = f"{BASE}/json/RollCall/GetAllRollCallsByChamberId"
VOTE_URL = f"{BASE}/json/RollCall/GetRollCallVoteByRollCallId"
UA = "FirstStateLens-ETL/0.1 (+https://firststatelens.com)"
MIN_INTERVAL = 2.0  # seconds between requests to the state site
PAGE_SIZES = (100, 87, 73, 61, 53)  # 100 is the most the server returns at once; see list_rolls
RECENT_PAGES = 3  # always read again, so a late correction is noticed
SAVE_EVERY = 50
CHAMBERS = {1: "Senate", 2: "House"}
SEATS = {"Senate": 21, "House": 41}
TOTALS = {"yes": "YesTotal", "no": "NoTotal", "not_voting": "NotVotingTotal",
          "absent": "AbsentTotal", "conflict": "ConflictTotal"}

CODES = {"Y": "yes", "N": "no", "NV": "not_voting", "A": "absent", "C": "conflict"}


class Client:
    def __init__(self, session: requests.Session | None = None, interval: float = MIN_INTERVAL):
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": UA, "X-Requested-With": "XMLHttpRequest"})
        self.interval, self.last = interval, 0.0

    def post(self, url: str, data: dict, attempts: int = 5) -> dict:
        error: Exception | None = None
        for n in range(attempts):
            time.sleep(max(0.0, self.last + self.interval - time.monotonic()))
            try:
                r = self.s.post(url, data=data, timeout=(10, 60))
                self.last = time.monotonic()
                if r.status_code == 200:
                    return r.json()
                error = RuntimeError(f"HTTP {r.status_code}")
                if r.status_code < 500 and r.status_code != 429:
                    break
            except (requests.RequestException, ValueError) as exc:
                self.last, error = time.monotonic(), exc
            if self.interval:
                time.sleep(2 ** n)
        raise RuntimeError(f"{url} {data}: {error}")


def parse_roll(row: dict) -> dict:
    return {
        "id": int(row["RollCallId"]),
        "chamber": CHAMBERS[int(row["ChamberId"])],
        "date": ms_date(row["TakenAtDateTime"]),
        "bill": (row.get("LegislationDisplayCode") or "").strip() or None,
        "legislation_id": row.get("LegislationId"),
        "type": (row.get("RollCallType") or "").strip() or None,
        "required": (row.get("VoteRequirementCode") or "").strip() or None,
        "result": (row.get("RollCallResultTypeName") or "").strip() or None,
        "totals": {k: None if row.get(f) is None else int(row[f]) for k, f in TOTALS.items()},
    }


def list_rolls(client: Client, session: int, on_file: dict[int, dict] | None = None) -> list[dict]:
    """Every roll call the state lists, newest pages first.

    The state sorts by time only, so votes taken at the same moment can swap places between two
    requests: one repeats, another is never shown. Rows are therefore counted by unique id, and
    the list is read again with other page breaks until that count equals the state's own total.
    Roll calls already on file count toward it, so a weekly run stops after the newest pages.
    """
    rolls: dict[int, dict] = dict(on_file or {})
    for chamber_id, chamber in CHAMBERS.items():
        have = {i for i, r in rolls.items() if r["chamber"] == chamber}
        for size in PAGE_SIZES:
            page, total = 1, None
            while total is None or (page - 1) * size < total:
                body = client.post(LIST_URL, {"assemblyId": session, "chamberId": chamber_id, "sort": "",
                                              "page": page, "pageSize": size, "group": "", "filter": ""})
                rows, total = body.get("Data") or [], int(body["Total"])
                if not rows and (page - 1) * size < total:
                    raise RuntimeError(f"{chamber}: page {page} is empty but more roll calls remain")
                for row in rows:
                    if int(row["AssemblyId"]) != session or int(row["ChamberId"]) != chamber_id:
                        raise RuntimeError(f"{chamber}: roll call {row['RollCallId']} is outside the request")
                    rolls[int(row["RollCallId"])] = parse_roll(row)
                    have.add(int(row["RollCallId"]))
                print(f"  {chamber}: {len(have)} of {total} found", flush=True)
                page += 1
                if len(have) == total and page > RECENT_PAGES:
                    break
            if len(have) >= total:
                break
        if len(have) != total:
            raise RuntimeError(f"{chamber}: {len(have)} roll calls found or on file, the state counts {total}")
    return sorted(rolls.values(), key=lambda r: (r["date"], r["id"]))


def parse_votes(roll: dict, body: dict) -> dict[str, str]:
    """{short name: the sheet's vote code}. Every kind of vote must add up to the official totals."""
    model = body.get("Model") or {}
    if not body.get("Success") or int(model.get("RollCallId") or 0) != roll["id"]:
        raise RuntimeError(f"roll call {roll['id']}: no vote sheet returned")
    return check_votes(roll, read_sheet(roll, model["AssemblyMemberVotes"]))


def read_sheet(roll: dict, entries: list[dict]) -> dict[str, str]:
    votes: dict[str, str] = {}
    for m in entries:
        name, code = (m.get("ShortName") or "").strip(), (m.get("SelectVoteTypeCode") or "").strip()
        if not name or code not in CODES:
            raise RuntimeError(f"roll call {roll['id']}: unreadable entry {name!r} {code!r}")
        if name in votes:
            raise RuntimeError(f"roll call {roll['id']}: {name} is listed twice")
        votes[name] = code
    return votes


def check_votes(roll: dict, votes: dict[str, str]) -> dict[str, str]:
    if not votes or None in roll["totals"].values():
        raise RuntimeError(f"roll call {roll['id']}: the sheet or its totals are empty")
    count = Counter(CODES.get(c, c) for c in votes.values())
    if {k: count[k] for k in roll["totals"]} != roll["totals"] or len(votes) != sum(roll["totals"].values()):
        raise RuntimeError(f"roll call {roll['id']}: sheet {dict(count)} does not match totals {roll['totals']}")
    if len(votes) > SEATS[roll["chamber"]]:
        raise RuntimeError(f"roll call {roll['id']}: {len(votes)} members in the {roll['chamber']}")
    return dict(sorted(votes.items()))


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def due_again(roll: dict, today: datetime.date) -> bool:
    """A correction can move one member's vote without changing the totals, so sheets are read again:
    every week for 30 days after the vote, then once every 12 weeks."""
    age = (today - datetime.date.fromisoformat(roll["date"])).days
    return age <= 30 or roll["id"] % 12 == today.isocalendar().week % 12


def pull(session: int, out: Path, client: Client, partial: Path | None = None, today: datetime.date | None = None) -> dict:
    """Fetch what is new, then write everything at once. `partial` keeps progress on a long first run."""
    target = out / f"rolls-{session}.json"
    today = today or datetime.date.today()
    known: dict[int, dict] = {}
    for source in (target, partial):
        if source and source.exists():
            known.update({r["id"]: r for r in json.loads(source.read_text(encoding="utf-8"))["rolls"]})
    kept = json.loads(target.read_text(encoding="utf-8"))["rolls"] if target.exists() else []
    published = {r["id"] for r in kept}
    bare = lambda r: {k: v for k, v in r.items() if k != "votes"}  # noqa: E731
    listed = json.loads(partial.read_text(encoding="utf-8")).get("listed", []) if partial and partial.exists() else []
    rolls = list_rolls(client, session, {r["id"]: bare(r) for r in [*listed, *kept]})
    if partial:
        write_json(partial, {"rolls": list(known.values()), "listed": rolls})
    done, unread, fetched = [], [], 0
    for roll in rolls:
        old = known.get(roll["id"])
        if old and old["totals"] == roll["totals"] and not (roll["id"] in published and due_again(roll, today)):
            done.append({**roll, "votes": check_votes(roll, old["votes"])})
            continue
        try:
            done.append({**roll, "votes": parse_votes(roll, client.post(VOTE_URL, {"rollCallId": roll["id"]}))})
        except RuntimeError as exc:
            if roll["id"] in published:
                raise RuntimeError(f"a roll call on file changed and could not be read again: {exc}") from exc
            unread.append({"id": roll["id"], "chamber": roll["chamber"], "bill": roll["bill"], "reason": str(exc)})
        fetched += 1
        if partial and fetched % SAVE_EVERY == 0:
            write_json(partial, {"rolls": done, "listed": rolls})
            print(f"  {len(done)} of {len(rolls)}", flush=True)
    if len(unread) > max(5, len(rolls) * 0.02):
        raise RuntimeError(f"{len(unread)} roll calls could not be read, first: {unread[0]}")
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write_json(target, {"session": session, "source": f"{BASE}/Chambers/House/RollCall", "rolls": done, "unread": unread})
    write_json(out / f"rolls-{session}-manifest.json", {
        "generated_at": now, "session": session, "source": {"name": "Delaware General Assembly roll calls",
        "house": f"{BASE}/Chambers/House/RollCall", "senate": f"{BASE}/Chambers/Senate/RollCall"},
        "row_counts": {"rolls": len(done), "unread": len(unread)}, "latest_roll": done[-1]["date"] if done else None})
    return {"rolls": len(done), "fetched": fetched, "unread": unread}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--session", type=int, required=True)
    p.add_argument("--out", type=Path, default=Path("lawmakers/data"))
    p.add_argument("--partial", type=Path, help="progress file for a long first run")
    a = p.parse_args(argv)
    print(json.dumps(pull(a.session, a.out, Client(), a.partial), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
