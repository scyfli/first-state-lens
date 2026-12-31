"""Offline tests for etl.sources.lens_points. Fixtures are synthetic: no real people or places."""

from __future__ import annotations

import copy
import json
import random
from pathlib import Path

import pytest
import requests

from etl.sources import lens_points as lp

FX = Path(__file__).resolve().parent / "fixtures"
SMALL = {"min_food": 1, "min_childcare": 1, "min_schools": 1}


def fixture(name: str) -> dict:
    return json.loads((FX / name).read_text(encoding="utf-8"))


class Response:
    def __init__(self, data, status: int = 200):
        self.data, self.status_code = data, status

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


class Site:
    """A temporary repo root plus fake servers; edit .local or .feeds, then run()."""

    def __init__(self, root: Path):
        self.root, self.out = root, root / "out"
        self.local, self.feeds = fixture("lens_local.json"), fixture("lens_feeds.json")
        self.calls: list[tuple[str, dict, dict]] = []

    @property
    def target(self) -> Path:
        return self.out / "points.json"

    def get(self, url, params=None, headers=None, timeout=None):
        assert timeout, "every request needs a timeout"
        self.calls.append((url, params, headers))
        key = {lp.FOOD_URL: "food", lp.CHILDCARE_URL: "childcare",
               lp.CHILDCARE_META_URL: "meta", lp.SCHOOLS_URL: "schools"}[url]
        return Response(copy.deepcopy(self.feeds[key]))

    def run(self, **minimums) -> int:
        files = {"inspections/data/manifest.json": "manifest", "inspections/data/towns/testville.json": "town",
                 "inspections/data/search-index.json": "search", "offices/data/registry.json": "registry",
                 "assets/lens-base.json": "base"}
        for name, key in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if self.local[key] is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(json.dumps(self.local[key]), encoding="utf-8")
        return lp.main(["--out", str(self.out)], **{**SMALL, **minimums})

    def payload(self) -> dict:
        return json.loads(self.target.read_text(encoding="utf-8"))


@pytest.fixture
def site(tmp_path, monkeypatch) -> Site:
    s = Site(tmp_path)
    monkeypatch.setattr(lp, "ROOT", tmp_path)
    monkeypatch.setattr(lp.requests, "get", s.get)
    monkeypatch.setattr(lp.time, "sleep", lambda _: None)
    return s


def test_end_to_end_rows(site):
    assert site.run() == 0
    p = site.payload()
    assert p["desc"] == ["Clean Hands", "Food Labels", "No description listed"]
    assert p["food"] == [
        ["alpha Test Diner", "2 Sample St", "Testville", -75.6, 39.1, "2026-02-01", [], "/inspections/testville/#e-1234567890"],
        ["Unlinked Test Bar", "7 Sample St", "Testville", -75.1, 38.65, "2026-02-01", [0], None],
        ["Zebra Test Cafe", "1 Sample St", "Testville", -75.6, 39.5, "2026-03-02", [0, 1, 2], "/inspections/testville/#e-aaaaaaaaa1"],
    ]
    assert p["childcare"] == [
        ["A Test Place", "200 Sample Avenue", "Testville", -75.6, 38.6, None, "6 weeks through 6 years"],
        ["Little Test Children's Center, LLC", "100 West 11th Street", "Testville", -75.6, 39.5, 99, "6 weeks through 6 years"],
    ]
    assert p["schools"] == [["Test High", "9 School Ln", "Testville", -75.6, 39.5]]
    assert p["unplaced"] == {"food": 4, "childcare": 1, "schools": 1}
    assert list(p["senate"]) == [str(n) for n in range(1, 22)]
    assert list(p["house"]) == [str(n) for n in range(1, 42)]
    assert p["senate"]["2"] == ["Test Senate 2", "Republican"]
    assert {k: v["as_of"] for k, v in p["sources"].items()} == {
        "food": "2026-03-05", "childcare": "2026-12-30", "schools": "2024-2025"}
    assert all(set(v) == {"name", "url", "as_of"} for v in p["sources"].values())
    raw = site.target.read_text(encoding="utf-8")
    assert raw == json.dumps(p, ensure_ascii=False, separators=(",", ":")) + "\n"
    assert [f.name for f in site.out.iterdir()] == ["points.json"]


