"""Validation step, deterministic rules: which sentences reach the page."""

import pytest

from bula.models import DrugFacts, Fact
from bula.writing.briefs import build_brief
from bula.writing.sections import SECTIONS
from bula.writing.validate import mentions_dose, validate_draft
from bula.writing.writer import SectionDraft, Sentence

SECTION = {s.key: s for s in SECTIONS}


def _brief():
    facts = [Fact(id="chembl:mechanism:P:T:INHIBITOR", source="chembl", kind="mechanism", url="u",
                  data={"mechanism_of_action": "Cyclooxygenase inhibitor"}),
             Fact(id="chembl:target:T", source="chembl", kind="target", url="u", data={"name": "Cyclooxygenase"})]
    return build_brief(DrugFacts(query="x", inn="x", facts=facts), SECTION["como_funciona"])


def _draft(*sentences, stop_reason="end_turn"):
    return SectionDraft("como_funciona", "m", list(sentences), stop_reason)


def test_well_cited_sentence_is_accepted():
    brief = _brief()
    ok = Sentence("Segundo o ChEMBL, o ibuprofeno inibe a ciclo-oxigenase.", list(brief.alias_to_id.values()))
    report = validate_draft(_draft(ok), brief)
    assert report.accepted == [ok] and report.rejected == [] and report.warnings == []


def test_each_rule_rejects_its_sentence_and_keeps_the_others():
    brief = _brief()
    mech = brief.alias_to_id["F1"]
    good = Sentence("Ele inibe a COX.", [mech])
    uncited = Sentence("Ele é muito seguro.", [])
    invented = Sentence("Ele também age no TRPV1.", [mech], unknown_citations=["F99"])
    foreign = Sentence("Ele age no rim.", ["hpa:ENSG1:tissue_consensus"])
    dose = Sentence("A dose usual é de 400 mg.", [mech])

    report = validate_draft(_draft(good, uncited, invented, foreign, dose), brief)

    assert report.accepted == [good]  # one bad sentence does not take the section down
    assert {r.sentence.text: r.reasons for r in report.rejected} == {
        "Ele é muito seguro.": ["no_citation"],
        "Ele também age no TRPV1.": ["unknown_citation"],
        "Ele age no rim.": ["fact_not_in_section"],
        "A dose usual é de 400 mg.": ["dose"],
    }


def test_section_with_no_valid_sentence_is_left_out_with_a_warning():
    report = validate_draft(_draft(Sentence("Sem fonte.", [])), _brief())
    assert report.empty
    assert report.warnings == ["como_funciona: no sentence passed validation; section left out"]


def test_refused_section_is_reported():
    report = validate_draft(_draft(stop_reason="refusal"), _brief())
    assert report.empty and "declined" in report.warnings[0]


@pytest.mark.parametrize("text", [
    "Tome 400 mg.", "até 3,2 g por dia", "10 mg/kg", "0,5 mL", "5.000 UI", "duas vezes ao dia",
    "1 vez por dia", "a cada 8 horas", "de 12 em 12 horas", "4000 mg em 24 horas",
    "Tome 2 comprimidos por dia.", "Use 20 gotas a cada 8 h.", "uma cápsula ao deitar", "dois jatos",
    "meio comprimido", "1 sachê", "de 6 em 6 h",
])
def test_doses_and_schedules_are_caught(text):
    assert mentions_dose(text)


@pytest.mark.parametrize("text", [
    "Mais de 5% dos pacientes tiveram náusea.", "A COX-2 é detectada em 40 de 48 tecidos.",
    "O receptor AT1 fica nos vasos.", "Detectado com pelo menos 1 nTPM.", "Usado desde 1969.",
    "A meia-vida é de cerca de 2 horas.", "O pico ocorre em 1 a 2 horas.", "A COX-1 e a COX-2 são inibidas.",
    "Cerca de 2 em cada 100 pessoas relataram tontura.",
])
def test_non_dose_numbers_are_not_flagged(text):
    assert not mentions_dose(text)


def test_sentences_leaning_on_a_rejected_one_are_dropped_in_a_chain():
    from bula.writing.validate import Rejection, ValidationReport, drop_dependents

    intro = Sentence("O clopidogrel é ativado pela CYP2C19, uma enzima do fígado.", ["f"])
    dangling = Sentence("Medicamentos que aumentam a atividade dessa enzima elevam a forma ativa.", ["f"])
    chained = Sentence("Por isso, a bula orienta evitar esse uso.", ["f"])
    independent = Sentence("O omeprazol reduz a ação do clopidogrel.", ["f"])
    after_ok = Sentence("Esse efeito também ocorre com o esomeprazol.", ["f"])  # refers back to a kept sentence
    report = ValidationReport("interacoes", accepted=[dangling, chained, independent, after_ok],
                              rejected=[Rejection(intro, ["unsupported"])])

    report = drop_dependents(report, [intro, dangling, chained, independent, after_ok])
    assert report.accepted == [independent, after_ok]
    assert {r.sentence.text: r.reasons for r in report.rejected}[dangling.text] == ["depends_on_rejected"]
    assert {r.sentence.text: r.reasons for r in report.rejected}[chained.text] == ["depends_on_rejected"]
