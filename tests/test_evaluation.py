"""Automatic evaluation over saved outputs (no model call)."""

from bula.evaluation import evaluate_drug, markdown, tissues_mentioned

FACTS = {"facts": [
    {"id": "chembl:mechanism:P:T1:INHIBITOR", "kind": "mechanism", "data": {}},
    {"id": "chembl:mechanism:P:T2:OPENER", "kind": "mechanism", "data": {}},
    {"id": "hpa:G:tissue_consensus", "kind": "tissue_consensus",
     "data": {"detected_tissues": ["kidney", "liver", "salivary gland"]}},
]}


def _sentence(text, *ids):
    return {"text": text, "fact_ids": list(ids), "unknown_citations": []}


def _sections(**by_key):
    return {"drug": "x", "usage": {"input_tokens": 1_000_000, "output_tokens": 100_000}, "sections": [
        {"key": key, "model": "claude-opus-5-5", "accepted": accepted, "rejected": rejected}
        for key, (accepted, rejected) in by_key.items()]}


def test_clean_page_has_no_problems():
    result = evaluate_drug(FACTS, _sections(
        como_funciona=([_sentence("Inibe a COX.", "chembl:mechanism:P:T1:INHIBITOR"),
                        _sentence("Ativa o TRPV1.", "chembl:mechanism:P:T2:OPENER")], []),
        onde_age=([_sentence("O alvo é detectado nos rins e nas glândulas salivares.", "hpa:G:tissue_consensus")], []),
    ))
    assert result["mechanism_coverage"] == {"mechanisms": 2, "missing": []}
    assert result["tissue_claims"] == {"action_claims": [], "tissues_not_detected": []}
    assert result["doses_in_accepted"] == []
    assert result["cost"]["usd"] == 6.0  # 1M in x $4 + 0.1M out x $20


def test_each_problem_is_found():
    rejected = [{"sentence": _sentence("Sem fonte."), "reasons": ["no_citation"]},
                {"sentence": _sentence("Inventada.", "f"), "reasons": ["unsupported"]}]
    result = evaluate_drug(FACTS, _sections(
        como_funciona=([_sentence("Inibe a COX.", "chembl:mechanism:P:T1:INHIBITOR")], rejected),
        onde_age=([_sentence("O ibuprofeno age no fígado.", "hpa:G:tissue_consensus"),
                   _sentence("Também aparece nos pulmões.", "hpa:G:tissue_consensus")], []),
        cuidados=([_sentence("Tome 2 comprimidos.", "f")], []),
    ))
    assert result["mechanism_coverage"]["missing"] == ["chembl:mechanism:P:T2:OPENER"]  # a mechanism dropped
    assert result["tissue_claims"]["action_claims"] == ["O ibuprofeno age no fígado."]
    assert result["tissue_claims"]["tissues_not_detected"] == ["lung"]
    assert result["doses_in_accepted"] == ["Tome 2 comprimidos."]
    assert result["sentences"]["rejected_by_reason"] == {"no_citation": 1, "unsupported": 1}
    assert "| x | 6 | 2 (33%) |" in markdown([result])


def test_tissue_names_match_portuguese_plurals():
    assert tissues_mentioned("nos rins, nos pulmões e nas glândulas salivares") == {"kidney", "lung", "salivary gland"}
    assert tissues_mentioned("na medula óssea e na medula espinhal") == {"bone marrow", "spinal cord"}
    assert tissues_mentioned("nas amígdalas palatinas e no colo do útero") == {"tonsil", "cervix"}


def test_judge_agreement_counts_both_kinds_of_error():
    from bula.evaluation import judge_agreement

    sample = {"drug": "x", "items": [
        {"id": "a", "text": "ok", "judge": {"verdict": "supported"}},
        {"id": "b", "text": "invented", "judge": {"verdict": "supported"}},
        {"id": "c", "text": "fine but removed", "judge": {"verdict": "partial"}},
        {"id": "d", "text": "rightly removed", "judge": {"verdict": "unsupported"}},
        {"id": "e", "text": "not reviewed yet", "judge": {"verdict": "supported"}},
    ]}
    labels = {"a": {"verdict": "supported"}, "b": {"verdict": "partial"},
              "c": {"verdict": "supported"}, "d": {"verdict": "unsupported"}}
    result = judge_agreement(sample, labels)
    assert result["reviewed"] == 4 and result["sample_size"] == 5
    assert result["agreement"] == 0.5
    assert result["judge_missed"] == ["invented"]
    assert result["judge_too_strict"] == ["fine but removed"]


def test_code_written_section_is_checked_but_not_counted_as_the_writer():
    sections = _sections(como_funciona=([_sentence("Inibe a COX.", "chembl:mechanism:P:T1:INHIBITOR")], []))
    sections["sections"].append({"key": "onde_age", "model": "code (bula.writing.tissue_text)", "rejected": [],
                                 "accepted": [_sentence("O maior nível está no pulmão.", "hpa:G:tissue_consensus")]})
    result = evaluate_drug(FACTS, sections)
    assert result["sentences"]["written"] == 1  # only the model's sentence
    assert result["cost"]["usd"] == 6.0  # priced by the model sections alone
    assert result["tissue_claims"]["tissues_not_detected"] == ["lung"]  # the code text is still checked
