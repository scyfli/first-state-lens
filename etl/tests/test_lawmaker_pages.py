"""Offline tests for the lawmaker pages. Every person here is made up."""

import copy
import json

import pytest

from etl.pages import lawmaker_pages as lp


def member(chamber, district, first, last, since, committees=()):
    return {"person_id": district + (100 if chamber == "House" else 0), "chamber": chamber, "district": district,
            "name": f"{first} {last}", "first_name": first, "last_name": last, "party": "Democratic", "phone": "302-555-0100",
            "email": f"{first}@delaware.gov", "service": [f"{chamber}, {since} - Present"], "committees": list(committees),
            "source": "https://legis.delaware.gov/LegislatorDetail?personId=1"}


MEMBERS = {"session": 154, "members": [
    member("Senate", 1, "Ann", "Reed", 2018, [{"id": 5, "name": "Education", "role": "Chair"}]),
    member("House", 1, "Kim", "Stone", 2020), member("House", 2, "Pat", "Stone", 2022), member("House", 3, "Lee", "Newman", 2026)]}
REGISTRY = {"offices": [{"id": f"state-{m['chamber'].lower()}-{m['district']}", "level": "general-assembly", "next_election": 2028,
                         "holder": {"name": m["name"]}} for m in MEMBERS["members"]]}


def roll(i, chamber, votes, no=0):
    return {"id": i, "chamber": chamber, "date": f"2025-03-{i:02d}", "bill": f"HB {i}", "legislation_id": i, "type": None, "required": "SM",
            "result": "Passed", "totals": {"yes": 2, "no": no, "absent": 0, "not_voting": 0, "conflict": 0}, "votes": votes}


ROLLS = {"session": 153, "unread": [], "rolls": [
    roll(1, "House", {"K. Stone": "Y", "P. Stone": "N", "Gone": "Y"}, 1), roll(2, "House", {"K. Stone": "A", "Gone": "Y"}),
    roll(3, "Senate", {"Reed": "Y"})]}
BILLS = {"bills": [{"legislation_id": 1, "number": "HB 1", "short_title": "Bread <b>", "title": "AN ACT", "status": "Signed", "introduced": "2025-01-02",
                    "order": 1, "chamber": "House", "sponsor_url": "https://legis.delaware.gov/LegislatorDetail?personId=101"}]}


@pytest.fixture
def site(tmp_path):
    for path, body in {"lawmakers/data/members.json": MEMBERS, "lawmakers/data/rolls-153.json": ROLLS,
                       "bill-tracker/data/bills-153.json": BILLS, "offices/data/registry.json": REGISTRY}.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(json.dumps(body))
    (tmp_path / "sitemap.xml").write_text("<urlset>\n</urlset>\n")
    return tmp_path


def page(site, slug):
    return (site / "lawmakers" / slug / "index.html").read_text()


def test_each_member_gets_their_own_votes_and_bills(site):
    assert lp.build(site, "2027-01-02")["pages"] == 5
    kim, pat = page(site, "kim-stone"), page(site, "pat-stone")
    assert "is on the sheet for 2 of them" in kim and "Bread &lt;b&gt;" in kim and "first sponsor listed on 1 bill" in kim
    assert "is on the sheet for 1 of them. Pat Stone is not on the sheet for the other 1." in pat and "no bill or resolution" in pat
    votes = json.loads((site / "lawmakers/data/house-153.json").read_text())["votes"]
    assert votes == {"kim-stone": ["A", "Y"], "pat-stone": ["", "N"]}


def test_a_session_without_a_bill_file_claims_nothing_about_bills(site):
    (site / "bill-tracker/data/bills-153.json").unlink()
    lp.build(site, "2027-01-02")
    assert "Bills sponsored" not in page(site, "kim-stone") and "Votes in the 153rd" in page(site, "kim-stone")


def test_a_new_member_is_said_to_have_no_record(site):
    lp.build(site, "2027-01-02")
    new = page(site, "lee-newman")
    assert "is not on any roll call sheet from the 153rd" in new and "lawmaker-votes.js" not in new and "no committees" in new


def test_the_date_moves_only_when_the_content_does(site):
    lp.build(site, "2027-01-02")
    assert lp.build(site, "2027-02-02")["changed"] == 0
    changed = copy.deepcopy(MEMBERS); changed["members"][0]["phone"] = "302-555-0111"
    (site / "lawmakers/data/members.json").write_text(json.dumps(changed))
    assert lp.build(site, "2027-02-02")["changed"] == 1
    assert "February 2, 2027" in page(site, "ann-reed") and "January 2, 2027" in page(site, "kim-stone")
    sitemap = (site / "sitemap.xml").read_text()
    assert sitemap.count("<loc>") == 5 and sitemap.count("2027-02-02") == 1


def test_missing_roll_calls_stop_the_run(site):
    (site / "lawmakers/data/rolls-153.json").unlink()
    with pytest.raises(RuntimeError, match="are missing"):
        lp.build(site, "2027-01-02")
    assert not (site / "lawmakers/index.html").exists()