def test_mobile_unit_location_never_written(site, capsys):
    assert any("Hidden Home" in r["restaddress"] for r in site.feeds["food"])
    assert site.run() == 0
    raw = site.target.read_text(encoding="utf-8")
    for private in ("Mobile Test Truck", "Hidden Home", "75.61234", "39.61234"):
        assert private not in raw
    assert "mobile withheld=1" in capsys.readouterr().out


def test_mobile_unit_withheld_even_if_pages_carry_its_address(site):
    site.local["town"]["establishments"][2]["address"] = "77 Hidden Home Rd"
    assert site.run() == 0
    assert "Hidden Home" not in site.target.read_text(encoding="utf-8")


@pytest.mark.parametrize("flag", [None, "false", 0])
def test_unknown_mobile_flag_refuses(site, flag):
    site.local["town"]["establishments"][2]["mobile"] = flag
    assert site.run() == 1
    assert not site.target.exists()


def test_child_care_homes_rejected_when_server_filter_fails(site, capsys):
    assert site.run() == 0
    raw = site.target.read_text(encoding="utf-8")
    assert "Hidden" not in raw and "Test Person" not in raw
    captured = capsys.readouterr()
    assert "rejected=2" in captured.out
    assert "hidden" not in (captured.out + captured.err).lower()


@pytest.mark.parametrize("kind", ["licensed child care center", "Licensed Child Care Center ", None, ""])
def test_center_type_must_match_exactly(site, kind):
    site.feeds["childcare"][0]["resource_type"] = kind
    assert site.run() == 0
    assert len(site.payload()["childcare"]) == 1


def test_requests_are_minimal_and_generic(site):
    assert site.run() == 0
    assert len(site.calls) == 4
    for _, _, headers in site.calls:
        assert headers == {"User-Agent": "civic-data-etl/1.0"}
    params = {url: p for url, p, _ in site.calls}
    child = params[lp.CHILDCARE_URL]
    assert child["$where"] == "resource_type='Licensed Child Care Center'"
    assert "phone" not in child["$select"] and "reversed" not in child["$select"]


def test_point_in_box_but_outside_state():
    rings = tuple(lp.Ring(tuple(map(tuple, r)), (min(x for x, _ in r), min(y for _, y in r), max(x for x, _ in r), max(y for _, y in r)))
                  for c in fixture("lens_local.json")["base"]["co"] for r in c["r"])
    assert lp.in_bbox((-75.1, 39.5), lp.DE_BBOX)
    assert not lp.inside_delaware((-75.1, 39.5), rings)
    assert lp.inside_delaware((-75.1, 38.65), rings)  # second ring of one county
    assert not lp.inside_delaware((-80.0, 39.5), rings)
    assert not lp.inside_delaware((float("nan"), 39.5), rings)


@pytest.mark.parametrize("lon,lat", [(None, 1), ("x", "1"), ("nan", "1"), ("inf", "1"), (True, 1)])
def test_unusable_coordinates(lon, lat):
    assert lp.coordinate(lon, lat) is None


@pytest.mark.parametrize("raw,want", [
    ("CHILDREN'S", "Children's"), ("100 WEST 11TH STREET", "100 West 11th Street"),
    ("KINDERCARE (NAAMANS ROAD)", "Kindercare (Naamans Road)"), ("YMCA OF DELAWARE", "YMCA of Delaware"),
    ("THE HOUSE OF THE BEAR", "The House of the Bear"), ("PLAY/THE PLACE", "Play/The Place"),
    ("C.A.C.C. MONTESSORI", "C.A.C.C. Montessori"), ("SITE II, LLC", "Site II, LLC"),
    ("Already  Mixed CASE", "Already Mixed CASE"), ("", "")])
