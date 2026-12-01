# First State Lens — Session Handoff
**2026-07-09 · FirmSide AI Civic Analytics Lab · resume contract (latest entry 2026-12-01)**

> Read this first, then `ISA.md` (project system of record, slug `fsl-civic-suite`).
> Vault context (methodology/sessions) lives separately: `first-state-lens-vault/11-Sessions/CONTEXT.md`.

---

## ▶ RESUME HERE (written 2026-12-01): post-election release + Clean Slate down, ON PREVIEW ONLY

**Branch:** `fix/2026-12-post-election-and-clean-slate` (pushed to GitHub, NOT merged to `main`, NOT on production). Built from `origin/main` 78d4029. Work was done in a clone at `~/.cache/fsl-release/first-state-lens` because the agent sandbox cannot write to `Documents/`; the Documents working copy is untouched (still on `main`, 5 bot commits behind origin).
**Preview (Cloudflare Worker version, not deployed to traffic):** https://edc68cd2-first-state-lens.mark-sanders3.workers.dev (alias https://post-election-dec1-first-state-lens.mark-sanders3.workers.dev), version `edc68cd2-4a1c-4fa5-92d2-339b90a5fa3f`, uploaded with `bunx wrangler@4 versions upload --preview-alias post-election-dec1` from a clean tree.

**Mark's decisions (2026-12-01):** (1) `/clean-slate/`: "Take it down temporarily." (2) "Update state of pages to show post election results across page(s)."

**What changed:**
1. **FU-E5 done, with a source change.** The Department did not publish `/reports/GE2026.html` (404). 2026 results live on `https://elections.delaware.gov/results/enr/GE2026.html`, fed by `Election_StatewideResults_ID_GE2026.json`. `etl/sources/de_results.py --certified 2026` now reads that JSON and writes nothing unless every row says Results Type `OFFICIAL RESULTS`, 530 of 530 precincts are reported, machine + absentee + early = total, the election id is GE2026, and all 77 ballot races match exactly one contest with none left over. State report time 2026-11-10 13:49 ET; retrieved 2026-12-01T16:54:44Z (kept on reruns while the state data is unchanged). Data: `candidates/data/results-2026.json`. Fixture: `etl/tests/fixtures/de_results_GE2026_enr_statewide.json`.
2. **Post-election mode in `etl/pages/candidate_pages.py`.** Switches on when `results-2026.json` exists: past tense ("Who ran for ..."), the dated deadline banner becomes a static strip ("The general election was held on Tuesday, November 3, 2026. The Department of Elections reports the results as official." + "Certified results" link) with no banner script, certified result first on every race page with the state's report time and our retrieval time, the 2024/2022 table relabelled "Previous general election for this seat", `/results/2026/` built (77 races). To go back to pre-election output, remove `results-2026.json` and rerun.
3. **Hand-built pages** (`/vote/`, `/candidates/`, `/candidates/us-house/`, `/campaign-finance/`, `/`): same static strip, banner script removed, past tense where the text was about the 2026 dates; standing rules on `/vote/` (eligibility, ID, absentee reasons) left in the present. Homepage "How to Vote in 2026" card is now "2026 Election Results" (links `/results/2026/`). `/candidates/` FAQ correction: two qualified U.S. House candidates (McBride, Arminio), not "McBride is the only candidate". `llms.txt`, sitemap, page dates, a11y ROUTES (+ `/results/2026/`, workflow path `results/**`) updated. `assets/election-banner.js` and its test are kept but no page loads the script now.
4. **Clean Slate down.** `clean-slate` added to `.assetsignore` (source kept in `clean-slate/index.html`), so the URL answers 404 (the site has no custom not-found page; unknown paths return an empty 404). `robots.txt` no longer names the path; `/clean-slate/` removed from a11y ROUTES; a CSS comment on `/dgi-food-access/` naming Clean Slate trimmed. `_headers` keeps its noindex rule for the day it returns. **Restore:** delete the clean-slate lines in `.assetsignore`, re-add the `Disallow: /clean-slate/` lines to `robots.txt` and `'/clean-slate/'` to `scripts/a11y-audit.js` ROUTES, or `git revert 70045d8`.

**Commits:** `8a5c6ea` (results puller), `91f4420` (generator + 69 pages + /results/2026/), `5947a6f` (hand-built pages, llms, sitemap, page dates, a11y routes), `70045d8` (Clean Slate down), then this handoff commit.

