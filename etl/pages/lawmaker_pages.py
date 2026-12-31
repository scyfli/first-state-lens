"""Generate one page per seated Delaware lawmaker, and the list page.

Reads   lawmakers/data/members.json          seated members (etl.sources.de_members)
        lawmakers/data/rolls-<session>.json  official roll calls (etl.sources.de_roll_calls)
        bill-tracker/data/bills-<session>.json  bills and their first listed sponsor
        offices/data/registry.json           display names, terms, next election
Writes  lawmakers/index.html
        lawmakers/<name>/index.html          62 pages, same fields in the same order
        lawmakers/data/<chamber>-<session>.json  the vote list the page search reads
        sitemap.xml                          only between LAWMAKERS:START and LAWMAKERS:END

Neutrality: no scores, rankings, comparisons or party colors. The vote rows shown before anyone
searches are the most recent ones, by date. A member who cannot be matched to exactly one name on
the roll call sheets stops the run; votes are never guessed.

Run:  python3 -m etl.pages.lawmaker_pages
"""

from __future__ import annotations

import datetime
import html
import json
import re
import shutil
import sys
import unicodedata
from collections import Counter
from pathlib import Path

from etl.pages import candidate_pages as cp

ROOT = Path(__file__).resolve().parents[2]
SITE = "https://firststatelens.com"
GLOSSARY = "https://legis.delaware.gov/Resources/GlossaryOfTerms"
ISSUES = "https://github.com/scyfli/first-state-lens/issues"
VOTES = {"Y": "Yes", "N": "No", "A": "Absent", "X": "Not voting", "C": "Conflict"}
ROLE = {"Senate": "State Senator", "House": "State Representative"}
SHOWN = 12
SESSION_END_YEAR = lambda s: 1720 + 2 * s  # noqa: E731  the 153rd ran 2025 and 2026
e = lambda s: html.escape(str(s), quote=True)  # noqa: E731

STYLE = """<style>
  .crumbs { font-size: 15px; color: var(--muted); margin-bottom: 18px; }
  .crumbs a, .fact a, .src a, .facts a { color: var(--ink); }
  .facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 0 28px; margin: 0; }
  .facts div { padding: 12px 0; border-bottom: 1px solid var(--line); }
  .facts dt { font-size: 15px; color: var(--muted); }
  .facts dd { margin: 2px 0 0; font-size: 17px; font-weight: 600; overflow-wrap: anywhere; }
  .fact { font-size: 17px; line-height: 1.6; max-width: 860px; margin: 0 0 14px; }
  .src { font-size: 15px; color: var(--muted); margin-top: 12px; max-width: 860px; }
  .tally { display: flex; flex-wrap: wrap; gap: 10px 34px; margin: 0 0 20px; padding: 0; list-style: none; }
  .tally b { display: block; font-size: 32px; line-height: 1.1; font-weight: 800; font-variant-numeric: tabular-nums; }
  .tally span { font-size: 15px; color: var(--muted); }
  .find { display: flex; flex-wrap: wrap; gap: 12px 18px; align-items: end; margin-bottom: 14px; }
  .find label { display: grid; gap: 4px; font-size: 15px; font-weight: 600; }
  .find .wide { flex: 1 1 280px; }
  .find input[type=search], .find select { width: 100%; min-height: 46px; padding: 8px 12px; border: 2px solid var(--ink); border-radius: 10px; background: #fff; color: var(--ink); }
  .find .check { display: flex; align-items: center; gap: 8px; min-height: 46px; font-weight: 400; font-size: 16px; }
  .find .check input { width: 20px; height: 20px; }
  .more { min-height: 46px; margin-top: 14px; padding: 8px 18px; border: 2px solid var(--ink); border-radius: 10px; background: #fff; color: var(--ink); font-weight: 700; cursor: pointer; }
  .vote { white-space: nowrap; font-weight: 700; color: var(--ink); }
  .sub { display: block; font-size: 15px; color: var(--muted); }
  .people { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 290px), 1fr)); gap: 0 28px; }
  .people a { display: grid; grid-template-columns: 46px 1fr; gap: 12px; align-items: center; padding: 11px 0; border-bottom: 1px solid var(--line); color: var(--ink); text-decoration: none; }
  .people a:hover b { text-decoration: underline; }
  .people i { font-style: normal; font-weight: 800; font-size: 19px; color: var(--sign); text-align: center; border: 2px solid var(--sign); border-radius: 8px; padding: 5px 0 2px; }
  .people span { font-size: 15px; color: var(--muted); display: block; }
  .pager { display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; font-size: 16px; }
  .pager a { color: var(--ink); }
  @media (max-width: 640px) {
    .stack thead { display: none; }
    .stack, .stack tbody, .stack tr, .stack td, .stack th { display: block; width: 100%; }
    .stack tr { border-bottom: 1px solid var(--line); padding: 10px 0; }
    .stack td, .stack tbody th { border: 0; padding: 2px 0; }
    .stack td[data-k]::before { content: attr(data-k) ": "; color: var(--muted); font-weight: 400; }
  }
</style>"""


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def slugify(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"['\".]", "", plain.lower())).strip("-")


