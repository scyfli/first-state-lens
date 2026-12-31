"""Generate the static 2026 ballot pages from candidates/data/ballot-2026.json.

Writes real HTML (no client-side rendering) so search engines and readers without
JavaScript see every candidate:

  candidates/us-senate/, attorney-general/, state-treasurer/, auditor/      statewide (thin record)
  candidates/state-senate/district-1..21/                                  on and off the 2026 ballot
  candidates/state-house/district-1..41/
  candidates/new-castle-county/, kent-county/, sussex-county/               every county race
  candidates/index.html                                                    race list between BALLOT markers
  sitemap.xml                                                              page list between BALLOT markers

candidates/us-house/ is the hand-built full record and is never overwritten here; only its
RESULT and USHOUSE-JSONLD blocks are generated. The ItemList uses candidates/data/us-house.json.

Every race page also shows the last general election result for its seat (E3), read from
candidates/data/results-history.json (etl/sources/de_results.py).

Post-election mode (E5): once candidates/data/results-2026.json exists (written by
`de_results --certified 2026`), every page is generated in the past tense, the deadline
banner and its script are left out, each race shows its certified 2026 result with the
state's report time and our retrieval time, and /results/2026/ is built.

Run:  python3 -m etl.pages.candidate_pages            (after etl.sources.de_candidates)
"""

from __future__ import annotations

import datetime
import functools
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "candidates" / "data" / "ballot-2026.json"
SITE = "https://firststatelens.com"
STATE_LIST = "https://elections.delaware.gov/candidates/candidatelist/genl_fcddt_2026.html"
STATE_MAPS = "https://elections.delaware.gov/maps/"
IVOTE = "https://ivote.de.gov"
COUNTIES = [("New Castle", "new-castle-county"), ("Kent", "kent-county"), ("Sussex", "sussex-county")]
STATEWIDE_PAGES = ["us-senate", "attorney-general", "state-treasurer", "auditor"]  # us-house is hand-built

e = lambda s: html.escape(str(s), quote=True)  # noqa: E731


def nice_date(iso: str | None) -> str:
    if not iso:
        return "Not listed"
    d = datetime.date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def stamp_text(b: dict) -> str:
    s = b["source"].get("last_updated")
    if not s:
        return "the current Department of Elections list"
    d = datetime.datetime.strptime(s, "%Y-%m-%d %I:%M %p")
    return f"the Department of Elections list as updated {d.strftime('%B')} {d.day}, {d.year}, at {d.strftime('%I:%M %p').lstrip('0').replace('AM', 'a.m.').replace('PM', 'p.m.')}"


def sentence(s: str) -> str:
    """End a sentence with exactly one period (stamps already end in 'a.m.' / 'p.m.')."""
    return s if s.endswith(".") else s + "."


def lastmod(b: dict) -> str:
    if post_election():
        return certified_meta()["retrieved_at"][:10]
    s = b["source"].get("last_updated")
    if not s:
        raise RuntimeError("source last_updated missing; refusing to stamp the sitemap with today's date")
    return s[:10]


_BANNER = """  <div class="deadline-banner" data-election-banner role="region" aria-label="2026 election deadline">
    <span class="db-label">2026 election</span>
    <span class="db-text" data-election-text>Voter registration for the November 3 general election closes Saturday, October 10, at 11:59 p.m.</span>
    <a href="/vote/#register" data-election-link>How to vote</a>
  </div>
"""


# After certification: a static strip in the same style, no script, pointing to the results.
RESULTS_BANNER = """  <div class="deadline-banner" role="region" aria-label="2026 election results">
    <span class="db-label">2026 election</span>
    <span class="db-text">The general election was held on Tuesday, November 3, 2026. The Department of Elections reports the results as official.</span>
    <a href="/results/2026/">Certified results</a>
  </div>
"""


def banner() -> str:
    """The dated deadline banner before certification; the static results strip after it."""
    return RESULTS_BANNER if post_election() else _BANNER

STYLE = """<style>
  :root { --accent-primary: var(--violet-400); }
  .title-eyebrow { color: var(--violet-400); border-color: rgba(90,43,130,0.25); background: rgba(90,43,130,0.05); }
  .title-eyebrow::before { background: var(--violet-400); box-shadow: none; }
  .neutrality { border-left-color: var(--violet-400); }
  .crumbs { font-size: 15px; color: var(--text-tertiary); margin-bottom: 18px; }
  .crumbs a { color: var(--text-secondary); }
  .slate { width: 100%; max-width: 980px; border-collapse: collapse; font-size: 16px; }
  .slate th, .slate td { text-align: left; padding: 12px 14px; border-bottom: 1px solid var(--border-subtle); vertical-align: top; }
  .slate th { font-family: var(--font); font-size: 14px; color: var(--text-tertiary); font-weight: 500; }
  .slate td { color: var(--text-secondary); }
  .slate .cand { color: var(--text-primary); font-weight: 600; text-align: left; }
  .slate a { color: var(--text-primary); word-break: break-all; }
  .badge { display: inline-block; margin-left: 8px; padding: 1px 8px; border: 1px solid rgba(90,43,130,0.4); border-radius: 999px; font-family: var(--font); font-size: 14px; color: var(--violet-400); vertical-align: middle; }
  .fact { font-size: 16px; color: var(--text-secondary); line-height: 1.6; max-width: 860px; margin-top: 12px; }
  .fact strong { color: var(--text-primary); }
  .fact a, .note a { color: var(--text-primary); }
  .note { background: var(--surface-elevated); border: 1px solid var(--border-default); border-radius: 14px; padding: 18px 20px; max-width: 980px; font-size: 16px; color: var(--text-secondary); line-height: 1.6; }
  .src { font-size: 14px; color: var(--text-tertiary); margin-top: 10px; }
  .src a { color: var(--text-tertiary); }
  .rec { background: var(--surface-elevated); border: 1px solid var(--border-default); border-radius: 14px; padding: 18px 22px; margin: 14px 0; max-width: 980px; }
  .rec-name { font-family: var(--font); font-size: 18px; color: var(--text-primary); }
  .rec-party { font-size: 15px; color: var(--text-tertiary); margin: 2px 0 8px; }
  .rec h4 { font-size: 14px; font-family: var(--font); color: var(--text-tertiary); margin: 14px 0 6px; font-weight: 500; }
  .rec p, .rec li { font-size: 16px; color: var(--text-secondary); line-height: 1.6; }
  .rec ul { margin-left: 20px; }
  .rec a { color: var(--text-primary); }
  .rec .absent { font-style: italic; color: var(--text-tertiary); }
  .rec blockquote { border-left:1px solid var(--line); padding: 4px 0 4px 14px; margin: 8px 0; }
  .rec blockquote p { color: var(--text-primary); }
  .rec blockquote footer { font-size: 14px; color: var(--text-tertiary); margin-top: 4px; }
  .rc th[scope=row] { font-weight: 500; color: var(--text-primary); }
  .slate td.num { font-variant-numeric: tabular-nums; }
  .sub-h3 { font-family: var(--font); font-size: 16px; color: var(--text-primary); margin: 22px 0 10px; }
  .pager { display: flex; gap: 16px; flex-wrap: wrap; font-size: 16px; margin-top: 8px; }
  .pager a { color: var(--text-secondary); }
  @media (max-width: 640px) {
    .slate thead { display: none; }
    .slate, .slate tbody, .slate tr, .slate td, .slate th[scope=row] { display: block; width: 100%; }
    .slate tr { border-bottom: 1px solid var(--border-subtle); padding: 10px 0; }
    .slate td, .slate th[scope=row] { border: 0; padding: 4px 0; }
    .slate td[data-k]::before { content: attr(data-k) ": "; color: var(--text-tertiary); font-size: 14px; }
  }
</style>"""


