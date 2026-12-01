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


def test_hpa_facts_never_reach_the_writer_model(losartan_fetcher):
    # The tissue section is written by code (bula.writing.tissue_text): no brief, no model call.
    drug = _losartan(losartan_fetcher)
    for spec in SECTIONS:
        brief = build_brief(drug, spec)
        assert not brief or not {"tissue_expression", "tissue_consensus"} & {f.kind for f in brief.facts}
    assert build_brief(drug, SECTION["onde_age"]) is None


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


# --- Writer (with a fake client: no network, no API key) -------------------------------------

from types import SimpleNamespace  # noqa: E402

from bula.writing.writer import WrittenSection, WrittenSentence, write_section  # noqa: E402


class FakeClient:
    """Stands in for anthropic.Anthropic: records the request and returns a canned answer.

    `parsed` is one answer for every call, or a dict {output_format class: answer}."""

    def __init__(self, parsed=None, stop_reason="end_turn"):
        self.requests = []
        outer = self

        class Messages:
            def parse(self, **kwargs):
                outer.requests.append(kwargs)
                answer = parsed.get(kwargs["output_format"]) if isinstance(parsed, dict) else parsed
                return SimpleNamespace(parsed_output=answer, stop_reason=stop_reason, model=kwargs["model"],
                                       usage={"input_tokens": 100, "output_tokens": 50})

        self.beta = SimpleNamespace(messages=Messages())


def _mechanism_brief(losartan_fetcher):
    return build_brief(_losartan(losartan_fetcher), SECTION["como_funciona"])


def test_writer_maps_aliases_to_fact_ids_and_flags_unknown_ones(losartan_fetcher):
    brief = _mechanism_brief(losartan_fetcher)
    parsed = WrittenSection(sentences=[
        WrittenSentence(text="Segundo o ChEMBL, a losartana bloqueia o receptor AT1.", cites=["F1", "F2"]),
        WrittenSentence(text="Frase com citação inventada.", cites=["F1", "F99"]),
    ])
    draft = write_section(FakeClient(parsed), brief, "losartana", model="test-model")

    assert draft.section == "como_funciona" and draft.model == "test-model"
    first, second = draft.sentences
    assert first.fact_ids == [brief.alias_to_id["F1"], brief.alias_to_id["F2"]]
    assert first.unknown_citations == []
    assert second.fact_ids == [brief.alias_to_id["F1"]]
    assert second.unknown_citations == ["F99"]  # left for the validation step to reject


def test_writer_request_carries_rules_facts_and_structured_output(losartan_fetcher, monkeypatch):
    monkeypatch.setenv("MODEL", "model-from-env")
    client = FakeClient(WrittenSection(sentences=[]))
    write_section(client, _mechanism_brief(losartan_fetcher), "losartana")
    request = client.requests[0]

    assert request["model"] == "model-from-env"  # CLAUDE.md: model from the MODEL env var
    assert request["output_format"] is WrittenSection
    assert request["fallbacks"] == "default"
    prompt = request["messages"][0]["content"]
    assert "Section: Como funciona" in prompt and "segundo o ChEMBL" in prompt
    assert '"alias": "F1"' in prompt and "chembl:mechanism" not in prompt
    system = request["system"][0]["text"]
    assert "Never state a dose" in system and "Brazilian Portuguese" in system
    assert "Apply these rules silently" in system and "Paraphrase faithfully" in system
    assert "generic advice" in system and "comparison a lay reader could misread" in system
    assert "a definition needs a source" in system


def test_writer_refusal_gives_an_empty_draft(losartan_fetcher):
    draft = write_section(FakeClient(None, stop_reason="refusal"), _mechanism_brief(losartan_fetcher), "losartana")
    assert draft.refused and draft.sentences == []


def test_pipeline_writes_and_validates_every_section_with_facts(losartan_fetcher):
    from bula.writing.judge import Judgement, SentenceVerdict
    from bula.writing.pipeline import write_drug

    drug = _losartan(losartan_fetcher)
    written = WrittenSection(sentences=[
        WrittenSentence(text="Frase com fonte.", cites=["F1"]),
        WrittenSentence(text="Tome 50 mg.", cites=["F1"]),
    ])
    # The dose sentence never reaches the judge; the judge sees one sentence and supports it.
    judged = Judgement(verdicts=[SentenceVerdict(index=1, verdict="supported", reason="stated")])
    result = write_drug(drug, FakeClient({WrittenSection: written, Judgement: judged}), model="m")

    keys = [s["key"] for s in result["sections"]]
    assert "como_funciona" in keys
    assert "farmacocinetica" not in keys  # the recorded label has no pharmacokinetics: section skipped
    written = [s for s in result["sections"] if s["key"] != "onde_age"]
    for section in written:
        assert [s["text"] for s in section["accepted"]] == ["Frase com fonte."]
        assert section["rejected"][0]["reasons"] == ["dose"]
    assert result["usage"]["input_tokens"] == 2 * 100 * len(written)  # writer + judge per model section
    # The tissue section comes from code, at no cost.
    tissue = next(s for s in result["sections"] if s["key"] == "onde_age")
    assert tissue["model"].startswith("code") and tissue["usage"] == {} and tissue["accepted"]


def test_client_uses_the_project_key_and_the_official_api_address(monkeypatch):
    import pytest

    from bula.writing import pipeline

    monkeypatch.delenv(pipeline.KEY_VARIABLE, raising=False)
    with pytest.raises(SystemExit):
        pipeline.make_client()
    monkeypatch.setenv(pipeline.KEY_VARIABLE, "test-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://session-endpoint.invalid")
    client = pipeline.make_client()
    assert str(client.base_url).rstrip("/") == "https://api.anthropic.com"
    assert client.api_key == "test-key"


def test_approved_uses_come_from_the_label_when_there_is_one(losartan_fetcher):
    # Author's decision: list what the label says; ChEMBL indications only when there is no label.
    drug = _losartan(losartan_fetcher)
    kinds = {f.kind for f in build_brief(drug, SECTION["para_que_serve"]).facts}
    assert "label_indications_and_usage" in kinds and "indication" not in kinds

    no_label = DrugFacts(query="dipirona", inn="metamizole",
                         facts=[f for f in drug.facts if not f.kind.startswith("label_")])
    kinds = {f.kind for f in build_brief(no_label, SECTION["para_que_serve"]).facts}
    assert "indication" in kinds


def test_rewriting_some_sections_keeps_the_others():
    from bula.writing.pipeline import merge

    old = {"drug": "x", "warnings": ["interacoes: old warning", "cuidados: kept"], "sections": [
        {"key": "como_funciona", "accepted": [1], "usage": {"input_tokens": 10, "output_tokens": 1}},
        {"key": "interacoes", "accepted": [2], "usage": {"input_tokens": 20, "output_tokens": 2}}]}
    new = {"drug": "x", "warnings": [], "sections": [
        {"key": "interacoes", "accepted": [3], "usage": {"input_tokens": 5, "output_tokens": 1},
         "judge_usage": {"input_tokens": 5, "output_tokens": 1}}]}
    merged = merge(old, new)
    assert [s["accepted"] for s in merged["sections"]] == [[1], [3]]
    assert merged["usage"] == {"input_tokens": 20, "output_tokens": 3}
    assert merged["warnings"] == ["cuidados: kept"] and merged["rewritten"] == ["interacoes"]