def test_a_departed_member_loses_the_page(site):
    lp.build(site, "2027-01-02")
    fewer = {**MEMBERS, "members": MEMBERS["members"][:3]}
    (site / "lawmakers/data/members.json").write_text(json.dumps(fewer))
    assert lp.build(site, "2027-01-03")["removed"] == ["lee-newman"]
    assert (site / "lawmakers/data/members.json").exists()


def test_votes_are_never_guessed():
    m = MEMBERS["members"][1]
    assert lp.sheet_name(m, {"K. Stone", "P. Stone", "Rockstone"}) == "K. Stone"
    assert lp.sheet_name(m, {"Kim Stone"}) == "Kim Stone" and lp.sheet_name(m, {"P. Stone"}) is None
    with pytest.raises(RuntimeError, match="more than one"):
        lp.sheet_name(m, {"K. Stone", "Stone"})


def test_a_new_member_is_not_given_a_former_members_votes():
    rolls = copy.deepcopy(ROLLS); rolls["rolls"][0]["votes"]["Newman"] = "Y"
    with pytest.raises(RuntimeError, match="disagree"):
        lp.assemble(MEMBERS, REGISTRY, {153: rolls}, {153: BILLS})


def test_unknown_codes_and_a_stale_registry_stop_the_run():
    rolls = copy.deepcopy(ROLLS); rolls["rolls"][2]["votes"]["Reed"] = "Q"
    with pytest.raises(RuntimeError, match="unknown vote codes"):
        lp.assemble(MEMBERS, REGISTRY, {153: rolls}, {153: BILLS})
    registry = copy.deepcopy(REGISTRY); registry["offices"][0]["holder"]["name"] = "Someone Else"
    with pytest.raises(RuntimeError, match="office registry says"):
        lp.assemble(MEMBERS, registry, {153: ROLLS}, {153: BILLS})


@pytest.mark.parametrize("line, served", [
    ("State Senate, 2012 to present Majority Whip, 2016 to 2018", True), ("Senate, February 15, 2025 - Present", True),
    ("House of Representatives, 2012 to 2018", False), ("Senate, 2010 to 2022", False)])
def test_service_text_has_many_formats(line, served):
    m = {**MEMBERS["members"][0], "service": [line]}
    assert lp.served_in(m, 153, not served, "Senate") is served


def test_without_service_years_a_sponsored_bill_is_the_evidence():
    m = {**MEMBERS["members"][0], "service": ["Contact for more information"]}
    assert lp.served_in(m, 153, True, "Senate") and not lp.served_in(m, 153, False, "Senate") and lp.service_lines(m) == []


def test_unread_sheets_are_disclosed(site):
    rolls = {**ROLLS, "unread": [{"id": 9, "chamber": "House", "bill": "HB 9", "reason": "x"}]}
    (site / "lawmakers/data/rolls-153.json").write_text(json.dumps(rolls))
    lp.build(site, "2027-01-02")
    assert "1 more could not be read" in page(site, "kim-stone") and "could not be read" not in page(site, "ann-reed")


def test_amendments_carry_their_bills_title_and_nameless_rolls_are_disclosed(site):
    rolls = copy.deepcopy(ROLLS)
    rolls["rolls"][1].update(bill="HA 1 to HB 1 w/ SA 2", legislation_id=77)
    rolls["unnamed"] = [{"id": 8, "chamber": "House"}, {"id": 9, "chamber": "House"}]
    (site / "lawmakers/data/rolls-153.json").write_text(json.dumps(rolls))
    lp.build(site, "2027-01-02")
    kim = page(site, "kim-stone")
    assert kim.count("Bread &lt;b&gt;") == 3 and "lists 2 other House roll calls with no count and no names" in kim


def test_a_member_who_changed_chambers_keeps_the_old_record(site):
    members = copy.deepcopy(MEMBERS)
    kim = members["members"][1]
    kim.update(chamber="Senate", district=2, service=["Contact for more information"])
    registry = copy.deepcopy(REGISTRY); registry["offices"][1]["id"] = "state-senate-2"
    (site / "lawmakers/data/members.json").write_text(json.dumps(members))
    (site / "offices/data/registry.json").write_text(json.dumps(registry))
    bills = copy.deepcopy(BILLS); bills["bills"][0]["chamber"] = "House"
    (site / "bill-tracker/data/bills-153.json").write_text(json.dumps(bills))
    lp.build(site, "2027-01-02")
    text = page(site, "kim-stone")
    assert "General Assembly, as a State Representative" in text and "/lawmakers/data/house-153.json" in text
    assert "is on the sheet for 2 of them" in text


def test_a_member_who_joined_in_the_last_year_is_accepted_with_evidence():
    late = {**MEMBERS["members"][0], "service": ["Senate, February 15, 2026 - Present"]}
    assert lp.served_in(late, 153, True, "Senate") is None      # sponsored a bill: the sheet decides
    assert lp.served_in(late, 153, False, "Senate") is False    # no evidence: a name on a sheet stops the run