def head(title: str, desc: str, path: str, crumbs: list[tuple[str, str]]) -> str:
    url = SITE + path
    bc = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": SITE + p} for i, (n, p) in enumerate(crumbs)]}
    bc_json = json.dumps(bc, indent=2).replace("<", "\\u003c")  # no </script> breakout
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{e(title)} | First State Lens</title>
<meta name="description" content="{e(desc)}" />
<link rel="canonical" href="{e(url)}" />
<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1" />
<meta name="theme-color" content="#1c6a86" />
<meta name="geo.region" content="US-DE" />
<link rel="icon" href="/favicon.svg" type="image/svg+xml" />
<link rel="apple-touch-icon" href="/apple-touch-icon.png" />
<meta property="og:type" content="article" />
<meta property="og:site_name" content="First State Lens" />
<meta property="og:title" content="{e(title)}" />
<meta property="og:description" content="{e(desc)}" />
<meta property="og:url" content="{e(url)}" />
<meta property="og:image" content="{SITE}/assets/og-image.png" />
<meta property="og:image:width" content="1200" />
<meta property="og:image:height" content="630" />
<meta property="og:locale" content="en_US" />
<meta name="twitter:card" content="summary_large_image" />
<meta name="twitter:title" content="{e(title)}" />
<meta name="twitter:description" content="{e(desc)}" />
<meta name="twitter:image" content="{SITE}/assets/og-image.png" />
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Overpass:wght@400;600;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/assets/fsl.css" />
{STYLE}
<script type="application/ld+json">
{bc_json}
</script>
</head>
<body>

<div class="container">

  <header class="topbar">
    <a class="brand" href="/"><img src="/favicon.svg" width="44" height="44" alt=""><span class="brand-name">First State Lens</span></a>
    <nav class="site-nav" aria-label="Main"><a href="/inspections/">Restaurants</a><a href="/schools/">Schools</a><a href="/childcare/">Child care</a><a href="/water/">Water</a><a href="/lawmakers/">Lawmakers</a><a href="/my-delaware/">My address</a></nav>
  </header>

  <main>
  <nav class="crumbs" aria-label="Breadcrumb">{' › '.join(f'<a href="{e(p)}">{e(n)}</a>' for n, p in crumbs[:-1])} › <span aria-current="page">{e(crumbs[-1][0])}</span></nav>
"""


NEUTRALITY = """  <p class="neutrality">
    <strong>How to read this.</strong> This page lists every candidate the Delaware Department of Elections shows for this office, in the state's own order, with the same fields for each person: party, filing status, filing date, and campaign website if the state lists one. We publish no home addresses or phone numbers, rank no one and endorse no one. The Department of Elections is the authority; if this page and the state list differ, the state is right and we fix this page. <a href="/candidates/method/">Read the method.</a>
  </p>
"""


def foot(b: dict) -> str:
    if post_election():
        links = '      <a href="/results/2026/">2026 certified results</a>\n      <a href="/vote/">2026 voting dates and rules</a>'
        script = ""
    else:
        links = '      <a href="/vote/">How to vote in 2026</a>'
        script = '\n<script src="/assets/election-banner.js"></script>\n'
    return f"""  </main>

  <footer class="site-footer">
    <div class="footer-build">CANDIDATE RECORD · 2026 GENERAL ELECTION · SOURCE: DELAWARE DEPARTMENT OF ELECTIONS · METHOD v{e(b['method_version'])}</div>
    <div class="footer-links">
      <a href="/candidates/">Who's on the Delaware ballot</a>
{links}
      <a href="/">First State Lens home</a>
    </div>
    <div>First State Lens is a FirmSide AI Civic Analytics Lab project. Nonpartisan. Every figure is sourced to a public record. We show you the data; you decide.</div>
  </footer>