def test_readable_case(raw, want):
    assert lp.readable_case(raw) == want


@pytest.mark.parametrize("layer,minimum", [("food", 4), ("childcare", 3), ("schools", 2)])
def test_minimum_guard_keeps_old_file(site, capsys, layer, minimum):
    assert site.run() == 0
    before = site.target.read_bytes()
    assert site.run(**{f"min_{layer}": minimum}) == 1
    assert site.target.read_bytes() == before
    assert layer in capsys.readouterr().err


def test_default_minimums():
    assert (lp.MIN_FOOD, lp.MIN_CHILDCARE, lp.MIN_SCHOOLS) == (3000, 500, 200)


@pytest.mark.parametrize("layer", lp.LAYERS)
def test_twenty_percent_boundary(layer):
    old = {k: [0] * 1000 for k in lp.LAYERS}
    lp.check_counts({**old, layer: [0] * 800}, old, **SMALL)
    with pytest.raises(lp.LensError, match=layer):
        lp.check_counts({**old, layer: [0] * 799}, old, **SMALL)


def test_drop_through_main_leaves_file(site):
    assert site.run() == 0
    before = site.target.read_bytes()
    site.feeds["food"] = site.feeds["food"][:1]
    assert site.run() == 1
    assert site.target.read_bytes() == before


@pytest.mark.parametrize("content", ["{broken", "[]", '{"food":[]}'])
def test_unreadable_existing_file_is_not_overwritten(site, content):
    site.out.mkdir()
    site.target.write_text(content, encoding="utf-8")
    assert site.run() == 1
    assert site.target.read_text(encoding="utf-8") == content


@pytest.mark.parametrize("contact", ["test@example.org", "302-555-0142", "(302) 555-0142", "3025550142"])
def test_contact_gate(site, capsys, contact):
    site.feeds["schools"]["features"][0]["attributes"]["NAME"] = f"Test {contact}"
    assert site.run() == 1
    err = capsys.readouterr().err
    assert "schools=1" in err and contact not in err
    assert not site.target.exists()


def test_only_exact_page_links_skip_contact_gate():
    lp.check_privacy({"food": [["/inspections/testville/a-to-c/#e-3025550142"]]})
    for text in ("call /inspections/testville/#e-3025550142", "#e-3025550142"):
        with pytest.raises(lp.LensError, match="food=1"):
            lp.check_privacy({"food": [[text]]})


@pytest.mark.parametrize("feed,value", [
    ("food", {"error": True, "message": "bad query"}), ("childcare", {"error": True}),
    ("schools", {"error": {"code": 400}}), ("meta", {"id": "other", "rowsUpdatedAt": 1}), ("meta", {"id": "iuzd-3dbt"})])
def test_server_error_bodies_refuse(site, feed, value):
    assert site.run() == 0
    before = site.target.read_bytes()
    site.feeds[feed] = value
    assert site.run() == 1
    assert site.target.read_bytes() == before


def test_truncated_responses_refuse(site, monkeypatch):
    site.feeds["schools"]["exceededTransferLimit"] = True
    assert site.run() == 1
    del site.feeds["schools"]["exceededTransferLimit"]
    monkeypatch.setattr(lp, "LIMIT", len(site.feeds["food"]))
    assert site.run() == 1


@pytest.mark.parametrize("year", [None, "2023-2024"])
def test_missing_or_mixed_school_year_refuses(site, year):
    site.feeds["schools"]["features"][0]["attributes"]["SCHOOLYEAR"] = year
    assert site.run() == 1