def sheet_name(member: dict, names: set[str]) -> str | None:
    """The member's name as the roll call sheets print it, or None if they are not on them.

    Sheets use the last name, with an initial or a first name in front when two members share it.
    """
    last, first = member["last_name"].lower(), member["first_name"].lower()
    hits = []
    for name in names:
        low = name.lower()
        if low == last:
            hits.append(name)
        elif low.endswith(" " + last):
            front = low[:-len(last)].strip().rstrip(".")
            if front == first or (len(front) == 1 and first.startswith(front)):
                hits.append(name)
    if len(hits) > 1:
        raise RuntimeError(f"{member['name']}: more than one name on the sheets fits: {sorted(hits)}")
    return hits[0] if hits else None


SPAN = re.compile(r"(House|Senate)(?: of Representatives)?,?\s+(?:[A-Z][a-z]+ \d{1,2}, |\d{1,2}/\d{1,2}/)?(\d{4})\s*(?:-|to)\s*(\d{4}|present)", re.I)


def service_lines(member: dict) -> list[str]:
    """The state's service text, one line per post. It has no fixed format."""
    lines = [part.strip() for s in member["service"] for part in
             re.split(r"\s+(?=State Senate|House of|(?:Senate |House )?(?:Majority|Minority))(?<!Senate )(?<!House )", s)]
    return [s for s in lines if re.search(r"\d{4}", s)]


def served_in(member: dict, session: int, sponsored: bool, chamber: str) -> bool | None:
    """Whether the member sat in the given chamber in the session's last year.

    Uses the state's service line. When it gives no years, the member's own
    state ID on a bill from that session is the evidence.
    """
    # None: the line starts in the session's last year. That is either someone who joined late in the
    # session or someone elected that November for the next one, and the line alone cannot say.
    year, spans = SESSION_END_YEAR(session), []
    for line in service_lines(member):
        spans += [(m.group(1).title(), int(m.group(2)), 9999 if m.group(3).lower() == "present" else int(m.group(3))) for m in SPAN.finditer(line)]
    if spans:
        if any(c == chamber and start < year <= end for c, start, end in spans):
            return True
        return None if sponsored and any(c == chamber and start == year for c, start, end in spans) else False
    return sponsored