**Verification reached (rungs 1, 2, 3 on preview; 4 to 6 wait for production):**
- Unit: `python3 -m pytest etl/tests -q` 552 passed / 12 skipped; `bun test worker/` 25 pass; `bun test scripts/` 10 pass.
- Gates: JSON valid; PII gate 0 matches over `candidates/` + `results/`; em dash check 0 in added copy; HTML balance 76 changed/new pages, 0 unbalanced; no "registration closes", `data-election` or banner script on any election page.
- a11y gate run locally (puppeteer 23 + axe 4 with the cached Playwright headless shell, because the sandbox blocks Chrome's socket): every route 0 serious/critical, last line `A11Y GATE: PASS — no serious/critical WCAG 2.2 AA violations.` CI a11y workflow dispatched on the branch (see the report for its result).
- Preview: `/clean-slate/` 404, `/results/2026/` 200, every election page 200 with the new text; all 124 candidate rows in all 77 contests on the preview `/results/2026/` match a fresh download of the state file (2026-12-01T17:17:54Z). Production checked unchanged at the same time (`/clean-slate/` still 200, `/results/2026/` still 404).
- Not reached: real-browser render (not required for this hand-off), production live checks, CI on `main`.

**Production (Mark runs it; a push to `main` deploys through Workers Builds):**
```
cd /mnt/c/Users/mark/Documents/first-state-lens && git fetch origin && git checkout main && git pull --ff-only origin main && git merge --no-ff origin/fix/2026-12-post-election-and-clean-slate -m "Merge: 2026 post-election pages and certified results; Clean Slate down" && git push origin main
```
If the weekly bot touched `sitemap.xml` or `page-dates.json` in between and the merge stops on a conflict, rerun `python3 -m etl.pages.candidate_pages && python3 -m etl.pages.page_dates` on the merge, add those two files and finish the merge. Do NOT use `wrangler versions deploy edc68cd2...` for production: `main` would not carry the change and the next bot push would undo it.

**After production (next session):** poll `https://firststatelens.com/results/2026/` (200) and `/clean-slate/` (404); read the a11y CI run on the merge commit; Search Console inspection of `/results/2026/` after 48 hours.

**Still open / not done here:**
- `/offices/` still lists 2026 as the next regular election for seats that were on the 2026 ballot, and "current holder" stays until swearing-in (federal Jan 3; state Jan 12 for the 154th). That is the planned roster roll (item 5 of the old FU-E5 runbook), not part of this release.
- `/my-delaware/` and the `/candidates/` lookup still say "your 2026 ballot" (still accurate as a lookup of what was on it); not changed.
- The `candidates-daily` job stopped itself after 2026-11-04, so nothing will regenerate these pages unattended. If it is ever run by hand, the generator stays in post-election mode because `results-2026.json` is committed.

---

## (previous) RESUME HERE (written 2026-10-14, end of session)

**Commit:** latest handoff commit on `main` (pushed; tree clean; 0 ahead / 0 behind). Tests at handoff: `python3 -m pytest etl/tests -q` 447 passed / 12 skipped / 0 failed; `bun test worker/` 25 pass; `bun test scripts/election-banner.test.ts` 10 pass; a11y CI success on `5a333f7` (every 2026-10-14 commit green).
**In flight:** nothing half-built. All work is on production and verified.
**Next action (in order):** (1) when Mark says the WAF rule is deployed, run FU-RL; (2) FU-E5 on Nov 5-6 (runbook below); (3) roll Office Registry + bill tracker to the 154th in January; (4) Y10 once FOIA records arrive.
**Rollback envelope:** every change is additive and individually revertible on `main`. Largest: water rebuild `git revert 5a333f7 49b95f1` (restores the old page, but also the old wrong figures; prefer fixing forward); My Delaware `git revert f14f1be` (also removes `school_district` from the Worker); E3 `git revert ec4a39b`; bill tracker `git revert 5a05d2a` (SB 272 stays at /bill-tracker/sb-272/). Cloudflare: `bunx wrangler rollback`.

**Mark's ask (2026-10-14):** "get the rest of the election focused pages up and complete the rest of planned build". Done on production today, each item pushed, live-checked and a11y-green: E3, E5 machinery, FU-E1B-AUDIT, phone-width check, Y1, Y2, Y3, Y4, Y7, Y8, Y9. Y5 full-session bill tracker also live (`5a05d2a`, 1,484 items, own weekly workflow; roll to the 154th by changing CURRENT_SESSION in etl/sources/de_legis_bills.py, first 154th run with --min-rows 1). Evidence per item is in `ISA.md` (2026-10-14 section).

**⏰ FU-E5, Thu Nov 5 to Fri Nov 6 (certified results):**
1. After the Boards of Canvass certify (Nov 5, 10 a.m.), check `https://elections.delaware.gov/reports/GE2026.html` says OFFICIAL RESULTS.
2. `python3 -m etl.sources.de_results --out candidates/data --certified 2026` (refuses an UNOFFICIAL page or any race it cannot match; read the error, never force it).
3. `python3 -m etl.pages.candidate_pages` adds a certified section to every race page and builds `/results/2026/` (sitemap included automatically).
4. Add `/results/2026/` to a11y ROUTES, `llms.txt`, and a link from `/candidates/`; push; live-check 3 pages; read the a11y run.
5. Then the roster roll: Office Registry (`offices/data/registry.json`) holders change at swearing-in (federal Jan 3; state Jan 12 for the 154th; county per office); `python3 -m etl.office_registry` validates. Bill tracker rolls to session 154 by its one session value.

**Mark's calls (open):**
- (a) DECIDED option A (free WAF rule); Mark creates it in the dashboard, then FU-RL.
- (b) DONE: Census key received; Y6 shipped. Delete `Desktop/Census API Key.txt` when convenient.
- (c) Send the New Castle + Sussex FOIA drafts (Y10).
- (d) DECIDED (Mark): vendor names stay exactly as the state publishes them.
- (e) DECIDED (Mark): state figures are published as the state publishes them (2025 fatality crashes 98 matches the dataset).
- (f) Inspections: 48 business names carry broken characters from the state file (e.g. "Caf�"); left as published.
- (g) Charter School of Wilmington and Delaware Military Academy are counted inside Red Clay in the report card data, so they have no pages of their own (the Red Clay page says so).

**Done later 2026-10-14:** Y6 childcare near you (Census key now in ~/.claude/.env); FU-YR-AUDIT (codex, all HIGH/MEDIUM fixed, live figures re-checked by me). **Owed: FU-RL** verify the WAF rate limit after Mark creates it (rule: URI Path equals /api/districts, 10 requests / 10 s, Block 10 s): fire 15 POSTs in a burst, expect Cloudflare's own 429 page after about 10. Note: `codex exec` needs `< /dev/null` or it waits on stdin forever; its sandbox cannot reach data APIs, so live figure checks must be run outside it.

**Gotchas learned today:**
- XML comments cannot contain `--`; a sitemap marker comment with `--print-sitemap` broke the sitemap parse.
- Production pages cannot be iframed (frame headers), so the 390 px check runs on the local copy after a sha256 match with production. Windows headless Chrome cannot go below 512 px wide.
- `newcastlede.gov` blocks scripted requests (Cloudflare); the Interceptor browser reads it.
- EPA SDWIS `STATE_CODE` is the mailing state. Use `PRIMACY_AGENCY_CODE=DE`.

---

## (previous) RESUME HERE (written 2026-10-06, for the 2026-10-07 session)

**Read first:** `docs/UPGRADE-PLAN.md` (scope + builder rules), then the 2026-10-06 section below.

**Commit:** see the header of the latest handoff commit on `main` (pushed; tree clean; 0 ahead / 0 behind at handoff). Tests at handoff:
- `python3 -m pytest etl/tests/test_de_candidates.py -q`: 48 passed
- `bun test worker/`: 23 passed
- `bun test scripts/election-banner.test.ts`: 10 passed
- a11y CI: success on `b9dabcf`
- daily ballot job: success, run 37407665023

**In flight:** nothing half-built. Everything shipped is live and verified on production.

**Automations running unattended until you return:**
- `candidates-daily.yml` at 11:00 UTC: ballot refresh. It commits only on change and stops itself after 2026-11-04.
- `refresh-all.yml`, Mondays 09:00 UTC.
- The deadline banner changes its message by date and hour on its own.

**Next action (in order):**
1. **Mark's calls.**
   - (a) Platform rate limit on `/api/districts`. Pricing is unpublished, so this is a spend decision.
   - (b) The Census key, for the Y6 childcare refresh.
   - (c) Send the New Castle County and Sussex FOIA drafts (Desktop `TrazynOutPut/2026-10-05_fsl-expansion-ideate/REASSESSMENT-RECORDS-REQUEST.md`).
2. **E3, last result per seat, due Wed Oct 21.**
   - Parse the Department of Elections results archive for 2024 State House and 2022 for the Senate seats up now.
   - Raw counts only, no margin labels.
   - Time-box the parser to 2 hours; if it isn't clean, ship statewide-only.
   - The official result pages under `elections.delaware.gov/reports/GE2022.html` and `GE2024.html` are large HTML tables. The research agent read them through a converter, so parse the raw HTML.
3. **Owed checks.**
   - FU-E1B-AUDIT: cross-vendor audit of the E1b record content.
   - Phone-width browser check of `/candidates/us-senate/` and `/candidates/auditor/`. The shared Interceptor browser stopped answering `eval` at handoff, so run `bash ~/.claude/PAI/TOOLS/Scrape/interceptor-up.sh --status` first.
4. **E5, certified results, Nov 5-6.** Then the year-round list in `docs/UPGRADE-PLAN.md` §A5, in order.

**Rollback envelope:** every change this session is additive and individually revertible on `main`.
- E2 lookup: `git revert 661d058 3c6b83b`. This also needs the `main` and `assets.run_worker_first` lines removed from `wrangler.jsonc`, which the revert does. The site falls back to static assets only.
- E1b records: `git revert f45700a`. The pages return to thin records.
- Cato hardening: `git revert 423a0c2`. Not recommended.
- Daily job: disable `candidates-daily.yml` in GitHub Actions.
- Cloudflare: `bunx wrangler rollback` to the previous version (`8f03c7ab…`, 2026-09-28).

---

## 2026-10-06: E2 lookup + E1b statewide records LIVE; Cato fixes; E4 dropped (LATEST)

**Commits on main, all pushed:** `423a0c2` (Cato fixes to the E1 puller), `3c6b83b` and `661d058` (E2 lookup), `e2f80f6` (E4 decision), `f45700a` (E1b records), `b9dabcf` (a11y CI triggers). The a11y CI passes on `b9dabcf`. The daily job was verified twice, most recently in run 37407665023: tests pass, the PII grep is clean, and it regenerates byte-identical output.

**E2 "Find your 2026 ballot"** lives on `/candidates/`.
- `worker/index.js` serves POST `/api/districts`. `wrangler.jsonc` now has `main` and runs the Worker first only for `/api/*`.
- Street address: the Census geocoder returns SD, HD and county. The Worker then runs point-in-polygon against FirstMap county districts (`worker/data/county-districts.json`), with a 30 m near-line refusal.
- ZIP: answered from the bundled table (`worker/data/zip-districts.json`, 68 ZIPs).
- Requires a same-site Origin, a JSON body of 2 KB or less, and a best-effort throttle. Logs, invocation logs and traces are explicitly off.
- Read-back on the deployed script: observability null, logpush false, no tail consumers.
- `DEV_ORIGIN` exists for local testing only: `wrangler dev --var DEV_ORIGIN:http://127.0.0.1:8787`.
- 23 worker tests: `bun test worker/`.

**E1b** adds full records on `/candidates/{us-senate,attorney-general,state-treasurer,auditor}/`.
- The data is `candidates/data/records/*.json`, rendered statically by `etl/pages/candidate_pages.py`. U.S. Senate finance comes from `campaign-finance/data` (FEC).
- Every vote and quote was re-verified against its source. Research raw data and my checker are in the job tmp folder and are not committed.

**OWED / Mark's calls:**
- (1) Platform rate limit on `/api/districts` (Workers rate-limit binding or a WAF rule). Pricing is unpublished, so this is a spend call.
- (2) FU-E1B-AUDIT: a cross-vendor audit of the E1b record content.
- (3) Phone-width browser check of the record pages. The shared browser was unresponsive.
- (4) Account-level Logpush jobs are unverified (token permission).
- (5) U.S. House remains hand-built, and its FEC totals are from 2026-08-26.

**NEXT:**
- E3, last result per seat, by Oct 21. Time-box the results-archive parser to 2 hours.
- E5, certified results, Nov 5-6.
- Then the year-round list, in order: Office Registry, water rebuild, school pages, My Delaware, bill tracker, childcare (Census key), inspections, road safety, contracts, NCC/Sussex reassessment (FOIA).

---

## 2026-10-05 (late): E1 full 2026 ballot LIVE (LATEST)

**Commits:** `c82e366` (docs/UPGRADE-PLAN.md, the full scope and builder instructions; read it first), `897595b` (E1). Pushed to `main`. The a11y CI passes on `897595b`. The daily workflow was verified by manual dispatch, run 37404861006: success, 0 changes.

**Live:**
- `/candidates/` lists every race: 124 qualified candidates across 77 races.
- 69 static race pages:
  - statewide: `/candidates/{us-senate,attorney-general,state-treasurer,auditor}/`
  - `/candidates/state-senate/district-1..21/`. The 10 districts not on the 2026 ballot state the 2024/2028 cycle, with both state lists as sources.
  - `/candidates/state-house/district-1..41/`
  - `/candidates/{new-castle,kent,sussex}-county/`
- Public-role fields only.
- Checks run on production: all 72 sitemap ballot URLs return 200, a live PII grep is clean, names are present without JS, and six pages were checked in real Chrome.

**How it works:**
- `etl/sources/de_candidates.py` handles parsing, the PII gate and the guards.
- `etl/pages/candidate_pages.py` generates the pages. It rewrites `candidates/index.html` and `sitemap.xml` only between the `BALLOT:START`/`BALLOT:END` markers, and never touches `/candidates/us-house/`.
- `.github/workflows/candidates-daily.yml` runs at 11:00 UTC. Scheduled runs stop after 2026-11-04.
- **Do not put the generator under any `build/` folder**: `.gitignore` ignores `build/`, which is why it lives in `etl/pages/`.
- Fixtures: `de_candidates_2026-10-05.html` (redacted) and `de_candidates_shapes.html` (synthetic). **Never commit a raw copy of the state page.** It carries candidates' home addresses and phones.

**Forge review folded:** no CRITICAL or HIGH findings. Fixed:
- M1: a withdrawn incumbent is never called a candidate.
- M2 to M4: unknown status, missing filed date, unparsed website and an incomplete Senate set all raise.
- M5: stronger PII patterns plus a name sanity check.
- L6, L7, L10 to L12, L14.

**OWED:**
- FU-E1-AUDIT: a true cross-vendor (codex) audit. Forge reviewed in-session, not through GPT.
- L8: `/candidates/us-house/` is hand-built and not refreshed by the daily job. Re-check it by hand when the state list changes for that race.
- L13: incumbent match is last name only (no false positives today).
- Daily commits from `GITHUB_TOKEN` do not trigger a11y CI (same as refresh-all).

**NEXT:**
- E1b by Wed Oct 14: full records for U.S. Senate, AG, Treasurer, Auditor.
- E2 by Fri Oct 16: address lookup Worker.
- E3 and E4 by Oct 21.
- Mark brings the Census key 2026-10-06 (Y6 childcare refresh).

---

## 2026-10-05: Election expansion begins (LATEST)

**Commits:** `fa4b427` House fix, `e062035` /vote/ + banner, `e791bc0` homepage banner styling. All on `main`, pushed. a11y CI PASS on all 16 routes (run on `e791bc0`).

**Shipped and live-verified (real Chrome, production):**
- **/candidates/us-house/ corrected.** It said McBride was the only candidate. Joseph "Dr. Joe" Arminio (R) has been Qualified since filing 7/14/2026; he is added with identical fields. Lee Murphy (R) withdrew 7/21 (noted). FEC totals for all three refreshed to 2026-08-26.
- **/vote/ How to Vote in Delaware 2026.** Dates come from the Department of Elections 2026 Election Calendar PDF, absentee reasons from the state application (15 Del. C. § 5502), ID rules from the Department's photo ID notice, and registration from votereg.html. The Department's WAF blocks /elections/general/general.html for scripted requests; the other pages and the PDFs are readable.
- **Dated deadline banner.** `assets/election-banner.js` is a pure `bannerFor(iso, hour)`, pinned by `scripts/election-banner.test.ts` (10 tests, every hour Oct 5 to Nov 5), and hides after Nov 5. It runs on /, /vote/, /candidates/, /candidates/us-house/ and /campaign-finance/. **Gotcha: the homepage does NOT load assets/fsl.css**, so its banner CSS is duplicated inline in index.html. The first push failed a11y contrast for exactly this reason.
- The a11y ROUTES now include /vote/, /candidates/, /candidates/us-house/ and /candidates/method/. All pass.

**Plan + decisions:** `~/.claude/PAI/MEMORY/WORK/20261005-fsl-expansion-ideate/BUILD-PLAN.md` (Desktop mirror `TrazynOutPut/2026-10-05_fsl-expansion-ideate/`). Mark decided:
- Not attending ZipCode, so the full slate goes ahead.
- Public-role candidate fields only (no addresses or phones).
- Certified results the day after the election.
- Thin records for state and county races; full records for the 5 statewide/federal races.
- Restaurant inspections published raw and dated.
- A FOIA draft for New Castle and Sussex reassessment data (`REASSESSMENT-RECORDS-REQUEST.md` on the Desktop; Mark sends it).

**NEXT: Wave 2, ship by Fri Oct 16.** Build the full-ballot puller (state candidate list, public-role fields only, a grep gate for address/phone), then static per-district pages, then the address-lookup Worker (Census geocoder, no logs). Lead for Wave 3b: the state publishes `/candidates/campaignfinance/non_filers.html` and `cf_picfailedtofile.html`, which may answer filing status without scraping CFRS. The 30-day general report is due Oct 6.

---

## 2026-08-25 — Reassessment (Kent): the 8th & FINAL dashboard (LATEST · LIVE + PUBLIC · SUITE COMPLETE)

**Commit:** `d25845b` on `main`, pushed to `scyfli/first-state-lens`. Tree clean, 0 ahead. (Two commits this session: `6e33a03` build + `d25845b` Forge-hardening, rebased over 5 remote `refresh-all` weekly-cron data commits — the cron is working.)

**Mark's ask:** "catch up on the site build in completion." The 8-dashboard civic suite now has all 8 dashboards live; Reassessment (Kent) was the only unbuilt one.

**What shipped (all live + verified on production):**
- **`reassessment/index.html` LIVE at https://firststatelens.com/reassessment/** — aggregate Kent County assessed-value dashboard. Median-led KPIs ($283,600 median / $329,200 single-family median / $29.4B roll / $9.1B land–$20.3B improvements), residential-median table, per-use table (top-20 + folded remainder), neutrality "how to read" header.
- **`etl/sources/kent_reassessment.py`** — keyless puller off Kent's open ArcGIS parcels layer `https://gis.kentcountyde.gov/server/rest/services/Parcels/Parcels/FeatureServer/0` (the AGOL org root 400s; the on-prem server directory is the live path). AGGREGATE stats only — never reads owner PII. Silent-zero + silent-PARTIAL (by-use vs valued reconciliation, 99.88% coverage) guards. Ran standalone → real data. Wired into `refresh-all.yml` (run line + artifact + git-add).
- Wire-ins: homepage card (accent `#c99a6b`) + homepage JSON-LD dataset + `sitemap.xml` + `llms.txt` + a11y ROUTES (`/reassessment/`).
- **ISC-46 + ISC-47 closed** (ISA `fsl-civic-suite` 74/120); Features verdict Reassessment PARTIAL→GO.

**Neutrality doctrine applied (Advisor-shaped — assessment is the most-misread civic dataset):** median-led (not the mean, which is disclosed in-context as skewed); segmented by property use (no blended "typical property"); **no tax figure ever computed**; no old-vs-new delta (basis change would manufacture a false spike); the 36¢→5.72¢ rate rollback stated as a sourced fact (inline Delaware Public Media link), not reassurance.

**Verification (rungs reached):** puller stdout + JSON read-back; page/data/homepage HTTP 200; **real Chromium render of the LIVE production URL** — all KPIs populated, 0 console errors, full-page screenshot reviewed; neutrality grep 0 hits; tax-leak grep = disclaimers only. a11y axe run happens in **CI post-push** (puppeteer absent locally — rung named, not asserted). **Forge (GPT-5.4) audit: no CRITICAL/HIGH, ship-ready** — applied its fixes before push (even-count median averages two middle rows, `where`-clause single-quote escaping, grouped `resultRecordCount=2000`, partial-publish reconciliation guard, rate-figure citation).

**IN-FLIGHT / open (next session — all Mark-gated, none blocking):**
1. **CI a11y confirm.** The push triggers the axe workflow on `/reassessment/`; confirm it went green (I verified structure + the passing template locally, not the axe run itself).
2. **Google Search Console** — submit `https://firststatelens.com/sitemap.xml`. Now the top lever: the suite is complete + fully indexable, undiscovered until submitted.
3. **Childcare local refresh** — still needs Mark's Census key for a local `firstmap_childcare` run (GitHub secret is write-only; FirstMap blocks GitHub-cloud IPs).
4. **DGI MMG county join** finish (Kent + New Castle real values) + grant-to-tract geocoding — DGI is live, this is refinement.
5. **methodology.firststatelens.com** subdomain still forthcoming (referenced in llms.txt/about).
6. **Clean Slate** stays HELD — no machine-readable DELJIS/SBI clearance dataset exists to publish honestly (FOIA-gated).

**Rollback:** the whole dashboard is additive — `git revert d25845b 6e33a03` removes `reassessment/` + all wire-ins; the 7 live dashboards are untouched. To un-index only: drop the `/reassessment/` sitemap line + add `<meta robots noindex>`.

**Next action on resume:** confirm the CI a11y run is green on HEAD; then the suite is content-complete and the work shifts to the Mark-gated fast-follows (GSC submission first). No FSL build work is queued.

---

## 2026-07-23 — Data refresh + FEC dashboard (LIVE + PUBLIC)

**Commit:** `9330b0c` on `main`, pushed to `scyfli/first-state-lens`. Tree clean, 0 ahead. a11y CI **green** on this commit (all routes incl. new `/campaign-finance/`, 0 serious/critical).

**Mark's ask:** "update all dashboards, unblock the rest, get these pages up, find all data sources and make sure they have what we need end to end." Hold Clean Slate.

**Root cause found + fixed:** the 6 main dashboards were frozen at the 2026-06-15 build — NO CI workflow refreshed them (only bill-tracker + dgi ran on cron).

**What shipped (all live + render-verified):**
- **Keyless refresh** (`d6145a4`): Federal FY2024→**FY2025** (12,678 awards), Spending FY2025→**FY2026** ($17.03B), Water + Schools re-verified current. Render-verified Federal+Spending display new data.
- **`refresh-all.yml` CI workflow** (`7059e4e`) built + ran (run 30053107655 success → commit `0aecb85`): weekly Mon 09:00 UTC cron + manual dispatch; runs all pullers with existing CENSUS/OPENSTATES secrets + FEC secret, commits data back. **Votes refreshed live** (2026-07-23) via the OpenStates secret.
- **FEC Federal Campaign Finance dashboard** (`e450f8b`/`9330b0c`, ISC-45): **LIVE + PUBLIC** at `firststatelens.com/campaign-finance/`. 19 DE 2026 candidates, $11.53M raised (McBride $4.66M House, Coons $6.66M Senate). Strict-neutrality (raw filed numbers, party as factual label, NO ranking/colors/bars, FEC≠ballot caveat). `etl/sources/fec_de.py` (silent-zero guard) + page + homepage card + sitemap + a11y route + refresh-all wiring. `FEC_API_KEY` set as repo secret (Mark's api.data.gov key). **Live production render-verified.**
- **data.gov question answered:** `GSA/data.gov` repo = catalog website source (no datasets); the real lever = the free api.data.gov key (unlocks FEC), now in hand.

**IN-FLIGHT / open (next session):**
1. **Childcare did NOT refresh — blocked.** FirstMap GIS (`enterprise.firstmap.delaware.gov`) times out from GitHub cloud IPs (reachable from WSL in 0.08s). Childcare stays June-15 (low-harm, slow-changing, dated on-page). **Fix: run `firstmap_childcare` puller locally with the Census key** (needs Mark to provide CENSUS key — GitHub secret is write-only), or a self-hosted runner. **NEXT ACTION: get Census key → `CENSUS_API_KEY=… python3 -m etl.sources.firstmap_childcare --out childcare/data` locally → commit.**
2. **Neighbor bug flagged:** Candidates dashboard states "US Senate NOT up in 2026" but FEC shows a live 2026 DE Senate race (Coons). Coons's seat IS up Nov 2026 → the Candidates claim is likely wrong. Reconcile before it misleads.
3. **Still unbuilt (buildable, keyless/have-key):** DGI MMG county join finish; Reassessment-Kent (ISC-46).

**Rollback:** keyless refresh `git revert d6145a4`; FEC dashboard `git revert 9330b0c e450f8b` (removes /campaign-finance/, additive-only — the 8 live dashboards untouched); refresh-all workflow `git rm .github/workflows/refresh-all.yml`.

---

## 2026-07-14 — Candidate Reveal (LIVE + PUBLIC)

**Commit:** `3ed66c1` on `main`, pushed to `scyfli/first-state-lens`. Tree clean, 0 ahead.
**Verification:** 12/12 source URLs 200 (0 404s) · neutrality grep clean · real-browser render on **live** firststatelens.com/candidates/us-house/ (2 candidates, "About this slate" banner, no JS errors).

**What shipped:** the held 7/9 build flipped **public**. Re-pulled the final slate against the DE certified list (stamped "Updated 2026-07-14 07:56 PM", post noon deadline): **Sarah McBride is the only qualified candidate** for U.S. House at-large. **John Whalen III** (FEC-registered) did NOT make the DE ballot — kept (Mark's call) with a neutral sourced status ("Registered with the FEC; does not appear on the Delaware certified candidate list; not on the Nov 3 ballot"). Hold removed: `robots.txt` `Disallow /candidates/` dropped · `sitemap.xml` +3 candidate routes · homepage violet "Who's on the Ballot" card · us-house banner "not final"→"About this slate" · `candidates/index.html` FAQ+JSON-LD updated · `us-house.json`+`manifest.json` regenerated (final slate_note, generated_at 2026-07-14).

**In-flight:** none. Reveal complete + verified. Session ended on an advisory question.

**THE NEXT DECISION (Mark's pick):** which race next. Verified: the ONLY statewide/federal 2026 DE ballot races besides US House are **State Treasurer** (open seat, contested field) and **Auditor of Accounts** (York D inc). US Senate + AG + Governor + Lt Gov + Insurance are NOT up in 2026 (the plan wrongly listed US Senate + AG — corrected). Both remaining are executive (no roll-calls) but finance = manual state CFRS. **Trazyn rec:** Auditor first (smallest, proves CFRS path) → then Treasurer (open-seat, high value); OR build the ETL puller (FEC+Congress+LegiScan+CFRS) so races become "add JSON rows" (the spec's real scale step). State House/Senate districts + county = puller-scale, not same-day.

**Next session first action:** ask Mark which he picked (Auditor / Treasurer / puller); on Auditor, author the record (York filing + bio + CFRS finance + quoted positions; legislative_record absent = executive), link-check, neutrality grep, render-verify, add sitemap + homepage card, deploy.

**Rollback:** last known-good `3ed66c1` (reveal); prior held state `4e2412e`. To un-reveal: re-add `Disallow: /candidates/`, remove the 3 sitemap routes + homepage card, push.

---

## 2026-07-09 — Candidate Record slice (held build — superseded by the 7/14 reveal above)

**What shipped:** a new `/candidates/` section — the Candidate Stat Line, one standardized primary-sourced record rendered four ways (Explainer `/candidates/`, Compare + Docket `/candidates/us-house/`, Method `/candidates/method/`). One data contract `candidates/data/us-house.json`; all views read it. Slice target = **DE U.S. House at-large 2026**. Accent violet (neither-party). JSON-LD: Person/ItemList/FAQPage/CreativeWork.

**Data is real + verified:** McBride (incumbent, fully populated — 5 real 119th-Congress roll calls verified against House Clerk EVS XML, house.gov bio, one current-cycle sourced quote, FEC finance $3.92M) + Whalen (challenger — FEC-registered but NOT yet on the DE state list as of 7/9, stated plainly; FEC finance $0/$98; 2024-cycle quotes intentionally omitted). All 12 source URLs live-checked 200. Interceptor + production-parity render verified. Neutrality enforced in render: absence stated not blank, finance raw (no magnitude bars), positions quote-only.

**Commit:** `2e934ea` on `main`, pushed to `scyfli/first-state-lens`. Tree clean.

**HELD (deliberately):** `/candidates/*` is noindex (`_headers`) + Disallow (`robots.txt`) + NOT in sitemap + unlinked from homepage. Live-verified: `curl -sI https://firststatelens.com/candidates/us-house/` → `x-robots-tag: noindex`.

**⏰ NEXT ACTION (the July 14 flip — reminder set: Telegram cron 9am ET + Google Calendar email, both fire 7/14):**
1. After noon **July 14 2026** (filing deadline), re-pull the final DE US House candidate list (`elections.delaware.gov/candidates/candidatelist/genl_fcddt_2026.html`).
2. Confirm Whalen's ballot status; ADD any candidates who newly filed (author their record from primary sources, same fields).
3. Re-verify every source URL + McBride's votes.
4. **Public flip in one move:** remove the `/candidates/*` block from `_headers`, remove `Disallow: /candidates/` from `robots.txt`, add the 3 routes to `sitemap.xml`, add a homepage card. Then Interceptor live-verify + GSC.

**Scale step (after flip):** second office = a State Senate/House district → proves the harder LegiScan (roll-calls) + CFRS (finance) path. Full spec + data-source map: `~/.claude/PAI/MEMORY/WORK/20260709-fsl-midterm-ideate/SLICE-SPEC.md` (mirror `Desktop/TrazynOutPut/2026-07-09_fsl-candidate-statline/`).

**Rollback:** `git revert 2e934ea` removes the whole `/candidates/` section (held pages, additive-only — the 8 live dashboards untouched).

**Companion (separate repo, shipped):** firmsideai.com preview article `In Delaware, the ballot is the people` LIVE at `firmsideai.com/ballot-is-the-people` + Newsletter card (repo `FirmSideAI-Website` `44d10c6`); branded cover `ballot-og.png` (1280×720). LinkedIn newsletter draft + cover for Mark to post 7/10: `Desktop/TrazynOutPut/2026-07-09_fsl-candidate-statline/LINKEDIN-NEWSLETTER-v1.md`.

---

## 2026-06-22 — Public launch (prior context)

## Where we are (one paragraph)
**PUBLIC LAUNCH COMPLETE.** firststatelens.com is live in full public production. The six post-pivot dashboards (Schools, Water, Spending, Federal, Childcare, Votes) plus the homepage are public + indexable; DGI Food Access + Clean Slate are HELD (gated + noindex + robots-disallowed + unlinked) pending a de-advocacy rebuild. This session: found CI red and fixed it (a shared `color-contrast` defect — the per-KPI source citations + footer + in-table links all failed WCAG AA; one CSS pass turned all 6 green), ran a 9-page parallel content audit (the 6 new pages passed the neutrality rubric, the 2 oldest failed on advocacy framing + placeholder data → held), then executed the RED flip (removed noindex + the password gate from the 6, scoped noindex to the held dirs, added robots.txt + sitemap.xml, pulled the held cards + soft-launch copy from the homepage). All live-verified.

## Commit
- **HEAD: `d6b984e`** on `main`, pushed to `origin/main` (`scyfli/first-state-lens`). Tree clean.
- Session commits: `46d1fb8` a11y kpi-source contrast + widened CI paths · `0846928` a11y footer + base link color (a11y GREEN) · `fb397c1` ISA ISC-8 · `2e5b464` **PUBLIC LAUNCH flip** · `d6b984e` ISA D18/D19 launch record.
- **a11y CI GREEN** on the launch commit `2e5b464` (run 27980626995 = PASS, all 9 routes 0 serious/critical).

## Live-verified (2026-06-22)
- home / water / votes → 200, **no** X-Robots-Tag (indexable). dgi / clean-slate → 200, **noindex** (held).
- robots.txt + sitemap.xml → 200. water renders ungated with neutrality header. Homepage: 6 cards, 0 held-page links, 0 gate/soft-launch strings.

## In-flight / fast-follows (mostly Mark's manual)
1. **Google Search Console** — submit `https://firststatelens.com/sitemap.xml`. This is the actual "tell Google" step; site is public + indexable but undiscovered until submitted. (Mark)
2. **Delete `Desktop/First State Lens Keys.txt`** — sensitive file, still owed from 2026-06-15. (Mark)
3. **CI secret wiring** — add `OPENSTATES_API_KEY` + `FEC_API_KEY` as repo secrets + extend the ETL workflow to run those pullers (same as `CENSUS_API_KEY`). Until then Votes + Childcare serve their committed June-15 snapshots (accurate, dated). (ISA D16)
4. **Held-page rebuild — STATUS 2026-07-05:**
   - **DGI Food Access → LIVE + PUBLIC.** De-advocacy rewrite done (descriptive hero, neutrality header + firewall line, removed equity-test framing / parity scenarios / On-the-Record politician quotes / tone-danger KPIs / placeholder county bars), narrowed to real data (real Cycle-5 grant list + map layers + sourced MMG figures; hardcoded equity ratio dropped), password gate + noindex removed, un-held across robots.txt / _headers / sitemap.xml / homepage card. Live-verified indexable, neutrality grep clean. **Remaining (not blocking):** finish the MMG county join (Kent + New Castle real values) + grant-to-tract geocoding, then wire KPIs to a generated `data/*.json` instead of hardcoded HTML.
   - **Clean Slate → de-advocated but STILL HELD.** Copy rewritten neutral (killed the 47-year self-authored projection, the "promised/reprehensible/Promise-vs-Reality/What-Would-It-Take" framing, the advocacy quote wall; added an honest neutrality header that discloses there is no live feed). Kept noindex + gate. **Blocker to launch: it has no real dataset** — every figure is news-reported or self-projected. Needs a real DELJIS/SBI clearance source (FOIA or published report) before it can honestly go public.
   - Plus unbuilt **FEC campaign finance** (Wave 2 #2) + **Reassessment-Kent** (Wave 3).
5. **Homepage voice (my choices, pending Mark's review)** — status pill set to "LIVE · DELAWARE", footer to "PUBLIC RELEASE · FIRMSIDE AI · CIVIC ANALYTICS LAB". Reword if not his.

## Content artifacts shipped (not in this repo — `Desktop/TrazynOutPut/2026-06-22_fsl-article/`)
- `FSL-header.png` — 1280×720 titled header image built from the real logo ("Data to the People").
- `ARTICLE-v1.md` — 514-word equity-mission article with all 6 dashboard links (M14 + condescension gates clean).
- `POST-FOR-ARTICLE.md` — 167-word LinkedIn post that runs the article.
- `2026-06-22_fsl-linkedin-nonprofits/POST-v1.md` — earlier nonprofit-first teaser post.
- Open: Mark publishes the article (cover = FSL-header.png) then the post; optional hashtag set; optional 2x image re-render.

## Next action (in order)
1. If continuing FSL build: pick up the **held-page rebuild** (DGI + Clean Slate to the neutrality standard) OR build **FEC campaign finance** (data.gov key in the keys file; probe `api.open.fec.gov` before building, per the probe-before-build pattern).
2. Wire the two CI secrets (#3 above) so Votes/Childcare refresh.
3. Nudge Mark on the manual fast-follows (GSC, keys-file deletion).

## Rollback envelope
- Need to un-launch (re-gate everything)? `git revert 2e5b464` restores noindex + the password gate on the 6 + the soft-launch homepage. Held pages were untouched by the flip, so they're unaffected.
- a11y contrast fix bad? `git revert 0846928 46d1fb8` (bars/citations revert to the low-contrast color; not a crash).
- DGI pipeline untouched all session (additive-only invariant held).

## Verify on resume
- `git status` clean; `git log origin/main -1` = `d6b984e` (or later).
- Live: `curl -sI https://firststatelens.com/ | grep -i x-robots` → absent (public); `curl -sI https://firststatelens.com/dgi-food-access/ | grep -i x-robots` → noindex (held).
- a11y CI green on HEAD; DGI ETL cron green (last run 2026-06-21).
