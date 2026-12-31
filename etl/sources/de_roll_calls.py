"""Official Delaware General Assembly roll calls, with each member's recorded vote.

Source: Delaware General Assembly, https://legis.delaware.gov (keyless), the feeds behind
  /Chambers/House/RollCall and /Chambers/Senate/RollCall
  List:  POST /json/RollCall/GetAllRollCallsByChamberId   (assemblyId, chamberId; 100 rows a page)
  Votes: POST /json/RollCall/GetRollCallVoteByRollCallId  (rollCallId)
License: public record of the State of Delaware.
Cadence: weekly. A roll call already in the output is not fetched again, unless its totals changed.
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
PAGE_SIZE = 100  # the most the server returns at once
SAVE_EVERY = 50
CHAMBERS = {1: "Senate", 2: "House"}
SEATS = {"Senate": 21, "House": 41}
TOTALS = {"yes": "YesTotal", "no": "NoTotal", "not_voting": "NotVotingTotal",
          "absent": "AbsentTotal", "conflict": "ConflictTotal"}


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
        "totals": {k: int(row.get(f) or 0) for k, f in TOTALS.items()},
    }


def list_rolls(client: Client, session: int) -> list[dict]:
    rolls: dict[int, dict] = {}
    for chamber_id, chamber in CHAMBERS.items():
        page, seen, total = 1, 0, None
        while total is None or seen < total:
            body = client.post(LIST_URL, {"assemblyId": session, "chamberId": chamber_id, "sort": "",
                                          "page": page, "pageSize": PAGE_SIZE, "group": "", "filter": ""})
            rows, total = body.get("Data") or [], int(body["Total"])
            if not rows and seen < total:
                raise RuntimeError(f"{chamber}: page {page} is empty but {total - seen} roll calls remain")
            for row in rows:
                if int(row["AssemblyId"]) != session or int(row["ChamberId"]) != chamber_id:
                    raise RuntimeError(f"{chamber}: roll call {row['RollCallId']} is outside the request")
                rolls[int(row["RollCallId"])] = parse_roll(row)
            seen, page = seen + len(rows), page + 1
            print(f"  {chamber}: {seen} of {total} listed", flush=True)
    return sorted(rolls.values(), key=lambda r: (r["date"], r["id"]))


def parse_votes(roll: dict, body: dict) -> dict[str, str]:
    """{short name: the sheet's vote code}. Yes and no must add up to the official totals."""
    model = body.get("Model") or {}
    if not body.get("Success") or int(model.get("RollCallId") or 0) != roll["id"]:
        raise RuntimeError(f"roll call {roll['id']}: no vote sheet returned")
    votes: dict[str, str] = {}
    for m in model["AssemblyMemberVotes"]:
        name, code = (m.get("ShortName") or "").strip(), (m.get("SelectVoteTypeCode") or "").strip()
        if not name or not code:
            continue
        if name in votes:
            raise RuntimeError(f"roll call {roll['id']}: {name} is listed twice")
        votes[name] = code
    count = Counter(votes.values())
    if (count["Y"], count["N"]) != (roll["totals"]["yes"], roll["totals"]["no"]):
        raise RuntimeError(f"roll call {roll['id']}: sheet {dict(count)} does not match totals {roll['totals']}")
    if len(votes) > SEATS[roll["chamber"]]:
        raise RuntimeError(f"roll call {roll['id']}: {len(votes)} members in the {roll['chamber']}")
    return dict(sorted(votes.items()))


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def pull(session: int, out: Path, client: Client, partial: Path | None = None) -> dict:
    """Fetch what is new, then write everything at once. `partial` keeps progress on a long first run."""
    target = out / f"rolls-{session}.json"
    known: dict[int, dict] = {}
    for source in (target, partial):
        if source and source.exists():
            known.update({r["id"]: r for r in json.loads(source.read_text(encoding="utf-8"))["rolls"]})
    prior = len(json.loads(target.read_text(encoding="utf-8"))["rolls"]) if target.exists() else 0
    rolls = list_rolls(client, session)
    if len(rolls) < prior * 0.95:
        raise RuntimeError(f"{len(rolls)} roll calls listed, {prior} on file; refusing to shrink the record")
    done, unread, fetched = [], [], 0
    for roll in rolls:
        old = known.get(roll["id"])
        if old and old["totals"] == roll["totals"]:
            done.append({**roll, "votes": old["votes"]})
            continue
        try:
            done.append({**roll, "votes": parse_votes(roll, client.post(VOTE_URL, {"rollCallId": roll["id"]}))})
        except RuntimeError as exc:
            unread.append({"id": roll["id"], "bill": roll["bill"], "reason": str(exc)})
        fetched += 1
        if partial and fetched % SAVE_EVERY == 0:
            write_json(partial, {"rolls": done})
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