</div>
{script}</body>
</html>
"""


def short_url(u: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", u).rstrip("/")


def slate_table(race: dict, caption: str) -> str:
    q = [c for c in race["candidates"] if c["status"] == "qualified"]
    rows = []
    for c in q:
        badge = ' <span class="badge">Incumbent</span>' if c.get("incumbent") else ""
        web = f'<a href="{e(c["website"])}" rel="nofollow noopener">{e(short_url(c["website"]))}</a>' if c.get("website") else "Not listed"
        rows.append(f"""        <tr>
          <th scope="row" class="cand">{e(c['name'])}{badge}</th>
          <td data-k="Party">{e(c['party'])}</td>
          <td data-k="Status">Qualified</td>
          <td data-k="Filed">{e(nice_date(c['filed']))}</td>
          <td data-k="Website">{web}</td>
        </tr>""")
    n = len(q)
    if post_election():
        count = ("One qualified candidate was on the ballot for this office." if n == 1 else f"{n} qualified candidates were on the ballot for this office.")
    else:
        count = ("One qualified candidate is listed for this office." if n == 1 else f"{n} qualified candidates are listed for this office.")
    wd = ""
    if race.get("withdrawals"):
        items = "; ".join(f"{e(w['name'])} (withdrew {e(nice_date(w['withdrawn_on']))})" if w.get("withdrawn_on") else e(w["name"]) for w in race["withdrawals"])
        wd = f'\n    <p class="fact"><strong>Withdrawals on the state list:</strong> {items}.</p>'
    return f"""    <table class="slate">
      <caption class="sr-only">{e(caption)}</caption>
      <thead><tr><th scope="col">Candidate</th><th scope="col">Party</th><th scope="col">Status</th><th scope="col">Filed</th><th scope="col">Campaign website</th></tr></thead>
      <tbody>
{chr(10).join(rows)}
      </tbody>
    </table>
    <p class="fact">{count}</p>{wd}"""


REGISTRY = ROOT / "offices" / "data" / "registry.json"


@functools.lru_cache(maxsize=1)
def lawmaker_slug(name: str) -> str:
    from etl.pages.lawmaker_pages import slugify  # that module reads this one
    return slugify(name)


def seated_members() -> dict[str, dict]:
    """General Assembly holders by race id, from the office registry's roster check."""
    return {o["id"]: o["holder"] for o in json.loads(REGISTRY.read_text(encoding="utf-8"))["offices"]
            if o["level"] == "general-assembly" and o.get("holder")}


def seated_block(race: dict) -> str | None:
    """After the election, legislative seats name the member on the official roster.

    The candidate file's current_holder is the member who served before the election;
    General Assembly terms begin the day after it (Delaware Constitution, Art. II, Sec. 3).
    """
    if not post_election() or race["level"] not in ("state-house", "state-senate"):
        return None
    h = seated_members().get(f"{race['level']}-{race['district']}")
    if not h:
        return None
    party = f" ({e(h['party'])})" if h.get("party") else ""
    return f"""  <section class="section" aria-labelledby="holder-title">
    <div class="section-head"><h2 class="section-title" id="holder-title">Who holds this office now</h2></div>
    <p class="fact"><strong>{e(h['name'])}</strong>{party}, as listed on the General Assembly's official roster on {nice_date(h['checked'])}.</p>
    <p class="src">Source: <a href="{e(h['source'])}" rel="noopener">Delaware General Assembly roster</a>. See <a href="/lawmakers/{lawmaker_slug(h['name'])}/">how {e(h['name'])} voted, bills sponsored and office contact</a>.</p>
  </section>
"""


def holder_block(race: dict, office_name: str) -> str:
    seated = seated_block(race)
    if seated is not None:
        return seated
    h = race.get("current_holder")
    if not h:
        return ""
    party = f" ({e(h['party'])})" if h.get("party") else ""
    cands = race.get("candidates", [])
    running = any(c.get("incumbent") and c["status"] == "qualified" for c in cands)
    withdrew = next((c for c in cands if c.get("incumbent") and c["status"] == "withdrawn"), None)
    if "candidates" not in race:
        status = ""
    elif running:
        status = f" {e(h['name'])} {'was' if post_election() else 'is'} a candidate for this office in 2026."
    elif withdrew:
        when = f" on {e(nice_date(withdrew['withdrawn_on']))}" if withdrew.get("withdrawn_on") else ""
        status = f" {e(h['name'])} withdrew from this race{when}, according to the state list."
    else:
        status = f" {e(h['name'])} {'did' if post_election() else 'does'} not appear on the 2026 candidate list for this office."
    if race["level"] in ("state-house", "state-senate"):
        src = f'<a href="/votes/">Voting record on First State Lens</a> (Open States)'
    else:
        src = f'<a href="{e(h["source"])}" rel="noopener">{e(h["source_label"])}</a>'
    lead = f"The current officeholder is <strong>{e(h['name'])}</strong>{party}." + status
    if post_election() and race.get("id") in certified():
        lead += " A new term for this office starts after the 2026 election, so the officeholder shown here can change when that term begins."
    return f"""  <section class="section" aria-labelledby="holder-title">
    <div class="section-head"><h2 class="section-title" id="holder-title">Who holds this office now</h2></div>
    <p class="fact">{lead}</p>
    <p class="src">Source: {src}.</p>
  </section>
"""


def find_district_block() -> str:
    return f"""  <section class="section" aria-labelledby="find-title">
    <div class="section-head"><h2 class="section-title" id="find-title">Not sure which district you live in?</h2></div>
    <p class="fact">Look up your registration and districts at <a href="{IVOTE}">ivote.de.gov</a>, or see the Department of Elections <a href="{STATE_MAPS}">district maps</a>.</p>
  </section>
"""


def source_line(b: dict) -> str:
    return f'    <p class="src">Source: <a href="{STATE_LIST}">Delaware Department of Elections, Filed Candidates by Office</a>, checked against {e(sentence(stamp_text(b)))}</p>'


# ---- Last general election for each seat (docs/UPGRADE-PLAN.md, E3) -----------------------------
RESULTS = ROOT / "candidates" / "data" / "results-history.json"
_results_cache: dict | None = None


def results() -> dict:
    global _results_cache
    if _results_cache is None:
        _results_cache = json.loads(RESULTS.read_text(encoding="utf-8"))["results"] if RESULTS.exists() else {}
    return _results_cache


CERTIFIED = ROOT / "candidates" / "data" / "results-2026.json"  # E5: exists only after certification
_cert_cache: dict | None = None


def certified() -> dict:
    return certified_meta().get("results", {})


def certified_meta() -> dict:
    global _cert_cache
    if _cert_cache is None:
        _cert_cache = json.loads(CERTIFIED.read_text(encoding="utf-8")) if CERTIFIED.exists() else {}
    return _cert_cache


