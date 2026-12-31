"""Seated members of the Delaware General Assembly: seat, service, committees, public office contact.

Source: Delaware General Assembly, https://legis.delaware.gov (keyless)
  Rosters: POST /json/House/GetRepresentatives and /json/Senate/GetSenators
  Member:  GET  /LegislatorDetail?personId=<id>
License: public record of the State of Delaware.
Cadence: weekly.
Output: <out>/members.json and <out>/members-manifest.json

Privacy: from the contact block only the Legislative Hall phone and a @delaware.gov email are
read. Any other address, phone or email on the page is dropped in memory and never written.

Neutrality: every member gets the same fields in the same order. Missing values stay null, and
the page says so in words.

Run: python -m etl.sources.de_members --out lawmakers/data
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import re
import sys
import time
from pathlib import Path

import requests

from etl.sources.de_roll_calls import BASE, MIN_INTERVAL, SEATS, UA, write_json

ROSTERS = {"Senate": f"{BASE}/json/Senate/GetSenators", "House": f"{BASE}/json/House/GetRepresentatives"}
MEMBER_URL = f"{BASE}/LegislatorDetail?personId={{}}"
PARTY = {"D": "Democratic", "R": "Republican", "I": "Independent"}
ROLE = {"Senate": "Senator", "House": "Representative"}


def text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).replace("\xa0", " ").strip()


def parse_page(page: str) -> dict:
    # The site footer has its own phone and email, so only the member's contact block is searched.
    found = re.search(r'assembly-member__contact(.*?)Legislative Service</h3>', page, re.S)
    contact = found.group(1) if found else ""
    phone = re.search(r"Leghall Phone:\s*</span>\s*<span>\s*(\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4})\s*</span>", contact)
    email = re.search(r'href="mailto:([A-Za-z0-9._\'-]+@delaware\.gov)"', contact)
    service = re.search(r"Legislative Service</h3>(.*?)</section>", page, re.S)
    lines = [text(p) for p in re.findall(r"<p>(.*?)</p>", service.group(1), re.S)] if service else []
    block = re.search(r'>\s*Committees\s*</h3>\s*<ul class="content-list">(.*?)</ul>', page, re.S)
    committees = [{"id": int(i), "name": text(n), "role": text(r)} for i, n, r in re.findall(
        r'<li>\s*<a href="/CommitteeDetail/(\d+)">(.*?)</a>\s*,\s*([^<]+)</li>', block.group(1) if block else "", re.S)]
    return {"phone": phone.group(1) if phone else None, "email": email.group(1) if email else None,
            "service": [s for s in lines if s], "committees": committees}


def parse_row(row: dict, chamber: str) -> dict:
    return {"person_id": int(row["PersonId"]), "chamber": chamber, "district": int(row["DistrictNumber"]),
            "name": re.sub(r"\s+", " ", row["PersonFullName"]).strip(), "last_name": row["PersonLastName"].strip(),
            "first_name": row["PersonFirstName"].strip(), "party": PARTY[row["PartyCode"]],
            "source": MEMBER_URL.format(int(row["PersonId"]))}


class Site:
    def __init__(self, interval: float = MIN_INTERVAL):
        self.s, self.interval, self.last = requests.Session(), interval, 0.0
        self.s.headers["User-Agent"] = UA

    def ask(self, method: str, url: str, **kw) -> requests.Response:
        error: Exception | None = None
        for n in range(5):
            time.sleep(max(0.0, self.last + self.interval - time.monotonic()))
            try:
                r = self.s.request(method, url, timeout=(10, 60), **kw)
                self.last = time.monotonic()
                r.raise_for_status()
                return r
            except requests.RequestException as exc:
                self.last, error = time.monotonic(), exc
                time.sleep(2 ** n)
        raise RuntimeError(f"{url}: {error}")

    def roster(self, chamber: str) -> list[dict]:
        body = self.ask("POST", ROSTERS[chamber], data={"sort": "", "page": 1, "pageSize": 100, "group": "", "filter": ""},
                        headers={"X-Requested-With": "XMLHttpRequest"}).json()
        return body["Data"]

    def page(self, person_id: int) -> tuple[str, str]:
        r = self.ask("GET", MEMBER_URL.format(person_id))
        return r.url, r.text


def pull(out: Path, site) -> dict:
    members, session = [], None
    for chamber, seats in SEATS.items():
        rows = [r for r in site.roster(chamber) if r.get("PersonId")]
        if not seats - 3 <= len(rows) <= seats:
            raise RuntimeError(f"{chamber}: {len(rows)} members listed for {seats} seats")
        for row in rows:
            m = parse_row(row, chamber)
            url, page = site.page(m["person_id"])
            found = re.search(r"/AssemblyMember/(\d+)/", url)
            if not found or m["last_name"].split()[-1].lower() not in html.unescape(page).lower():
                raise RuntimeError(f"{m['name']}: the member page did not open ({url})")
            session = max(session or 0, int(found.group(1)))
            members.append({**m, **parse_page(page)})
    seen = [(m["chamber"], m["district"]) for m in members]
    if len(set(seen)) != len(seen):
        raise RuntimeError("two members are listed for one seat")
    if sum(bool(m["service"]) for m in members) < len(members) * 0.8:
        raise RuntimeError("service years are missing for most members; the page layout may have changed")
    members.sort(key=lambda m: (m["chamber"] != "Senate", m["district"]))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write_json(out / "members.json", {"session": session, "members": members})
    write_json(out / "members-manifest.json", {"generated_at": now, "session": session, "source": {
        "name": "Delaware General Assembly", "url": BASE}, "row_counts": {"members": len(members),
        "with_committees": sum(bool(m["committees"]) for m in members)}})
    return {"session": session, "members": len(members), "with_committees": sum(bool(m["committees"]) for m in members)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, default=Path("lawmakers/data"))
    print(json.dumps(pull(p.parse_args(argv).out, Site())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
