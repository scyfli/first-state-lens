"""Offline tests for the official roll call puller (made-up members)."""

import datetime
import json

import pytest

from etl.sources import de_roll_calls as rc


def row(i, chamber=2, yes=1, no=1, session=153):
    return {"RollCallId": i, "ChamberId": chamber, "AssemblyId": session, "TakenAtDateTime": "/Date(1750885539417)/",
            "LegislationDisplayCode": f"HB {i}", "LegislationId": i, "RollCallType": "Passage", "VoteRequirementCode": "SM",
            "RollCallResultTypeName": "Passed", "YesTotal": yes, "NoTotal": no, "AbsentTotal": 1, "NotVotingTotal": 0, "ConflictTotal": 0}


def sheet(i, votes):
    return {"Success": True, "Model": {"RollCallId": i, "AssemblyMemberVotes": [
        {"ShortName": n, "SelectVoteTypeCode": v, "AssemblyMemberId": 153} for n, v in votes]}}


@pytest.fixture(autouse=True)
def small_pages(monkeypatch):
    monkeypatch.setattr(rc, "PAGE_SIZES", (20, 13, 11))


class Fake:
    def __init__(self, house, sheets):
        self.house, self.sheets, self.asked = house, sheets, []

    def post(self, url, data):
        if url == rc.LIST_URL:
            rows = self.house if data["chamberId"] == 2 else []
            start = (data["page"] - 1) * data["pageSize"]
            return {"Data": rows[start:start + data["pageSize"]], "Total": len(rows)}
        self.asked.append(data["rollCallId"])
        return self.sheets[data["rollCallId"]]


LATER = datetime.date(2026, 6, 1)  # ISO week 23: rolls with id % 12 == 11 are due again
GOOD = [("Alpha", "Y"), ("Beta", "N"), ("Gamma", "A")]


def test_pull_writes_votes_and_only_fetches_new_rolls(tmp_path):
    client = Fake([row(i) for i in range(1, 26)], {i: sheet(i, GOOD) for i in range(1, 27)})
    assert rc.pull(153, tmp_path, client)["rolls"] == 25
    data = json.loads((tmp_path / "rolls-153.json").read_text())
    assert data["rolls"][0]["votes"] == {"Alpha": "Y", "Beta": "N", "Gamma": "A"} and data["rolls"][0]["date"] == "2025-06-25"
    client.house.append(row(26)); client.asked.clear()
    assert rc.pull(153, tmp_path, client, today=LATER)["fetched"] == 3 and client.asked == [11, 23, 26]


def test_a_changed_total_is_fetched_again(tmp_path):
    client = Fake([row(1)], {1: sheet(1, GOOD)})
    rc.pull(153, tmp_path, client)
    client.house, client.sheets = [row(1, yes=2)], {1: sheet(1, GOOD + [("Delta", "Y")])}
    rc.pull(153, tmp_path, client)
    assert "Delta" in json.loads((tmp_path / "rolls-153.json").read_text())["rolls"][0]["votes"]


@pytest.mark.parametrize("votes, why", [
    ([("Alpha", "Y")], "does not match"), (GOOD[:2], "does not match"), (GOOD[:2] + [("Gamma", "")], "unreadable"),
    (GOOD[:2] + [("", "A")], "unreadable"), (GOOD[:2] + [("Gamma", "Z")], "unreadable"), (GOOD + [("Alpha", "Y")], "twice")])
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
    client.house = client.house[:24]
    with pytest.raises(RuntimeError, match="shrink"):
        rc.pull(153, tmp_path, client)
    assert (tmp_path / "rolls-153.json").read_bytes() == before


def test_an_empty_page_before_the_end_stops_the_run():
    class Short(Fake):
        def post(self, url, data):
            return {"Data": [], "Total": 3}
    with pytest.raises(RuntimeError, match="remain"):
        rc.list_rolls(Short([], {}), 153)


def test_a_changed_roll_that_cannot_be_read_leaves_the_record_alone(tmp_path):
    client = Fake([row(1), row(2)], {i: sheet(i, GOOD) for i in (1, 2)})
    rc.pull(153, tmp_path, client)
    before = (tmp_path / "rolls-153.json").read_bytes()
    client.house = [row(1, yes=2), row(2)]
    with pytest.raises(RuntimeError, match="could not be read again"):
        rc.pull(153, tmp_path, client)
    assert (tmp_path / "rolls-153.json").read_bytes() == before


class Shifting(Fake):
    """Row 20 swaps with row 21 on the first page only, as the state's list does with equal times."""
    swap_always = False

    def post(self, url, data):
        body = super().post(url, data)
        if url == rc.LIST_URL and data["chamberId"] == 2 and data["page"] == 1 and (data["pageSize"] == 20 or self.swap_always):
            body["Data"] = body["Data"][:-1] + [self.house[data["pageSize"]]]
        return body