def post_election() -> bool:
    """True once the certified 2026 results file exists: pages switch to the past tense."""
    return bool(certified())


def eastern(iso: str) -> str:
    """'2026-11-10T13:49:42.721-05:00' -> 'November 10, 2026, at 1:49 p.m. Eastern'."""
    from zoneinfo import ZoneInfo
    d = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York"))
    hm = d.strftime("%I:%M %p").lstrip("0").replace("AM", "a.m.").replace("PM", "p.m.")
    return f"{d.strftime('%B')} {d.day}, {d.year}, at {hm} Eastern"


def certified_source_line(r: dict) -> str:
    m = certified_meta()
    return (f'    <p class="src">Source: <a href="{e(r["source"])}" rel="noopener">Delaware Department of Elections, {r["year"]} General Election results</a>, '
            f'contest "{e(r["contest"])}". The state marks these totals {e(r["results_type"])} (state report time {e(eastern(r["report_time"]))}). '
            f'Retrieved by First State Lens {e(eastern(m["retrieved_at"]))}.</p>')


def result_table(rid: str, caption: str, r: dict | None = None) -> str:
    r = r or results().get(rid)
    if not r:
        return ""
    rows = "\n".join(f"""        <tr>
          <th scope="row" class="cand">{e(c['name'])}</th>
          <td data-k="Party">{e(c['party'])}</td>
          <td data-k="Total votes" class="num">{c['votes']:,}</td>
          <td data-k="Percentage" class="num">{c['percent']:g}%</td>
        </tr>""" for c in r["candidates"])
    one = " One candidate was on that ballot for this seat." if len(r["candidates"]) == 1 else ""
    lead = "Statewide totals"
    if r.get("report_time"):
        src = certified_source_line(r)
        lead = "Totals"
    else:
        src = f'''    <p class="src">Source: <a href="{e(r['source'])}" rel="noopener">Delaware Department of Elections, {r['year']} General Election Report (official results)</a>, contest "{e(r['contest'])}".</p>'''
    return f"""    <table class="slate">
      <caption class="sr-only">{e(caption)}</caption>
      <thead><tr><th scope="col">Candidate, as listed</th><th scope="col">Party</th><th scope="col">Total votes</th><th scope="col">Percentage</th></tr></thead>
      <tbody>
{rows}
      </tbody>
    </table>
    <p class="fact">{lead} for the {r['year']} general election, in the state's order and spelling. Votes counted for all candidates: {r['total_votes']:,}.{one}</p>
{src}"""


def last_result_block(race: dict, holder_note: bool = True) -> str:
    r = results().get(race["id"])
    if not r:
        return ""
    tail = " See who holds the office now below." if holder_note and race.get("current_holder") else ""
    if race["id"] in certified():
        label, text = "Previous general election for this seat", "This was the general election for this seat before 2026."
    else:
        label, text = "Last general election for this seat", "This is the most recent general election for this seat. The officeholder can change between general elections, for example after a resignation and a special election."
    return f"""  <section class="section" aria-labelledby="result-title">
    <div class="section-head"><h2 class="section-title" id="result-title">{label}: {r['year']}</h2></div>
{result_table(race['id'], f"{r['year']} general election result, {race['display']}")}
    <p class="fact">{text}{tail}</p>
  </section>

"""


def certified_block(race: dict) -> str:
    r = certified().get(race["id"])
    if not r:
        return ""
    return f"""  <section class="section" aria-labelledby="certified-title">
    <div class="section-head"><h2 class="section-title" id="certified-title">Certified result: November 3, 2026 general election</h2></div>
{result_table(race['id'], f"Certified 2026 general election result, {race['display']}", r)}
    <p class="fact">These are the totals the Department of Elections published after the Boards of Canvass certified the 2026 general election. <a href="/results/2026/">Every certified 2026 result.</a></p>
  </section>

"""


def county_certified(race: dict) -> str:
    r = certified().get(race["id"])
    if not r:
        return ""
    return f"""    <h3 class="sub-h3">Certified result: November 3, 2026</h3>
{result_table(race['id'], f"Certified 2026 general election result, {race['display']}", r)}
"""


def results_page(b: dict) -> str:
    """/results/2026/: every certified 2026 result, grouped like the ballot index. Built only after certification."""
    by = {r["id"]: r for r in b["races"]}
    groups = [("Federal and statewide", [x for x in ("us-senate", "us-house", "attorney-general", "state-treasurer", "auditor") if x in by]),
              ("State Senate", [r["id"] for r in sorted((r for r in b["races"] if r["level"] == "state-senate"), key=lambda r: r["district"])]),
              ("State House", [r["id"] for r in sorted((r for r in b["races"] if r["level"] == "state-house"), key=lambda r: r["district"])])]
    for county, _ in COUNTIES:
        groups.append((f"{county} County", [r["id"] for r in b["races"] if r["level"] == "county" and r["county"] == county]))
    parts = []
    for label, ids in groups:
        parts.append(f'    <h2 class="section-title" style="margin-top:28px">{e(label)}</h2>')
        for rid in ids:
            race = by[rid]
            parts.append(f'    <h3 class="sub-h3"><a href="{e(race["path"])}">{e(race["display"])}</a></h3>\n{result_table(rid, race["display"], certified()[rid])}')
    title = "Delaware 2026 general election results, certified"
    desc = "Certified statewide totals for every race on Delaware's November 3, 2026 general election ballot, from the Department of Elections, in the state's order. No winners or margins are labelled."
    crumbs = [("Home", "/"), ("Who's on the ballot", "/candidates/"), ("2026 results", "/results/2026/")]
    return (head(title, desc, "/results/2026/", crumbs) + f"""  <div class="title-block">
    <span class="title-eyebrow">2026 General Election · Certified results</span>
    <h1 class="title-h1">Delaware 2026 general election: <span class="highlight">certified results</span></h1>
    <p class="title-sub">{e(desc)}</p>
  </div>

  <p class="fact">Delaware held its general election on Tuesday, November 3, 2026. The Department of Elections publishes the results on its <a href="{e(certified_meta()["source_page"])}" rel="noopener">2026 General Election results page</a> and marks them {e(certified_meta()["results_type"])}, with a state report time of {e(eastern(certified_meta()["report_time"]))}. First State Lens copied every contest from the state's results file on {e(eastern(certified_meta()["retrieved_at"]))}. All {certified_meta()["precincts_reported"]} precincts are reported.</p>
  <p class="neutrality"><strong>How to read this.</strong> Each table copies the Department of Elections' certified statewide totals for one contest: the candidates as the state lists them, their party, total votes and the state's percentage. We add no winner labels, margins or rankings. The Department of Elections is the authority; if this page and the state differ, the state is right and we fix this page.</p>
  <section class="section">
{chr(10).join(parts)}
  </section>
""" + foot(b))


