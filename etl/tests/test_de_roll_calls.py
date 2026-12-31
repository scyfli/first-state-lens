"""Offline tests for the official roll call puller (made-up members)."""

import json

import pytest

from etl.sources import de_roll_calls as rc


def row(i, chamber=2, yes=1, no=1, session=153):
    return {"RollCallId": i, "ChamberId": chamber, "AssemblyId": session, "TakenAtDateTime": "/Date(1750885539417)/",
            "LegislationDisplayCode": f"HB {i}", "LegislationId": i, "RollCallType": "Passage", "VoteRequirementCode": "SM",
            "RollCallResultTypeName": "Passed", "YesTotal": yes, "NoTotal": no}


def sheet(i, votes):
    return {"Success": True, "Model": {"RollCallId": i, "AssemblyMemberVotes": [
        {"ShortName": n, "SelectVoteTypeCode": v, "AssemblyMemberId": 153} for n, v in votes]}}


@pytest.fixture(autouse=True)
def small_pages(monkeypatch):
    monkeypatch.setattr(rc, "PAGE_SIZE", 20)


class Fake:
    def __init__(self, house, sheets):
        self.house, self.sheets, self.asked = house, sheets, []

    def post(self, url, data):
        if url == rc.LIST_URL:
            rows = self.house if data["chamberId"] == 2 else []
            start = (data["page"] - 1) * rc.PAGE_SIZE
            return {"Data": rows[start:start + rc.PAGE_SIZE], "Total": len(rows)}
        self.asked.append(data["rollCallId"])
        return self.sheets[data["rollCallId"]]


GOOD = [("Alpha", "Y"), ("Beta", "N"), ("Gamma", "A")]


def test_pull_writes_votes_and_only_fetches_new_rolls(tmp_path):
    client = Fake([row(i) for i in range(1, 26)], {i: sheet(i, GOOD) for i in range(1, 27)})
    assert rc.pull(153, tmp_path, client)["rolls"] == 25
    data = json.loads((tmp_path / "rolls-153.json").read_text())
    assert data["rolls"][0]["votes"] == {"Alpha": "Y", "Beta": "N", "Gamma": "A"} and data["rolls"][0]["date"] == "2025-06-25"
    client.house.append(row(26)); client.asked.clear()
    assert rc.pull(153, tmp_path, client)["fetched"] == 1 and client.asked == [26]


def test_a_changed_total_is_fetched_again(tmp_path):
    client = Fake([row(1)], {1: sheet(1, GOOD)})
    rc.pull(153, tmp_path, client)
    client.house, client.sheets = [row(1, yes=2)], {1: sheet(1, GOOD + [("Delta", "Y")])}
    rc.pull(153, tmp_path, client)
    assert "Delta" in json.loads((tmp_path / "rolls-153.json").read_text())["rolls"][0]["votes"]


@pytest.mark.parametrize("votes, why", [
    ([("Alpha", "Y")], "does not match"), (GOOD + [("Alpha", "Y")], "twice")])
def test_a_sheet_that_disagrees_with_the_totals_is_refused(votes, why):
    with pytest.raises(RuntimeError, match=why):
        rc.parse_votes(rc.parse_roll(row(1)), sheet(1, votes))


def test_the_wrong_sheet_is_refused():
    with pytest.raises(RuntimeError, match="no vote sheet"):
        rc.parse_votes(rc.parse_roll(row(1)), sheet(2, GOOD))


def test_a_short_list_leaves_the_record_alone(tmp_path):
    client = Fake([row(i) for i in range(1, 26)], {i: sheet(i, GOOD) for i in range(1, 26)})
    rc.pull(153, tmp_path, client)
    before = (tmp_path / "rolls-153.json").read_bytes()
    client.house = client.house[:5]
    with pytest.raises(RuntimeError, match="shrink"):
        rc.pull(153, tmp_path, client)
    assert (tmp_path / "rolls-153.json").read_bytes() == before


def test_an_empty_page_before_the_end_stops_the_run():
    class Short(Fake):
        def post(self, url, data):
            return {"Data": [], "Total": 3}
    with pytest.raises(RuntimeError, match="remain"):
        rc.list_rolls(Short([], {}), 153)
