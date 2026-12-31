"""Offline tests for the member puller. The person, numbers and addresses are made up."""

import json

import pytest

from etl.sources import de_members as dm

PAGE = """<h2>Representative Alex Sample</h2><div class="assembly-member__contact">
<div class="info-value">12 Private Home Road</div>
<div class="info-phone"><div><span>Home Phone:</span> <span>302-555-0199</span></div>
<div><span>Leghall Phone:</span>
<span>302-555-0100</span></div></div>
<a href="mailto:alex.private@example.com">x</a><a href="mailto:Alex.Sample@delaware.gov">x</a>
<h3 class="section-head">Legislative Service</h3> <p>House,&nbsp;2018 - Present</p></section>
<h3 class="section-head">Committees</h3> <ul class="content-list">
<li><a href="/CommitteeDetail/7">Health &amp; Human Development</a>, Chair</li>
<li><a href="/CommitteeDetail/8">Education</a>, Member</li></ul></section><footer><a href="mailto:front.desk@delaware.gov">x</a></footer>"""


def row(n):
    return {"PersonId": n, "DistrictNumber": n, "PersonFullName": f"Alex  Sample {n}", "PersonLastName": "Sample",
            "PersonFirstName": "Alex", "PartyCode": "D"}


class Fake:
    page_text = PAGE

    def roster(self, chamber):
        return [row(n) for n in range(1, dm.SEATS[chamber] + 1)]

    def page(self, person_id):
        return f"https://legis.delaware.gov/AssemblyMember/154/Sample{person_id}", self.page_text


def test_only_the_public_office_contact_is_written(tmp_path):
    assert dm.pull(tmp_path, Fake()) == {"session": 154, "members": 62, "with_committees": 62}
    written = "".join(p.read_text() for p in tmp_path.iterdir())
    for private in ("Private Home", "555-0199", "alex.private"):
        assert private not in written
    m = json.loads((tmp_path / "members.json").read_text())["members"][0]
    assert (m["phone"], m["email"], m["service"]) == ("302-555-0100", "Alex.Sample@delaware.gov", ["House, 2018 - Present"])
    assert m["committees"][0] == {"id": 7, "name": "Health & Human Development", "role": "Chair"}
    assert m["name"] == "Alex Sample 1"


def test_the_site_footer_is_not_the_members_contact():
    page = PAGE.replace("Alex.Sample@delaware.gov", "").replace("Leghall Phone", "Alt. Phone")
    got = dm.parse_page(page)
    assert got["email"] is None and got["phone"] is None


def test_missing_values_are_null_not_guessed():
    assert dm.parse_page("<p>nothing here</p>") == {"phone": None, "email": None, "service": [], "committees": []}


def test_a_short_roster_or_changed_page_writes_nothing(tmp_path):
    short = Fake(); short.roster = lambda c: [row(1)]
    with pytest.raises(RuntimeError, match="seats"):
        dm.pull(tmp_path, short)
    changed = Fake(); changed.page_text = "Sample"
    with pytest.raises(RuntimeError, match="layout"):
        dm.pull(tmp_path, changed)
    assert not list(tmp_path.iterdir())
