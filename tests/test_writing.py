"""Writing step, offline parts: which facts each section gets, and the aliases the model cites."""

import json

from bula.collect import collect, load_drug
from bula.models import DrugFacts, Fact
from bula.writing.briefs import build_brief
from bula.writing.sections import SECTIONS

SECTION = {s.key: s for s in SECTIONS}


def _losartan(losartan_fetcher) -> DrugFacts:
    return collect(load_drug("losartana"), losartan_fetcher)


def test_each_section_gets_only_its_fact_kinds(losartan_fetcher):
    drug = _losartan(losartan_fetcher)
    for spec in SECTIONS:
        brief = build_brief(drug, spec)
        if brief:
            assert {f.kind for f in brief.facts} <= set(spec.kinds), spec.key


def test_aliases_are_short_sequential_and_map_back_to_real_ids(losartan_fetcher):
    drug = _losartan(losartan_fetcher)
    brief = build_brief(drug, SECTION["como_funciona"])
    assert list(brief.alias_to_id) == [f"F{n}" for n in range(1, len(brief.facts) + 1)]
    assert brief.alias_to_id["F1"] == "chembl:mechanism:CHEMBL191:CHEMBL227:ANTAGONIST"
    lines = [json.loads(line) for line in brief.prompt_facts().splitlines()]
    assert [line["alias"] for line in lines] == list(brief.alias_to_id)
    # The model sees aliases, never the long fact IDs.
    assert "chembl:mechanism" not in brief.prompt_facts()


def test_hpa_enhanced_classification_never_reaches_the_writer(losartan_fetcher):
    # "Tissue enhanced" is not "where the drug acts": only the measured profile is writable.
    drug = _losartan(losartan_fetcher)
    for spec in SECTIONS:
        brief = build_brief(drug, spec)
        assert not brief or "tissue_expression" not in {f.kind for f in brief.facts}
    assert {f.kind for f in build_brief(drug, SECTION["onde_age"]).facts} == {"tissue_consensus"}


def test_evidence_links_reach_the_writer_without_scores(losartan_fetcher):
    drug = _losartan(losartan_fetcher)
    brief = build_brief(drug, SECTION["para_que_serve"])
    links = [json.loads(line) for line in brief.prompt_facts().splitlines()
             if json.loads(line)["kind"] == "target_disease_evidence"]
    assert links and all("evidence_level" in link for link in links)
    assert not any("overall_score" in link or "independent_evidence" in link for link in links)


def test_links_without_level_or_clinical_only_are_left_out():
    def link(n, level):
        return Fact(id=f"opentargets:G:D{n}:E{n}", source="opentargets", kind="target_disease_evidence", url="u",
                    data={"gene": "G", "disease": f"d{n}", "evidence_level": level})

    drug = DrugFacts(query="x", inn="x", facts=[link(1, "literature_only"), link(2, None),
                                                link(3, "clinical_only"), link(4, "genetic_experimental")])
    brief = build_brief(drug, SECTION["para_que_serve"])
    # No level and clinical only (circular evidence) never reach the writer.
    assert [f.id for f in brief.facts] == ["opentargets:G:D1:E1", "opentargets:G:D4:E4"]


def test_section_without_facts_has_no_brief():
    assert build_brief(DrugFacts(query="x", inn="x"), SECTION["interacoes"]) is None
