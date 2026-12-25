"""The batch keeps what was paid for, stops at the limit and survives one bad drug."""

import json

import pytest

from bula import batch
from bula.models import DrugFacts


@pytest.fixture
def written(monkeypatch):
    calls = []

    def fake_write(facts, client):
        calls.append(facts.query)
        if facts.query == "varfarina":
            raise RuntimeError("API down")
        return {"drug": facts.query, "warnings": [], "usage": {"input_tokens": 100_000, "output_tokens": 30_000},
                "sections": [{"model": "claude-opus-5-5", "accepted": [{}], "rejected": []}]}

    monkeypatch.setattr(batch, "collect", lambda drug, fetcher: DrugFacts(query=drug["pt"], inn="x"))
    monkeypatch.setattr(batch, "write_drug", fake_write)
    return calls


def test_one_failure_does_not_stop_the_others(written, tmp_path):
    summary = batch.run(["enalapril", "varfarina", "metformina"], None, None, tmp_path, max_usd=10)
    assert summary["done"] == ["enalapril", "metformina"] and summary["failed"] == ["varfarina"]
    assert summary["usd"] == pytest.approx(2.0)
    assert json.loads((tmp_path / "enalapril.sections.json").read_text())["drug"] == "enalapril"
    assert not (tmp_path / "varfarina.sections.json").exists()


def test_stops_before_the_next_drug_at_the_limit(written, tmp_path):
    summary = batch.run(["enalapril", "metformina"], None, None, tmp_path, max_usd=1)
    assert written == ["enalapril"] and summary["left"] == ["metformina"]


def test_default_drugs_are_the_ones_without_a_page(tmp_path):
    (tmp_path / "losartana").mkdir()
    (tmp_path / "losartana" / "index.html").write_text("")
    names = batch.missing_drugs(tmp_path)
    assert "losartana" not in names and len(names) == 19