def county_result(race: dict) -> str:
    r = results().get(race["id"])
    if not r:
        return ""
    label = "Previous general election for this office" if race["id"] in certified() else "Last general election for this office"
    return f"""    <h3 class="sub-h3">{label}: {r['year']}</h3>
{result_table(race['id'], f"{r['year']} general election result, {race['display']}")}
"""


# ---- Full records for the statewide and federal races (docs/UPGRADE-PLAN.md, E1b) -------------
RECORDS_DIR = ROOT / "candidates" / "data" / "records"
FEC_SUMMARY = ROOT / "campaign-finance" / "data" / "campaign-finance-summary.json"
CFRS_SEARCH = "https://cfrs.elections.delaware.gov/Public/ViewFiledReportsMain"
FEC_PARTY = {"Democratic": "DEM", "Republican": "REP"}


def load_record(rid: str) -> dict | None:
    f = RECORDS_DIR / f"{rid}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def fec_totals(name: str, party: str, office: str) -> dict | None:
    """Match a ballot name to OpenFEC totals by office + party + last name. Exactly one match or None."""
    if not FEC_SUMMARY.exists():
        return None
    data = json.loads(FEC_SUMMARY.read_text(encoding="utf-8"))
    last = re.sub(r'"[^"]*"', " ", name).split()[-1].upper().strip(".,")
    hits = [c for c in data.get("candidates", []) if c.get("office") == office and c.get("party") == FEC_PARTY.get(party)
            and c.get("name", "").split(",")[0].strip().upper() == last]
    if len(hits) != 1:
        return None
    c = hits[0]
    return {"total_raised": c.get("receipts"), "total_spent": c.get("disbursements"), "as_of": c.get("coverage_end"),
            "source": f"https://www.fec.gov/data/candidate/{c['candidate_id']}/"}


def money(v) -> str:
    return "Not reported" if v is None else "${:,.0f}".format(v)


def src_link(url: str, label: str = "Source") -> str:
    return f'<a href="{e(url)}" rel="noopener">{e(label)} ↗</a>'


INCUMBENT_BADGE = ' <span class="badge">Incumbent</span>'


def record_article(race: dict, cand: dict, rec: dict) -> str:
    name = cand["name"]
    r = (rec or {}).get(name, {})
    parts = [f'    <article class="rec" aria-labelledby="rec-{e(slugify(name))}">',
             f'      <h3 class="rec-name" id="rec-{e(slugify(name))}">{e(name)}{INCUMBENT_BADGE if cand.get("incumbent") else ""}</h3>',
             f'      <p class="rec-party">{e(cand["party"])}</p>']
    # Biography
    bio = r.get("biography") or []
    parts.append('      <h4>Background</h4>')
    if bio:
        parts.append("      <ul>" + "".join(f'<li>{e(x["fact"])} {src_link(x["source"])}</li>' for x in bio) + "</ul>")
    else:
        parts.append('      <p class="absent">No sourced biographical facts on file beyond the filing above.</p>')
    # Legislative record
    lr = r.get("legislative_record") or {"status": "absent", "absent_reason": "No legislative record on file."}
    parts.append(f'      <h4>{e(lr.get("label", "Legislative record"))}</h4>')
    if lr.get("status") == "present" and lr.get("roll_calls"):
        rows = "".join(f'<tr><th scope="row">{e(v["bill"])}: {e(v["title"])}</th><td data-k="Question">{e(v["question"])}</td><td data-k="Vote">{e(v["vote"])}</td><td data-k="Date">{e(nice_date(v["date"]))}</td><td data-k="Source">{src_link(v["source"], "Roll call")}</td></tr>' for v in lr["roll_calls"])
        parts.append(f'      <table class="slate rc"><caption class="sr-only">Recorded votes for {e(name)}</caption><thead><tr><th scope="col">Bill</th><th scope="col">Question</th><th scope="col">Vote</th><th scope="col">Date</th><th scope="col">Source</th></tr></thead><tbody>{rows}</tbody></table>')
    elif lr.get("status") == "link":
        parts.append(f'      <p>{e(lr["text"])} {src_link(lr["source"])}</p>')
    else:
        parts.append(f'      <p class="absent">{e(lr.get("absent_reason", "No legislative record on file."))}</p>')
    # Campaign finance
    parts.append('      <h4>Campaign finance</h4>')
    if race["id"] == "us-senate":
        f = fec_totals(name, cand["party"], "Senate")
        if f:
            parts.append(f'      <p>Raised {money(f["total_raised"])} · Spent {money(f["total_spent"])} · through {e(nice_date(f["as_of"]))}. {src_link(f["source"], "FEC")}</p>')
        else:
            parts.append('      <p class="absent">No Federal Election Commission totals matched for this candidate.</p>')
    else:
        parts.append(f'      <p>State campaign finance reports for this office are filed with the Delaware Department of Elections. Search them by committee name in the state system. {src_link(CFRS_SEARCH, "Delaware CFRS")}</p>')
    # Positions
    pos = r.get("positions") or []
    parts.append('      <h4>Public positions, in their own words</h4>')
    if pos:
        for q in pos:
            parts.append(f'      <blockquote><p>{e(q["quote"])}</p><footer>{e(q.get("topic", ""))}{" · " if q.get("topic") else ""}{e(nice_date(q["date"]))}{(" · " + e(q["context"])) if q.get("context") else ""} · {src_link(q["source"])}</footer></blockquote>')
    else:
        parts.append('      <p class="absent">No verbatim, dated public statement on file yet.</p>')
    parts.append("    </article>")
    return "\n".join(parts)


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def records_section(race: dict, rec: dict | None) -> str:
    if rec is None:
        return ""
    names = {c["name"] for c in race["candidates"]}
    unknown = set(rec.get("candidates", {})) - names
    if unknown:
        raise RuntimeError(f"Record file for {race['id']} names someone not on the ballot list; fix the record before publishing.")
    q = [c for c in race["candidates"] if c["status"] == "qualified"]
    arts = "\n".join(record_article(race, c, rec.get("candidates", {})) for c in q)
    return f"""  <section class="section" aria-labelledby="record-title">
    <div class="section-head"><h2 class="section-title" id="record-title">The record, candidate by candidate</h2><span class="section-meta">CHECKED {e(rec.get("checked", "").upper())}</span></div>
    <p class="fact">The same fields for every candidate, in ballot order, each linked to its primary source. Where a field is empty, it says so. <a href="/candidates/method/">How the record works.</a></p>
{arts}
  </section>

"""