def assemble(members: dict, registry: dict, rolls: dict[int, dict], bills: dict[int, dict]) -> list[dict]:
    offices = {o["id"]: o for o in registry["offices"] if o["level"] == "general-assembly"}
    titles = {b["legislation_id"]: b for s in bills.values() for b in s["bills"]}
    by_number = {(s, re.match(r"[A-Z]+ \d+", b["number"]).group()): b for s, f in bills.items() for b in f["bills"] if re.match(r"[A-Z]+ \d+(?! for)", b["number"])}

    def title(roll: dict, session: int) -> str:
        """The bill's short title. An amendment has none of its own, so it gets its bill's."""
        bill = titles.get(roll["legislation_id"])
        if not bill:
            parent = re.search(r"([A-Z]+ \d+)(?: w/.*)?$", roll["bill"] or "")
            bill = by_number.get((session, parent.group(1))) if parent else None
        return (bill or {}).get("short_title") or (bill or {}).get("title") or ""

    people = []
    for m in members["members"]:
        office = offices[f"state-{m['chamber'].lower()}-{m['district']}"]
        holder = office.get("holder") or {}
        if m["last_name"].lower() not in holder.get("name", "").lower():
            raise RuntimeError(f"{m['chamber']} {m['district']}: roster says {m['name']}, office registry says {holder.get('name')}")
        p = {**m, "display": holder["name"], "slug": slugify(holder["name"]), "next_election": office["next_election"], "sessions": []}
        for session in sorted(rolls, reverse=True):
            # Some members moved from one chamber to the other, so both are looked at.
            for chamber in sorted(ROLE, key=lambda c: c != m["chamber"]):
                calls = [r for r in rolls[session]["rolls"] if r["chamber"] == chamber]
                if not calls:
                    continue
                sheet = sheet_name(m, {n for r in calls for n in r["votes"]})
                sponsored = [b for b in bills.get(session, {"bills": []})["bills"]
                             if re.search(rf"personId={m['person_id']}$", b.get("sponsor_url") or "")]
                served = served_in(m, session, any(b["chamber"] == chamber for b in sponsored), chamber)
                if not sheet and not served and chamber != m["chamber"]:
                    continue
                if served is not None and bool(sheet) != served:
                    raise RuntimeError(f"{m['name']}: {chamber}, service {m['service']} and roll call name {sheet!r} disagree for {session}")
                votes = [{**r, "vote": r["votes"][sheet], "title": title(r, session)}
                         for r in reversed(calls) if sheet and sheet in r["votes"]]
                unknown = {v["vote"] for v in votes} - set(VOTES)
                if unknown:
                    raise RuntimeError(f"unknown vote codes {unknown}")
                p["sessions"].append({"session": session, "chamber": chamber, "sheet": sheet, "held": len(calls), "unread": sum(u["chamber"] == chamber for u in rolls[session].get("unread", [])), "unnamed": sum(u["chamber"] == chamber for u in rolls[session].get("unnamed", [])), "votes": votes,
                                      "bills": sorted(sponsored, key=lambda b: (b["introduced"], b["order"]), reverse=True) if session in bills else None})
        people.append(p)
    slugs = Counter(p["slug"] for p in people)
    if max(slugs.values()) > 1:
        raise RuntimeError(f"two members share a page name: {slugs.most_common(1)}")
    return people


def bill_link(number: str, legislation_id: int | None) -> str:
    if not legislation_id:
        return e(number)
    return f'<a href="https://legis.delaware.gov/BillDetail?LegislationId={legislation_id}" rel="noopener">{e(number)}</a>'


def totals_words(t: dict) -> str:
    return f"{t['yes']} yes, {t['no']} no"