def test_a_roll_hidden_by_a_page_break_is_found_on_another_pass():
    client = Shifting([row(i) for i in range(1, 41)], {})
    assert len(rc.list_rolls(client, 153)) == 40


def test_rows_the_state_repeats_are_one_roll_call():
    client = Fake([row(1), row(2), row(2), row(2), row(3)], {})
    assert [r["id"] for r in rc.list_rolls(client, 153)] == [1, 2, 3]


def test_a_list_that_never_settles_stops_the_run(tmp_path):
    class Restless(Fake):
        reads = 0

        def post(self, url, data):
            if url == rc.LIST_URL and data["chamberId"] == 2 and data["page"] == 1:
                self.reads += 1
                self.house = self.house + [row(100 + self.reads)]
            return super().post(url, data)
    with pytest.raises(RuntimeError, match="agreed"):
        rc.pull(153, tmp_path, Restless([row(1)], {}))
    assert not list(tmp_path.iterdir())


def test_a_corrected_vote_with_the_same_totals_is_picked_up(tmp_path):
    client = Fake([row(1)], {1: sheet(1, GOOD)})
    rc.pull(153, tmp_path, client)
    client.sheets = {1: sheet(1, [("Alpha", "N"), ("Beta", "Y"), ("Gamma", "A")])}
    rc.pull(153, tmp_path, client, today=datetime.date(2025, 7, 1))
    assert json.loads((tmp_path / "rolls-153.json").read_text())["rolls"][0]["votes"]["Alpha"] == "N"


def test_every_sheet_comes_due_within_twelve_weeks():
    weeks = [LATER + datetime.timedelta(weeks=w) for w in range(12)]
    assert all(any(rc.due_again({"id": i, "date": "2025-01-01"}, w) for w in weeks) for i in range(12))


def test_an_empty_sheet_or_missing_totals_is_unread_not_zero(tmp_path):
    blank = {k: v for k, v in row(2).items() if not k.endswith("Total")}
    client = Fake([row(1), blank, row(3)], {1: sheet(1, GOOD), 2: sheet(2, []), 3: sheet(3, [])})
    got = rc.pull(153, tmp_path, client)
    assert (got["rolls"], got["unnamed"]) == (1, 1) and [(u["id"], u["chamber"]) for u in got["unread"]] == [(3, "House")]
    assert client.asked == [1, 2, 3]
    client.asked.clear()
    rc.pull(153, tmp_path, client, today=LATER)
    assert client.asked == [3]  # roll 2 was opened and is empty; it waits for its turn


def test_not_voting_is_counted_and_the_full_bill_name_is_kept():
    roll = rc.parse_roll({**row(1), "NotVotingTotal": 1, "LegislationDisplayText": "HA 1 to HB 431"})
    assert roll["bill"] == "HA 1 to HB 431"
    assert rc.parse_votes(roll, sheet(1, GOOD + [("Delta", "X")]))["Delta"] == "X"


def test_a_conflict_the_state_counts_twice_is_accepted():
    roll = rc.parse_roll({**row(1), "NotVotingTotal": 1, "ConflictTotal": 1})
    assert rc.parse_votes(roll, sheet(1, GOOD + [("Delta", "C")]))["Delta"] == "C"
    with pytest.raises(RuntimeError, match="does not match"):
        rc.parse_votes(rc.parse_roll({**row(1), "NotVotingTotal": 2, "ConflictTotal": 1}), sheet(1, GOOD + [("Delta", "C")]))


def test_names_on_a_sheet_the_list_gives_no_count_for_are_kept(tmp_path):
    blank = {k: v for k, v in row(2).items() if not k.endswith("Total")}
    body = sheet(2, GOOD)
    body["Model"].update(YesVoteCount=1, NoVoteCount=1, AbsentVoteCount=1)
    got = rc.pull(153, tmp_path, Fake([blank], {2: body}))
    assert (got["rolls"], got["unnamed"], got["unread"]) == (1, 0, [])


def test_an_ended_session_still_picks_up_corrections(tmp_path):
    client = Fake([row(11), row(12)], {i: sheet(i, GOOD) for i in (11, 12)})
    rc.pull(153, tmp_path, client)
    body = sheet(11, [("Alpha", "Y"), ("Beta", "Y"), ("Gamma", "A")])
    body["Model"].update(YesVoteCount=2, NoVoteCount=0, AbsentVoteCount=1)
    client.sheets[11] = body; client.asked.clear()
    assert rc.reread(153, tmp_path, client, today=LATER) == {"reread": 1, "changed": 1} and client.asked == [11]
    rolls = json.loads((tmp_path / "rolls-153.json").read_text())["rolls"]
    assert rolls[0]["votes"]["Beta"] == "Y" and rolls[0]["totals"]["yes"] == 2 and rolls[1]["votes"]["Beta"] == "N"