def race_page(b: dict, race: dict, title: str, h1: str, desc: str, crumbs, pager: str = "") -> str:
    return (head(title, desc, race["path"], crumbs) + f"""  <div class="title-block">
    <span class="title-eyebrow">2026 General Election · Delaware</span>
    <h1 class="title-h1">{h1}</h1>
    <p class="title-sub">{e(desc)}</p>
  </div>

{banner()}
{NEUTRALITY}
{certified_block(race)}  <section class="section" aria-labelledby="slate-title">
    <div class="section-head"><h2 class="section-title" id="slate-title">Candidates on the November 3, 2026 ballot</h2></div>
{slate_table(race, title)}
{source_line(b)}
  </section>

{records_section(race, load_record(race['id']) if race['id'] in STATEWIDE_PAGES else None)}{last_result_block(race)}{holder_block(race, race['display'])}{find_district_block()}  <nav class="pager" aria-label="More races">{pager}<a href="/candidates/">Every race on the 2026 ballot</a></nav>
""" + foot(b))


def off_ballot_page(b: dict, r: dict, pager: str) -> str:
    n = r["district"]
    was = "was" if post_election() else "is"
    title = f"Delaware State Senate District {n}: not on the 2026 ballot"
    desc = f"Delaware State Senate District {n} {was} not on the November 3, 2026 general election ballot. It was on the 2024 ballot; its next regular election is in 2028."
    crumbs = [("Home", "/"), ("Who's on the ballot", "/candidates/"), ("State Senate", "/candidates/#state-senate"), (f"District {n}", r["path"])]
    h = holder_block({**r, "level": "state-senate"}, r["display"])
    return (head(title, desc, r["path"], crumbs) + f"""  <div class="title-block">
    <span class="title-eyebrow">2026 General Election · Delaware</span>
    <h1 class="title-h1">State Senate District <span class="highlight">{n}</span> {was} not on the 2026 ballot</h1>
    <p class="title-sub">{e(desc)}</p>
  </div>

{banner()}
  <section class="section" aria-labelledby="cycle-title">
    <div class="section-head"><h2 class="section-title" id="cycle-title">{"Why there was no race here in 2026" if post_election() else "Why there is no race here this year"}</h2></div>
    <div class="note">This seat {was} not on the 2026 general election ballot. It was on the <a href="{e(r['last_election_source'])}">2024 general election ballot</a>, and its next regular election is in 2028. Delaware elects its 21 state senators in staggered groups, so about half the Senate is on the ballot in a given general election.</div>
    <p class="src">Source: <a href="{STATE_LIST}">2026 candidate list</a> (District {n} not listed) and <a href="{e(r['last_election_source'])}">2024 candidate list</a> (District {n} listed), Delaware Department of Elections.</p>
  </section>

{last_result_block({**r, "level": "state-senate"})}{h}{find_district_block()}  <nav class="pager" aria-label="More races">{pager}<a href="/candidates/">Every race on the 2026 ballot</a></nav>
""" + foot(b))


def county_page(b: dict, county: str, slug: str, races: list[dict]) -> str:
    path = f"/candidates/{slug}/"
    names = ", ".join(r["display"].replace(f"{county} County ", "") for r in races)
    if post_election():
        title = f"Who ran for {county} County offices in 2026, with certified results"
        desc = f"Every candidate for {county} County offices on Delaware's November 3, 2026 general election ballot, with the certified result for each office: {names}."
        h1 = f"Who ran for <span class=\"highlight\">{e(county)} County</span> offices"
    else:
        title = f"Who is running for {county} County offices in 2026"
        desc = f"Every candidate for {county} County offices on Delaware's November 3, 2026 general election ballot: {names}."
        h1 = f"Who's running for <span class=\"highlight\">{e(county)} County</span> offices"
    crumbs = [("Home", "/"), ("Who's on the ballot", "/candidates/"), (f"{county} County", path)]
    sections = []
    for r in races:
        anchor = r["path"].split("#", 1)[1]
        sections.append(f"""  <section class="section" aria-labelledby="{e(anchor)}">
    <div class="section-head"><h2 class="section-title" id="{e(anchor)}">{e(r['display'])}</h2></div>
{slate_table(r, r['display'])}
{county_certified(r)}{county_result(r)}  </section>
""")
    return (head(title, desc, path, crumbs) + f"""  <div class="title-block">
    <span class="title-eyebrow">2026 General Election · {e(county)} County</span>
    <h1 class="title-h1">{h1}</h1>
    <p class="title-sub">{e(desc)}</p>
  </div>

{banner()}
{NEUTRALITY}
{''.join(sections)}  <p class="src">Source: <a href="{STATE_LIST}">Delaware Department of Elections, Filed Candidates by Office</a>, checked against {e(sentence(stamp_text(b)))}</p>
{find_district_block()}  <nav class="pager" aria-label="More races"><a href="/candidates/">Every race on the 2026 ballot</a></nav>
""" + foot(b))