def votes_section(p: dict, s: dict) -> str:
    n, chamber = ordinal(s["session"]), s["chamber"]
    count = Counter(v["vote"] for v in s["votes"])
    order = ["Y", "N", "X", "A", "C"]
    labels = {"Y": "Yes", "N": "No", "X": "Not voting", "A": "Absent", "C": "Conflict of interest"}
    tally = "".join(f"<li><b>{count[c]:,}</b><span>{labels[c]}</span></li>" for c in order)
    off = s["held"] - len(s["votes"])
    missing = f" {e(p['display'])} is not on the sheet for the other {off:,}." if off else ""
    unnamed = (f" The state lists {s['unnamed']:,} other {chamber} roll calls with no count and no names, so nobody's vote on those can be shown." if s["unnamed"] else "")
    unread = (f" {s['unread']:,} more could not be read from the state's site and are not counted here." if s["unread"] else "")
    rows = "".join(
        f'<tr><th scope="row">{bill_link(v["bill"] or "No bill number", v["legislation_id"])}<span class="sub">{e(v["title"])}</span></th>'
        f'<td data-k="Vote" class="vote">{VOTES[v["vote"]]}</td><td data-k="Result">{e(v["result"] or "Not listed")}<span class="sub">{totals_words(v["totals"])}</span></td>'
        f'<td data-k="Date">{cp.nice_date(v["date"])}</td></tr>' for v in s["votes"][:SHOWN])
    sid, moved = s["session"], f", as a {ROLE[chamber]}" if chamber != p["chamber"] else ""
    return f"""  <section class="section" aria-labelledby="votes-{sid}-{chamber.lower()}">
    <div class="section-head"><h2 class="section-title" id="votes-{sid}-{chamber.lower()}">Votes in the {n} General Assembly{moved}</h2></div>
    <p class="fact">We have {s['held']:,} recorded {chamber} votes from {SESSION_END_YEAR(sid) - 1} and {SESSION_END_YEAR(sid)}. {e(p['display'])} is on the sheet for {len(s['votes']):,} of them.{missing}{unread}{unnamed}</p>
    <ul class="tally">{tally}</ul>
    <div data-votes="/lawmakers/data/{chamber.lower()}-{sid}.json" data-member="{e(p['slug'])}">
      <div class="find" hidden>
        <label class="wide">Search these votes by bill number or subject<input type="search" autocomplete="off" placeholder="HB 4, schools, housing"></label>
        <label>Vote<select><option value="">All votes</option><option value="Y">Yes</option><option value="N">No</option><option value="X">Not voting</option><option value="A">Absent</option><option value="C">Conflict of interest</option></select></label>
        <label class="check"><input type="checkbox">Only votes where someone voted no</label>
      </div>
      <p class="src" role="status">The {min(SHOWN, len(s['votes']))} most recent votes, newest first.</p>
      <div class="panel" tabindex="0" role="region" aria-label="Votes table">
        <table class="data-table stack"><thead><tr><th scope="col">Bill</th><th scope="col">Vote</th><th scope="col">Result</th><th scope="col">Date</th></tr></thead><tbody>{rows}</tbody></table>
      </div>
      <button type="button" class="more" hidden>Show more votes</button>
    </div>
    <p class="src">Source: <a href="https://legis.delaware.gov/Chambers/{chamber}/RollCall" rel="noopener">Delaware General Assembly, {chamber} voting record</a>, through {cp.nice_date(max(v['date'] for v in s['votes']))}. Voice votes are not recorded by name, so they are not here.</p>
  </section>
"""


def bills_section(p: dict, s: dict) -> str:
    n = ordinal(s["session"])
    row = lambda b: (f'<tr><th scope="row">{bill_link(b["number"], b["legislation_id"])}<span class="sub">{e(b["short_title"] or b["title"])}</span></th>'  # noqa: E731
                     f'<td data-k="Status">{e(b["status"])}</td><td data-k="Introduced">{cp.nice_date(b["introduced"])}</td></tr>')
    top = "<thead><tr><th scope=\"col\">Bill or resolution</th><th scope=\"col\">Status</th><th scope=\"col\">Introduced</th></tr></thead>"
    bills = s["bills"]
    if not bills:
        body = f'<p class="fact">The legislature lists no bill or resolution from the {n} with {e(p["display"])} as the first sponsor.</p>'
    else:
        rest = bills[SHOWN:]
        more = (f'<details><summary class="more">Show the other {len(rest)}</summary><table class="data-table stack"><caption>The rest, newest first</caption>{top}<tbody>'
                f'{"".join(map(row, rest))}</tbody></table></details>') if rest else ""
        body = (f'<p class="fact">{e(p["display"])} is the first sponsor listed on {len(bills)} {"bill or resolution" if len(bills) == 1 else "bills and resolutions"}. Newest first.</p>'
                f'<div class="panel" tabindex="0" role="region" aria-label="Sponsored bills table"><table class="data-table stack">{top}<tbody>{"".join(map(row, bills[:SHOWN]))}</tbody></table>{more}</div>')
    return f"""  <section class="section" aria-labelledby="bills-{s['session']}">
    <div class="section-head"><h2 class="section-title" id="bills-{s['session']}">Bills sponsored in the {n}</h2></div>
    {body}
    <p class="src">Source: <a href="https://legis.delaware.gov/AllLegislation" rel="noopener">Delaware General Assembly, all legislation</a>. Status words are the legislature's own; its <a href="{GLOSSARY}" rel="noopener">glossary</a> explains them. Bills where this member is an additional sponsor or co-sponsor are on the legislature's site.</p>
  </section>
"""


