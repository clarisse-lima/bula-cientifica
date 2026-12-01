"""Judge: does each cited fact support its sentence? Tested with a fake client."""

from test_writing import FakeClient

from bula.models import Fact
from bula.writing.judge import Judgement, SentenceVerdict, apply_judgement, judge_message, judge_section
from bula.writing.validate import ValidationReport
from bula.writing.writer import Sentence

DIURETICS = Fact(id="openfda:label:X:drug_interactions", source="openfda", kind="label_drug_interactions", url="u",
                 data={"section": "drug_interactions",
                       "text": "Ibuprofen can reduce the natriuretic effect of furosemide and thiazides."})
LITHIUM = Fact(id="openfda:label:X:lithium", source="openfda", kind="label_drug_interactions", url="u",
               data={"section": "drug_interactions", "text": "Ibuprofen raised plasma lithium levels."})
FACTS = {f.id: f for f in (DIURETICS, LITHIUM)}


def _report(*sentences):
    return ValidationReport("interacoes", accepted=list(sentences))


def test_judge_sees_each_cited_fact_once_and_which_sentence_cites_what():
    report = _report(Sentence("O ibuprofeno reduz o efeito dos diuréticos.", [DIURETICS.id]),
                     Sentence("Os diuréticos perdem efeito.", [DIURETICS.id]),
                     Sentence("O ibuprofeno eleva o lítio no sangue.", [LITHIUM.id]))
    message = judge_message(report, FACTS)
    assert message.count("furosemide") == 1  # cited twice, shown once
    assert "Sentence 1: O ibuprofeno reduz o efeito dos diuréticos.\nCites: S1" in message
    assert "Sentence 2: Os diuréticos perdem efeito.\nCites: S1" in message
    assert "Sentence 3: O ibuprofeno eleva o lítio no sangue.\nCites: S2" in message
    assert "openfda:label" not in message  # facts are shown by content, not by ID


def test_judge_never_sees_facts_no_sentence_cites():
    message = judge_message(_report(Sentence("A.", [DIURETICS.id])), FACTS)
    assert "lithium" not in message


def test_only_supported_sentences_stay():
    ok = Sentence("O ibuprofeno reduz o efeito dos diuréticos.", [DIURETICS.id])
    wrong_source = Sentence("O ibuprofeno eleva o lítio em 15%.", [DIURETICS.id])  # cites the diuretic fact
    half = Sentence("Reduz o efeito dos diuréticos e causa sono.", [DIURETICS.id])
    judgement = Judgement(verdicts=[
        SentenceVerdict(index=1, verdict="supported", reason="stated"),
        SentenceVerdict(index=2, verdict="unsupported", reason="the cited fact is about diuretics, not lithium"),
        SentenceVerdict(index=3, verdict="partial", reason="drowsiness is not in the fact"),
    ])
    report = apply_judgement(_report(ok, wrong_source, half), judgement)

    assert report.accepted == [ok]
    rejected = {r.sentence.text: (r.reasons, r.note) for r in report.rejected}
    assert rejected["O ibuprofeno eleva o lítio em 15%."] == (
        ["unsupported"], "unsupported: the cited fact is about diuretics, not lithium")
    assert rejected["Reduz o efeito dos diuréticos e causa sono."][1].startswith("partial:")


def test_missing_verdict_or_refusal_fails_closed():
    a, b = Sentence("A.", [DIURETICS.id]), Sentence("B.", [LITHIUM.id])
    report = apply_judgement(_report(a, b), Judgement(verdicts=[SentenceVerdict(index=1, verdict="supported",
                                                                                reason="ok")]))
    assert report.accepted == [a] and report.rejected[0].note == "no verdict from the judge"

    report = apply_judgement(_report(Sentence("C.", [DIURETICS.id])), None)
    assert report.empty and "declined" in report.warnings[0]


def test_judge_call_uses_structured_output_and_skips_empty_reports():
    client = FakeClient(Judgement(verdicts=[SentenceVerdict(index=1, verdict="supported", reason="ok")]))
    report, usage = judge_section(client, _report(Sentence("A.", [DIURETICS.id])), FACTS, model="m")
    assert client.requests[0]["output_format"] is Judgement and usage["input_tokens"] == 100

    client = FakeClient(None)
    judge_section(client, _report(), FACTS, model="m")
    assert client.requests == []  # nothing to judge, no call