def pager_links(prefix: str, n: int, lo: int, hi: int, label: str) -> str:
    out = []
    if n > lo:
        out.append(f'<a href="{prefix}district-{n-1}/">← {label} District {n-1}</a>')
    if n < hi:
        out.append(f'<a href="{prefix}district-{n+1}/">{label} District {n+1} →</a>')
    return "".join(out)


def index_block(b: dict) -> str:
    by = {r["id"]: r for r in b["races"]}
    status = "Candidates and result" if post_election() else "Candidate list"

    def card(rid: str, label: str, href: str) -> str:
        r = by[rid]
        n = r["qualified_count"]
        return f'      <a class="race live" href="{href}"><div class="race-office">{e(label)}</div><div class="race-desc">{n} qualified candidate{"s" if n != 1 else ""}</div><span class="race-status">● {status}</span></a>'

    fed = [card("us-senate", "U.S. Senate", "/candidates/us-senate/"),
           card("us-house", "U.S. House, At-Large", "/candidates/us-house/"),
           card("attorney-general", "Attorney General", "/candidates/attorney-general/"),
           card("state-treasurer", "State Treasurer", "/candidates/state-treasurer/"),
           card("auditor", "Auditor of Accounts", "/candidates/auditor/")]
    sen = sorted((r for r in b["races"] if r["level"] == "state-senate"), key=lambda r: r["district"])
    sen_links = "\n".join(f'      <a class="dist" href="{r["path"]}">District {r["district"]}<span>{r["qualified_count"]} candidate{"s" if r["qualified_count"] != 1 else ""}</span></a>' for r in sen)
    off = ", ".join(f'<a href="{r["path"]}">District {r["district"]}</a>' for r in b["senate_not_on_2026_ballot"])
    house = sorted((r for r in b["races"] if r["level"] == "state-house"), key=lambda r: r["district"])
    house_links = "\n".join(f'      <a class="dist" href="{r["path"]}">District {r["district"]}<span>{r["qualified_count"]} candidate{"s" if r["qualified_count"] != 1 else ""}</span></a>' for r in house)
    cty = []
    for county, slug in COUNTIES:
        rs = [r for r in b["races"] if r["level"] == "county" and r["county"] == county]
        cty.append(f'      <a class="race live" href="/candidates/{slug}/"><div class="race-office">{e(county)} County</div><div class="race-desc">{len(rs)} race{"s" if len(rs) != 1 else ""} on the ballot</div><span class="race-status">● {status}</span></a>')
    c = b["counts"]
    results_line = ""
    if post_election():
        m = certified_meta()
        results_line = (f'\n    <p class="fact"><strong>The election was held on November 3, 2026.</strong> Each race page below now shows its certified result. '
                        f'<a href="/results/2026/">See every certified 2026 result on one page</a>, copied from the Department of Elections '
                        f'(marked {e(m["results_type"])}, state report time {e(eastern(m["report_time"]))}).</p>')
    return f"""<!-- BALLOT:START (generated by etl/pages/candidate_pages.py; edits here are overwritten) -->
  <section class="section" aria-labelledby="races-title">
    <div class="section-head">
      <h2 class="section-title" id="races-title">Every race on the 2026 ballot</h2>
      <span class="section-meta">{c['qualified']} QUALIFIED CANDIDATES · {c['races']} RACES</span>
    </div>{results_line}
    <p class="fact">From {e(sentence(stamp_text(b)))} Not sure which districts you live in? Check <a href="{IVOTE}">ivote.de.gov</a> or the state's <a href="{STATE_MAPS}">district maps</a>.</p>
    <h3 class="sub-h" id="federal">Federal and statewide</h3>
    <div class="race-grid">
{chr(10).join(fed)}
    </div>
    <h3 class="sub-h" id="state-senate">State Senate</h3>
    <div class="dist-grid">
{sen_links}
    </div>
    <p class="fact">Not on the 2026 ballot (on the 2024 ballot, next election 2028): {off}.</p>
    <h3 class="sub-h" id="state-house">State House (all 41 districts)</h3>
    <div class="dist-grid">
{house_links}
    </div>
    <h3 class="sub-h" id="county">County offices</h3>
    <div class="race-grid">
{chr(10).join(cty)}
    </div>
    <p class="src">Source: <a href="{STATE_LIST}">Delaware Department of Elections, Filed Candidates by Office</a>.</p>
  </section>
<!-- BALLOT:END -->"""


def us_house_jsonld_block(data: dict) -> str:
    """Render the hand-built U.S. House page's static ItemList in source order."""
    office = data.get("office") or {}
    for field in ("name", "chamber"):
        if not office.get(field):
            raise RuntimeError(f"U.S. House office.{field} missing")
    items = []
    for position, candidate in enumerate(data.get("candidates", []), 1):
        if not candidate.get("name_legal"):
            raise RuntimeError(f"U.S. House candidate {position} name_legal missing")
        person = {"@type": "Person", "name": candidate["name_legal"]}
        if candidate.get("incumbent"):
            person["memberOf"] = {"@type": "GovernmentOrganization", "name": office["chamber"]}
        person["seeks"] = {"@type": "PublicOffice", "name": office["name"]}
        items.append({"@type": "ListItem", "position": position, "item": person})
    schema = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": office["name"] + " — 2026 candidates",
        "itemListElement": items,
    }
    payload = json.dumps(schema, ensure_ascii=False, indent=2).replace("<", "\\u003c")
    return f"""<!-- USHOUSE-JSONLD:START (generated by etl/pages/candidate_pages.py) -->
<script type="application/ld+json">
{payload}
</script>
<!-- USHOUSE-JSONLD:END -->"""


def replace_between(text: str, start: str, end: str, block: str) -> str:
    if text.count(start) != 1 or text.count(end) != 1:
        raise RuntimeError(f"markers {start!r}/{end!r} must each appear exactly once")
    i, j = text.find(start), text.find(end)
    if i > j:
        raise RuntimeError(f"marker {end!r} comes before {start!r}")
    j += len(end)
    # the block carries its own markers
    return text[:i] + block + text[j:]