def page_head(title: str, desc: str, path: str, crumbs: list[tuple[str, str]]) -> str:
    return cp.head(title, desc, path, crumbs).replace(cp.STYLE, STYLE)


def foot(script: bool) -> str:
    tag = '\n<script src="/assets/lawmaker-votes.js" defer></script>\n' if script else "\n"
    return f"""  </main>

  <footer class="site-footer">
    <div class="footer-links">
      <a href="/lawmakers/">All 62 lawmakers</a>
      <a href="/bill-tracker/">Bill tracker</a>
      <a href="/my-delaware/">Find your district by address</a>
      <a href="{ISSUES}" rel="noopener">Report a mistake</a>
      <a href="/">First State Lens home</a>
    </div>
    <div>First State Lens is a FirmSide AI Civic Analytics Lab project. Nonpartisan. Every figure is sourced to a public record. We show you the data; you decide.</div>
  </footer>

</div>
{tag}</body>
</html>
"""


def member_page(p: dict, before: dict | None, after: dict | None, current: int) -> str:
    seat = f"{p['chamber']} District {p['district']}"
    path = f"/lawmakers/{p['slug']}/"
    title = f"{p['display']}, Delaware {ROLE[p['chamber']]}: votes and bills"
    desc = f"How {p['display']}, {ROLE[p['chamber']]} for District {p['district']}, voted in the Delaware General Assembly, plus bills sponsored, committees and office contact."
    head = page_head(title, desc, path, [("First State Lens", "/"), ("Lawmakers", "/lawmakers/"), (p["display"], path)])
    phone = f'<a href="tel:+1{re.sub(r"[^0-9]", "", p["phone"])}">{e(p["phone"])}</a>' if p["phone"] else 'Not listed. Legislative Hall: <a href="tel:+13027444114">302-744-4114</a>'
    email = f'<a href="mailto:{e(p["email"])}">{e(p["email"])}</a>' if p["email"] else "Not listed"
    facts = [("Seat", e(seat)), ("Party", e(p["party"])), ("Years of service", "<br>".join(e(s.replace(" - ", " to ")) for s in service_lines(p)) or "The state does not list them"),
             ("Next election for this seat", str(p["next_election"])), ("Office phone at Legislative Hall", phone), ("Office email", email)]
    dl = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)
    if p["committees"]:
        committees = "<ul class=\"people\">" + "".join(
            f'<li><a style="grid-template-columns:1fr" href="https://legis.delaware.gov/CommitteeDetail/{c["id"]}" rel="noopener"><div><b>{e(c["name"])}</b><span>{e(c["role"])}</span></div></a></li>' for c in p["committees"]) + "</ul>"
    else:
        committees = f'<p class="fact">The legislature lists no committees for {e(p["display"])} in the {ordinal(current)} General Assembly yet.</p>'
    voted = [s for s in p["sessions"] if s["votes"]]
    if voted:
        last = {s["session"]: s for s in voted}  # bills are per session, so they follow its last vote section
        record = "".join(votes_section(p, s) + (bills_section(p, s) if s["bills"] is not None and last[s["session"]] is s else "") for s in voted)
    else:
        record = f"""  <section class="section" aria-labelledby="votes-none">
    <div class="section-head"><h2 class="section-title" id="votes-none">Votes and bills</h2></div>
    <p class="fact">{e(p['display'])} is not on any roll call sheet from the {ordinal(current - 1)} General Assembly, which met in {SESSION_END_YEAR(current - 1) - 1} and {SESSION_END_YEAR(current - 1)}, so there is no voting record to show yet. Votes in the {ordinal(current)} will appear here after they are recorded.</p>
  </section>
"""
    pager = "".join(f'<a href="/lawmakers/{x["slug"]}/">{label}: {e(x["display"])}, District {x["district"]}</a>' for label, x in (("Previous", before), ("Next", after)) if x)
    district = f"/candidates/state-{p['chamber'].lower()}/district-{p['district']}/"
    return head + f"""  <div class="title-block">
    <span class="title-eyebrow">{ROLE[p['chamber']]} · District {p['district']}</span>
    <h1 class="title-h1">{e(p['display'])}</h1><p class="section-meta">Updated <!--DATE--></p>
    <p class="title-sub">Votes, bills, committees and office contact for the member who represents {seat} in the Delaware General Assembly.</p>
  </div>

  <section class="section" aria-labelledby="glance">
    <div class="section-head"><h2 class="section-title" id="glance">At a glance</h2></div>
    <dl class="facts">{dl}</dl>
    <p class="src">Source: <a href="{e(p['source'])}" rel="noopener">the member's page at the Delaware General Assembly</a>. See the <a href="{district}">district's 2026 election record</a>. Not sure this is your district? <a href="/my-delaware/">Look it up by address</a>.</p>
  </section>

  <section class="section" aria-labelledby="committees">
    <div class="section-head"><h2 class="section-title" id="committees">Committees in the {ordinal(current)} General Assembly</h2></div>
    {committees}
  </section>

{record}
  <section class="section" aria-labelledby="method">
    <div class="section-head"><h2 class="section-title" id="method">How to read this page</h2></div>
    <p class="fact">Every lawmaker's page has the same fields in the same order. We do not score, rank or compare members, and we do not label any vote good or bad. A bill can come up for more than one vote, and a count of votes does not say how much work a member does. Someone who joined partway through a session is on fewer sheets. We leave out home addresses and personal phone numbers.</p>
    <p class="fact">The General Assembly is the authority. If this page and its record differ, the state is right and we fix this page. <a href="{ISSUES}" rel="noopener">Report a mistake</a>.</p>
  </section>

  <nav class="pager" aria-label="Other districts">{pager}</nav>
""" + foot(bool(voted))


