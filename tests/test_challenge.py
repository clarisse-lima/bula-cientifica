"""Challenge set: broken sentences with a known answer, judged as in the pipeline. No model call here."""

import json
from pathlib import Path

import pytest

from bula.challenge import build_calls, run, sample_facts, score
from bula.writing.judge import Judgement, SentenceVerdict
from bula.writing.validate import mentions_dose

EVAL = Path(__file__).resolve().parents[1] / "eval"
CHALLENGE = json.loads((EVAL / "challenge" / "ibuprofeno-v1.json").read_text(encoding="utf-8"))
SAMPLE = json.loads((EVAL / "samples" / f"{CHALLENGE['sample']}.json").read_text(encoding="utf-8"))
LABELS = json.loads((EVAL / "gold" / f"{CHALLENGE['sample']}.labels.json").read_text(encoding="utf-8"))
CASES = {case["id"]: case for case in CHALLENGE["cases"]}


def _original(item_id):
    return CASES[item_id]["base"] if item_id in CASES else item_id


def test_every_case_is_judged_once_and_every_approved_sentence_at_least_once():
    seen = [item["id"] for _, items in build_calls(CHALLENGE, SAMPLE, LABELS) for item in items]
    assert sorted(i for i in seen if i in CASES) == sorted(CASES)
    assert {i for i in seen if i not in CASES} == {i for i, label in LABELS.items() if label["verdict"] == "supported"}


def test_a_call_never_holds_two_versions_of_the_same_sentence():
    for _, items in build_calls(CHALLENGE, SAMPLE, LABELS):
        originals = [_original(item["id"]) for item in items]
        assert len(originals) == len(set(originals))


def test_cases_differ_from_the_original_and_reach_the_judge():
    texts = {item["id"]: item["text"] for item in SAMPLE["items"]}
    for case in CASES.values():
        assert case["text"] != texts[case["base"]] and case["why"]
        assert not mentions_dose(case["text"])  # the dose rule would reject it before the judge


def test_a_case_built_on_an_unsupported_sentence_is_refused():
    bad = {"cases": [{"id": "x", "type": "number", "text": "t", "base": "ibuprofeno:interacoes:a12"}]}
    with pytest.raises(ValueError, match="a12"):
        build_calls(bad, SAMPLE, LABELS)


class ScriptedJudge:
    """Approves everything except sentences containing a marker; gives no verdict on `silent` ones."""

    def __init__(self, reject, silent="\0"):
        self.beta = self.messages = self
        self.reject, self.silent = reject, silent

    def parse(self, **request):
        lines = request["messages"][0]["content"].split("\n\nSentences:\n")[1].split("\n\n")
        verdicts = [SentenceVerdict(index=n, verdict="unsupported" if self.reject in line else "supported", reason="r")
                    for n, line in enumerate(lines, start=1) if self.silent not in line]
        return type("Response", (), {"parsed_output": Judgement(verdicts=verdicts), "stop_reason": "end_turn",
                                     "usage": {"input_tokens": 10, "output_tokens": 1}})


def test_run_ties_each_verdict_to_its_sentence():
    calls = build_calls(CHALLENGE, SAMPLE, LABELS)
    outcome = run(ScriptedJudge(reject="ativador", silent="CYP2C9"), calls, sample_facts(SAMPLE), model="m")
    by_id = {r["id"]: r["removed"] for r in outcome["results"] if r["id"] in CASES}
    assert [i for i, removed in by_id.items() if removed] == ["inverted-1"]
    assert by_id["invented-2"] is None  # no verdict is not a catch
    assert outcome["usage"]["input_tokens"] == 10 * len(calls)


def test_score_keeps_omissions_apart_and_counts_an_approved_sentence_once():
    rows = [("n1", "number", True), ("n2", "number", False), ("i1", "inverted", True), ("o1", "omission", False),
            ("a", "approved", False), ("a", "approved", True), ("b", "approved", False), ("n3", "number", None)]
    result = score([{"id": i, "type": t, "removed": r, "note": None} for i, t, r in rows])
    assert (result["catch"]["caught"], result["catch"]["total"], result["catch"]["missed"]) == (2, 3, ["n2"])
    assert result["by_type"]["number"]["rate"] == 0.5
    assert result["omission"]["missed"] == ["o1"]
    assert result["approved_removed"] == {"removed": 1, "total": 2, "ids": ["a"]}
    assert result["no_verdict"] == 1
