"""Home child care providers are counted, never listed."""

import json

import pytest

from etl.sources import firstmap_childcare as fc


def row(rid, name, kind, lon=-75.5):
    return {"properties": {"RSR_RSRC_I": rid, "RSR_RESO_1": name, "RSR_TYPE_T": kind, "RSR_CPCT_N": 10,
                           "ADR_CITYNA": "DOVER", "ADR_COUNTY": "Kent"},
            "geometry": {"type": "Point", "coordinates": [lon, 39.1]}}


def run(monkeypatch, tmp_path, rows, minimum=1):
    body = json.dumps({"features": rows})
    monkeypatch.setattr(fc, "fetch", lambda url: type("R", (), {"body": body})())
    monkeypatch.setattr(fc, "_pull_child_pop", lambda: {"New Castle": 1, "Kent": 40, "Sussex": 1})
    monkeypatch.setattr(fc, "MIN_CENTERS", minimum)
    summary = fc.pull(tmp_path)
    return summary, "".join(f.read_text() for f in tmp_path.iterdir())


def test_homes_count_in_totals_but_are_never_written_out(monkeypatch, tmp_path):
    summary, written = run(monkeypatch, tmp_path, [
        row(1, "Test Center", "Licensed Child Care Center"),
        row(2, "Test Family Home", "Licensed Family Child Care"),
        row(3, "Test Large Home", "Licensed Large Family Child Care"),
        row(4, "Test New Type", "Something Else"),
        row(5, "Test No Type", None)])
    assert summary["total_providers"] == 5 and summary["total_centers"] == 1 and summary["total_capacity"] == 50
    assert "Test Center" in written
    for name in ("Test Family Home", "Test Large Home", "Test New Type", "Test No Type"):
        assert name not in written


def test_an_id_with_mixed_types_is_withheld(monkeypatch, tmp_path):
    _, written = run(monkeypatch, tmp_path, [
        row(1, "Test Center", "Licensed Child Care Center"),
        row(2, "Test Mixed", "Licensed Child Care Center"), row(2, "Test Mixed", "Licensed Family Child Care")])
    assert "Test Mixed" not in written


def test_a_changed_type_field_stops_the_run(monkeypatch, tmp_path):
    with pytest.raises(RuntimeError, match="centers"):
        run(monkeypatch, tmp_path, [row(1, "Test Center", "Center")])
    assert not list(tmp_path.iterdir())