def index_page(people: list[dict], current: int) -> str:
    crumbs = [("First State Lens", "/"), ("Lawmakers", "/lawmakers/")]
    head = page_head("Delaware lawmakers: every State Senator and Representative",
                     "All 62 members of the Delaware General Assembly by district, each with recorded votes, sponsored bills, committees and office contact.", "/lawmakers/", crumbs)
    blocks = ""
    for chamber, title in (("Senate", "State Senate"), ("House", "State House of Representatives")):
        rows = [p for p in people if p["chamber"] == chamber]
        items = "".join(f'<li><a href="/lawmakers/{p["slug"]}/"><i aria-hidden="true">{p["district"]}</i><div><b>{e(p["display"])}</b><span>District {p["district"]}, {e(p["party"])}</span></div></a></li>' for p in rows)
        blocks += f"""  <section class="section" aria-labelledby="{chamber.lower()}">
    <div class="section-head"><h2 class="section-title" id="{chamber.lower()}">{title}</h2></div>
    <ul class="people">{items}</ul>
  </section>
"""
    return head + f"""  <div class="title-block">
    <h1 class="title-h1">Delaware lawmakers</h1><p class="section-meta">Updated <!--DATE--></p>
    <p class="title-sub">Pick a member to see how they voted, the bills they sponsored, their committees and how to reach their office. Don't know your district? <a href="/my-delaware/">Look it up by address</a>.</p>
  </div>

{blocks}
  <section class="section" aria-labelledby="method">
    <div class="section-head"><h2 class="section-title" id="method">About these pages</h2></div>
    <p class="fact">Members are listed by district number, as seated in the {ordinal(current)} General Assembly. Votes come from the legislature's own roll call sheets. We do not score, rank or compare members. For vote totals side by side, see the <a href="/votes/">vote count table</a>. It comes from Open States, which counts a different set of votes, so its totals will not match these pages. For every bill, see the <a href="/bill-tracker/">bill tracker</a>.</p>
    <p class="src">Source: <a href="https://legis.delaware.gov/" rel="noopener">Delaware General Assembly</a>.</p>
  </section>
""" + foot(False)


