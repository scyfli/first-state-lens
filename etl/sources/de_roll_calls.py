"""Official Delaware General Assembly roll calls, with each member's recorded vote.

Source: Delaware General Assembly, https://legis.delaware.gov (keyless), the feeds behind
  /Chambers/House/RollCall and /Chambers/Senate/RollCall
  List:  POST /json/RollCall/GetAllRollCallsByChamberId   (assemblyId, chamberId; 100 rows a page)
  Votes: POST /json/RollCall/GetRollCallVoteByRollCallId  (rollCallId)
License: public record of the State of Delaware.
Cadence: weekly. The whole list is read every run; sheets on file are read again on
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
PAGE_SIZES = (100, 87, 73, 61)  # 100 is the most the server returns at once; see list_rolls
SAVE_EVERY = 50
CHAMBERS = {1: "Senate", 2: "House"}
SEATS = {"Senate": 21, "House": 41}
TOTALS = {"yes": "YesTotal", "no": "NoTotal", "not_voting": "NotVotingTotal",
          "absent": "AbsentTotal", "conflict": "ConflictTotal"}

SHEET_TOTALS = {"yes": "YesVoteCount", "no": "NoVoteCount", "not_voting": "NotVotingCount",
                "absent": "AbsentVoteCount", "conflict": "ConflictVoteCount"}
CODES = {"Y": "yes", "N": "no", "X": "not_voting", "A": "absent", "C": "conflict"}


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
        "bill": (row.get("LegislationDisplayText") or row.get("LegislationDisplayCode") or "").strip() or None,
        "legislation_id": row.get("LegislationId"),
        "type": (row.get("RollCallType") or "").strip() or None,
        "required": (row.get("VoteRequirementCode") or "").strip() or None,
        "result": (row.get("RollCallResultTypeName") or "").strip() or None,
        "totals": {k: None if row.get(f) is None else int(row[f]) for k, f in TOTALS.items()},
    }


def list_pass(client: Client, session: int, chamber_id: int, size: int) -> dict[int, dict]:
    """One full read of a chamber's list, by unique id. Every row the state counts must arrive."""
    chamber, found, seen, page, total = CHAMBERS[chamber_id], {}, 0, 1, None
    while total is None or seen < total:
        body = client.post(LIST_URL, {"assemblyId": session, "chamberId": chamber_id, "sort": "",
                                      "page": page, "pageSize": size, "group": "", "filter": ""})
        rows, total = body.get("Data") or [], int(body["Total"])
        if not rows and seen < total:
            raise RuntimeError(f"{chamber}: page {page} is empty but {total - seen} rows remain")
        for row in rows:
            if int(row["AssemblyId"]) != session or int(row["ChamberId"]) != chamber_id:
                raise RuntimeError(f"{chamber}: roll call {row['RollCallId']} is outside the request")
            found[int(row["RollCallId"])] = parse_roll(row)
        seen, page = seen + len(rows), page + 1
        print(f"  {chamber}: {seen} of {total} rows, {len(found)} roll calls", flush=True)
    return found


def list_rolls(client: Client, session: int) -> list[dict]:
    """Every roll call the state lists.

    The state's list repeats some House roll calls as identical rows, so its own total is higher
    than the number of roll calls and cannot prove the list complete. It also sorts by time only,
    so a vote could hide at a page break. The list is therefore read with different page breaks
    until a whole pass finds nothing new and misses nothing.
    """
    rolls: dict[int, dict] = {}
    for chamber_id, chamber in CHAMBERS.items():
        found: dict[int, dict] = {}
        for n, size in enumerate(PAGE_SIZES):
            latest = list_pass(client, session, chamber_id, size)
            if n and set(latest) == set(found):
                break
            found.update(latest)
        else:
            raise RuntimeError(f"{chamber}: no full read of the list agreed with the ones before it")
        rolls.update(latest)
    return sorted(rolls.values(), key=lambda r: (r["date"], r["id"]))


def open_sheet(client: Client, roll: dict) -> dict:
    body = client.post(VOTE_URL, {"rollCallId": roll["id"]})
    model = body.get("Model") or {}
    if not body.get("Success") or int(model.get("RollCallId") or 0) != roll["id"]:
        raise RuntimeError(f"roll call {roll['id']}: no vote sheet returned")
    return body