def fake_get(monkeypatch, *steps) -> list:
    queue, seen = list(steps), []

    def get(url, **_):
        seen.append(url)
        step = queue.pop(0)
        if isinstance(step, Exception):
            raise step
        return step
    monkeypatch.setattr(lp.requests, "get", get)
    monkeypatch.setattr(lp.time, "sleep", lambda _: None)
    return seen


def test_retries_then_succeeds(monkeypatch):
    seen = fake_get(monkeypatch, Response(None, 503), Response(None, 429), requests.Timeout(), Response([1]))
    assert lp.get_json(lp.SCHOOLS_URL, {}) == [1]
    assert len(seen) == 4


@pytest.mark.parametrize("steps,tries", [
    ([Response(None, 404)], 1), ([Response(ValueError())], 1), ([requests.TooManyRedirects()], 1),
    ([Response(None, 500)] * 4, 4), ([requests.ConnectionError()] * 4, 4)])
def test_fetch_failures(monkeypatch, steps, tries):
    seen = fake_get(monkeypatch, *steps)
    with pytest.raises(lp.LensError):
        lp.get_json(lp.SCHOOLS_URL, {})
    assert len(seen) == tries


def test_state_portal_is_paced(monkeypatch):
    waits: list[float] = []
    fake_get(monkeypatch, Response([]), Response([]))
    monkeypatch.setattr(lp, "_last_state_call", None)
    monkeypatch.setattr(lp.time, "sleep", waits.append)
    monkeypatch.setattr(lp.time, "monotonic", lambda: 100.0)
    lp.get_json(lp.FOOD_URL, {})
    lp.get_json(lp.FOOD_URL, {})
    assert waits == [2.0]


def test_missing_senator_refuses(site):
    site.local["registry"]["offices"] = [o for o in site.local["registry"]["offices"] if o["id"] != "state-senate-7"]
    assert site.run() == 1


@pytest.mark.parametrize("holder", [None, {"name": "", "party": "Democratic"}, {"name": "Test"}])
def test_incomplete_holder_refuses(site, holder):
    site.local["registry"]["offices"][0]["holder"] = holder
    assert site.run() == 1


def test_repo_registry_has_every_seat():
    senate, house = lp.load_lawmakers(Path(__file__).resolve().parents[2] / "offices/data/registry.json")
    assert (len(senate), len(house)) == (21, 41)


def test_shuffled_input_is_no_change(site, capsys):
    assert site.run() == 0
    before = site.target.read_bytes()
    old = json.loads(before)
    old["generated_at"] = "2020-01-01T00:00:00Z"
    before = (json.dumps(old, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    site.target.write_bytes(before)
    rng = random.Random(4)
    for rows in (site.feeds["food"], site.feeds["childcare"], site.feeds["schools"]["features"],
                 site.local["town"]["establishments"], site.local["search"], site.local["registry"]["offices"]):
        rng.shuffle(rows)
    assert site.run() == 0
    assert site.target.read_bytes() == before
    assert "no change" in capsys.readouterr().out


def test_manifest_count_mismatch_refuses(site):
    site.local["manifest"]["row_counts"]["establishments"] = 8
    assert site.run() == 1


def test_unexpected_page_path_refuses(site):
    site.local["search"][0][3] = "https://example.org/#e-aaaaaaaaa1"
    assert site.run() == 1


def test_county_boundaries_required(site, capsys):
    counties = site.local["base"]["co"]
    site.local["base"] = {"co": counties[:2]}
    assert site.run() == 1
    site.local["base"] = None
    assert site.run() == 1
    assert "lens-base.json: missing" in capsys.readouterr().err


def test_write_failure_reports_and_keeps_old_file(site, monkeypatch):
    assert site.run() == 0
    before = site.target.read_bytes()
    site.feeds["schools"]["features"][0]["attributes"]["NAME"] = "Renamed Test High"

    def fail(*_):
        raise OSError("disk full")
    monkeypatch.setattr(lp, "atomic_write_text", fail)
    assert site.run() == 1
    assert site.target.read_bytes() == before