def vote_files(people: list[dict], rolls: dict[int, dict]) -> dict[str, dict]:
    """One file per chamber and session: the vote list, and one code per vote for each member."""
    out = {}
    for session in rolls:
        for chamber in ROLE:
            members = {p["slug"]: s for p in people for s in p["sessions"] if s["session"] == session and s["chamber"] == chamber}
            calls = [r for r in reversed(rolls[session]["rolls"]) if r["chamber"] == chamber]
            if not calls or not members:
                continue
            title = {v["id"]: v["title"] for s in members.values() for v in s["votes"]}
            out[f"{chamber.lower()}-{session}.json"] = {
                "rolls": [[r["date"], r["bill"], title.get(r["id"], ""), r["result"], r["totals"]["yes"], r["totals"]["no"], r["legislation_id"]] for r in calls],
                "votes": {slug: [r["votes"].get(s["sheet"], "") for r in calls] for slug, s in sorted(members.items()) if s["sheet"]}}
    return out


def dated(path: Path, text: str, today: str) -> tuple[str, str]:
    """Keep the page's date unless its content changed."""
    stamp = lambda d: f'<time datetime="{d}">{cp.nice_date(d)}</time>'  # noqa: E731
    if path.exists():
        old = path.read_text(encoding="utf-8")
        m = re.search(r'Updated <time datetime="(\d{4}-\d\d-\d\d)">', old)
        if m and text.replace("<!--DATE-->", stamp(m.group(1))) == old:
            return old, m.group(1)
    return text.replace("<!--DATE-->", stamp(today)), today


def update_sitemap(root: Path, dates: dict[str, str]) -> None:
    path = root / "sitemap.xml"
    s = path.read_text(encoding="utf-8")
    block = "  <!-- LAWMAKERS:START -->\n" + "".join(
        f"  <url><loc>{SITE}{p}</loc><lastmod>{d}</lastmod><priority>{'0.8' if p == '/lawmakers/' else '0.7'}</priority></url>\n" for p, d in dates.items()) + "  <!-- LAWMAKERS:END -->\n"
    pattern = re.compile(r"  <!-- LAWMAKERS:START -->\n.*?  <!-- LAWMAKERS:END -->\n", re.S)
    new = pattern.sub(lambda _: block, s) if pattern.search(s) else s.replace("</urlset>", block + "</urlset>")
    if new != s:
        path.write_text(new, encoding="utf-8")


def build(root: Path, today: str) -> dict:
    data = root / "lawmakers" / "data"
    read = lambda p: json.loads(p.read_text(encoding="utf-8"))  # noqa: E731
    members, registry = read(data / "members.json"), read(root / "offices" / "data" / "registry.json")
    rolls = {int(re.search(r"\d+", f.name).group()): read(f) for f in data.glob("rolls-*.json") if re.fullmatch(r"rolls-\d+\.json", f.name)}
    bills = {s: read(f) for s in rolls if (f := root / "bill-tracker" / "data" / f"bills-{s}.json").exists()}
    last = members["session"] - 1
    if {r["chamber"] for r in rolls.get(last, {"rolls": []})["rolls"]} != set(ROLE):
        raise RuntimeError(f"roll calls for the {ordinal(last)} are missing; without them a page would wrongly say a member has no record")
    people = assemble(members, registry, rolls, bills)
    pages = {"/lawmakers/": index_page(people, members["session"])}
    for chamber in ROLE:
        group = [p for p in people if p["chamber"] == chamber]
        for i, p in enumerate(group):
            pages[f"/lawmakers/{p['slug']}/"] = member_page(p, group[i - 1] if i else None, group[i + 1] if i + 1 < len(group) else None, members["session"])
    changed, dates = 0, {}
    for path, text in pages.items():
        target = root / path.strip("/") / "index.html"
        text, dates[path] = dated(target, text, today)
        changed += cp.write_if_changed(target, text)
    for name, body in vote_files(people, rolls).items():
        cp.write_if_changed(data / name, json.dumps(body, ensure_ascii=False, separators=(",", ":")) + "\n")
    stale = [d for d in (root / "lawmakers").iterdir() if d.is_dir() and d.name != "data" and f"/lawmakers/{d.name}/" not in pages]
    for d in stale:
        shutil.rmtree(d)
    update_sitemap(root, dates)
    return {"pages": len(pages), "changed": changed, "removed": [d.name for d in stale],
            "with_votes": sum(any(s["votes"] for s in p["sessions"]) for p in people)}


def main() -> int:
    print(json.dumps(build(ROOT, datetime.date.today().isoformat())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