def write_if_changed(path: Path, text: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8")
    return True


def district_copy(chamber: str, n: int) -> tuple[str, str, str]:
    """Title, description and h1 for a State Senate or State House district page."""
    if post_election():
        return (f"Who ran for Delaware {chamber} District {n} in 2026, and the certified result",
                f"Every qualified candidate for Delaware {chamber} District {n} on the November 3, 2026 general election ballot and the certified result, from the Department of Elections: party, filing date, campaign website and votes.",
                f"Who ran for {chamber} District <span class=\"highlight\">{n}</span>")
    return (f"Who is running for Delaware {chamber} District {n} in 2026",
            f"Every qualified candidate for Delaware {chamber} District {n} on the November 3, 2026 general election ballot, from the Department of Elections list: party, filing date and campaign website.",
            f"Who's running for {chamber} District <span class=\"highlight\">{n}</span>")


def build_all(b: dict) -> dict:
    pages: dict[str, str] = {}
    by = {r["id"]: r for r in b["races"]}
    statewide_titles = {
        "us-senate": ("U.S. Senate", "Who is running for U.S. Senate in Delaware in 2026"),
        "attorney-general": ("Attorney General", "Who is running for Delaware Attorney General in 2026"),
        "state-treasurer": ("State Treasurer", "Who is running for Delaware State Treasurer in 2026"),
        "auditor": ("Auditor of Accounts", "Who is running for Delaware Auditor of Accounts in 2026"),
    }
    for rid in STATEWIDE_PAGES:
        r = by[rid]
        short, title = statewide_titles[rid]
        desc = f"Every qualified candidate for Delaware {short} on the November 3, 2026 general election ballot, from the Department of Elections list: party, filing date and campaign website."
        h1 = f"Who's running for Delaware <span class=\"highlight\">{e(short)}</span>"
        if post_election():
            title = title.replace("Who is running for", "Who ran for") + ", and the certified result"
            desc = f"Every qualified candidate for Delaware {short} on the November 3, 2026 general election ballot and the certified result, from the Department of Elections: party, filing date, campaign website and votes."
            h1 = f"Who ran for Delaware <span class=\"highlight\">{e(short)}</span>"
        crumbs = [("Home", "/"), ("Who's on the ballot", "/candidates/"), (short, r["path"])]
        pages[r["path"]] = race_page(b, r, title, h1, desc, crumbs)
    for r in (x for x in b["races"] if x["level"] == "state-senate"):
        n = r["district"]
        title, desc, h1 = district_copy("State Senate", n)
        crumbs = [("Home", "/"), ("Who's on the ballot", "/candidates/"), ("State Senate", "/candidates/#state-senate"), (f"District {n}", r["path"])]
        pages[r["path"]] = race_page(b, r, title, h1, desc, crumbs, pager_links("/candidates/state-senate/", n, 1, 21, "Senate"))
    for r in b["senate_not_on_2026_ballot"]:
        pages[r["path"]] = off_ballot_page(b, r, pager_links("/candidates/state-senate/", r["district"], 1, 21, "Senate"))
    for r in (x for x in b["races"] if x["level"] == "state-house"):
        n = r["district"]
        title, desc, h1 = district_copy("State House", n)
        crumbs = [("Home", "/"), ("Who's on the ballot", "/candidates/"), ("State House", "/candidates/#state-house"), (f"District {n}", r["path"])]
        pages[r["path"]] = race_page(b, r, title, h1, desc, crumbs, pager_links("/candidates/state-house/", n, 1, 41, "House"))
    for county, slug in COUNTIES:
        rs = [r for r in b["races"] if r["level"] == "county" and r["county"] == county]
        if not rs:
            raise RuntimeError(f"No races parsed for {county} County")
        pages[f"/candidates/{slug}/"] = county_page(b, county, slug, rs)
    if certified():
        missing = [r["id"] for r in b["races"] if r["id"] not in certified()]
        if missing:
            raise RuntimeError(f"results-2026.json lacks {len(missing)} races (e.g. {missing[:3]}); refusing to publish partial results")
        pages["/results/2026/"] = results_page(b)
    return pages


def main() -> int:
    b = json.loads(DATA.read_text(encoding="utf-8"))
    pages = build_all(b)
    if "/candidates/us-house/" in pages:
        raise RuntimeError("Refusing to overwrite the hand-built /candidates/us-house/ page.")
    changed = 0
    for path, text in pages.items():
        changed += write_if_changed(ROOT / path.strip("/") / "index.html", text)

    # E3: the hand-built U.S. House page carries the last-result block between RESULT markers.
    uh = ROOT / "candidates" / "us-house" / "index.html"
    by = {r["id"]: r for r in b["races"]}
    block = certified_block(by["us-house"]) + last_result_block(by["us-house"], holder_note=False)
    t = uh.read_text(encoding="utf-8")
    t = replace_between(t, "<!-- RESULT:START", "<!-- RESULT:END -->", f"<!-- RESULT:START (generated by etl/pages/candidate_pages.py) -->\n{block}<!-- RESULT:END -->")
    house_data = json.loads((ROOT / "candidates" / "data" / "us-house.json").read_text(encoding="utf-8"))
    t = replace_between(t, "<!-- USHOUSE-JSONLD:START", "<!-- USHOUSE-JSONLD:END -->", us_house_jsonld_block(house_data))
    changed += write_if_changed(uh, t)

    idx = ROOT / "candidates" / "index.html"
    t = idx.read_text(encoding="utf-8")
    t2 = replace_between(t, "<!-- BALLOT:START", "<!-- BALLOT:END -->", index_block(b))
    changed += write_if_changed(idx, t2)

    sm = ROOT / "sitemap.xml"
    s = sm.read_text(encoding="utf-8")
    lm = lastmod(b)
    urls = "\n".join(f"  <url><loc>{SITE}{p}</loc><lastmod>{lm}</lastmod><priority>0.7</priority></url>" for p in sorted(pages))
    s2 = replace_between(s, "<!-- BALLOT:START", "<!-- BALLOT:END -->", f"<!-- BALLOT:START (generated) -->\n{urls}\n  <!-- BALLOT:END -->")
    changed += write_if_changed(sm, s2)
    print(f"candidate pages: {len(pages)} generated, {changed} files changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