def with_sheet_totals(roll: dict, body: dict) -> dict:
    return {**roll, "totals": {k: int(body["Model"].get(f) or 0) for k, f in SHEET_TOTALS.items()}}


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
    seen = {k: count[k] for k in roll["totals"]}
    # The state also counts a member with a conflict of interest under "not voting" on some sheets.
    both = {**seen, "not_voting": seen["not_voting"] + seen["conflict"]}
    if roll["totals"] not in (seen, both) or len(votes) != sum(seen.values()):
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
    before = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {"rolls": []}
    kept, nameless = before["rolls"], {u["id"] for u in before.get("unnamed", []) if u.get("sheet") == "empty"}
    published = {r["id"] for r in kept}
    listed = json.loads(partial.read_text(encoding="utf-8")).get("listed") if partial and partial.exists() else None
    rolls = listed or list_rolls(client, session)
    gone = published - {r["id"] for r in rolls}
    if gone:
        raise RuntimeError(f"{len(gone)} roll calls on file are no longer listed; refusing to shrink the record: {sorted(gone)[:5]}")
    if partial:
        write_json(partial, {"rolls": list(known.values()), "listed": rolls})
    done, unread, unnamed, fetched = [], [], [], 0
    for roll in rolls:
        if not any(roll["totals"].values()) and roll["id"] not in published:
            # The list gives a result but no count. Only the sheet itself can say whether there are names.
            entry = {k: roll[k] for k in ("id", "chamber", "date", "bill", "result")} | {"sheet": "empty"}
            if roll["id"] in nameless and not due_again(roll, today):
                unnamed.append(entry)
                continue
            try:
                body = open_sheet(client, roll)
                fetched += 1
                if not body["Model"].get("AssemblyMemberVotes"):
                    unnamed.append(entry)
                else:
                    roll = with_sheet_totals(roll, body)
                    done.append({**roll, "votes": parse_votes(roll, body)})
            except RuntimeError as exc:
                unread.append({"id": roll["id"], "chamber": roll["chamber"], "bill": roll["bill"], "reason": str(exc)})
            continue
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
    write_json(target, {"session": session, "source": f"{BASE}/Chambers/House/RollCall", "rolls": done, "unread": unread, "unnamed": unnamed})
    write_json(out / f"rolls-{session}-manifest.json", {
        "generated_at": now, "session": session, "source": {"name": "Delaware General Assembly roll calls",
        "house": f"{BASE}/Chambers/House/RollCall", "senate": f"{BASE}/Chambers/Senate/RollCall"},
        "row_counts": {"rolls": len(done), "unread": len(unread), "unnamed": len(unnamed)}, "latest_roll": done[-1]["date"] if done else None})
    return {"rolls": len(done), "fetched": fetched, "unnamed": len(unnamed), "unread": unread}


def reread(session: int, out: Path, client: Client, today: datetime.date | None = None) -> dict:
    """For a session that has ended: no new roll calls, so only read the sheets that are due again."""
    target, today = out / f"rolls-{session}.json", today or datetime.date.today()
    data, read, changed = json.loads(target.read_text(encoding="utf-8")), 0, 0
    for i, roll in enumerate(data["rolls"]):
        if not due_again(roll, today):
            continue
        body = open_sheet(client, roll)
        fresh = with_sheet_totals(roll, body)
        fresh["votes"] = parse_votes(fresh, body)
        read, changed = read + 1, changed + (fresh["votes"] != roll["votes"])
        data["rolls"][i] = fresh
    if changed:
        write_json(target, data)
    return {"reread": read, "changed": changed}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--session", type=int, required=True)
    p.add_argument("--out", type=Path, default=Path("lawmakers/data"))
    p.add_argument("--partial", type=Path, help="progress file for a long first run")
    p.add_argument("--reread", action="store_true", help="session has ended: only re-read sheets that are due")
    a = p.parse_args(argv)
    if a.reread:
        print(json.dumps(reread(a.session, a.out, Client())))
        return 0
    print(json.dumps(pull(a.session, a.out, Client(), a.partial), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
