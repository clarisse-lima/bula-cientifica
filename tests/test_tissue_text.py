"""The tissue section written by code from HPA facts (no model call)."""

from bula.models import DrugFacts, Fact
from bula.writing.tissue_text import gene_sentences, tissue_section


def _consensus(gene, profile):
    return {"id": f"hpa:{gene}:tissue_consensus", "kind": "tissue_consensus",
            "data": {"gene": gene, "ntpm_by_tissue": profile,
                     "detected_tissues": [t for t, v in profile.items() if v >= 1]}}


CLASSIFICATION = {"id": "hpa:G:tissue", "kind": "tissue_expression",
                  "data": {"gene": "G", "specificity": "Tissue enhanced", "distribution": "Detected in many"}}


def test_top_tissue_comparison_classification_and_the_rest():
    profile = {"placenta": 133.2, "liver": 90.3, "kidney": 17.2, "skin": 2.0, "retina": 0.4}
    texts = [s.text for s in gene_sentences(_consensus("G", profile), CLASSIFICATION)]
    assert texts[0] == "O maior nível de RNA do gene G medido pelo HPA (Human Protein Atlas) está na placenta: 133,2 nTPM."
    assert texts[1] == ("O segundo maior nível está no fígado, com 90,3 nTPM; "
                        "o nível na placenta é 1,5 vez o do fígado.")
    # HPA's own words, quoted, citing the classification fact.
    assert "“Tissue enhanced”, com distribuição “Detected in many”" in texts[2]
    # The rest, highest first, with values; below the cutoff (retina 0.4) never appears.
    assert texts[3].endswith("(valores em nTPM): rim (17,2) e pele (2,0).")
    assert not any("retina" in t for t in texts)


def test_every_sentence_cites_its_hpa_fact():
    sentences = gene_sentences(_consensus("G", {"liver": 30.0, "kidney": 10.0, "lung": 5.0}), CLASSIFICATION)
    assert [s.fact_ids for s in sentences] == [["hpa:G:tissue_consensus"], ["hpa:G:tissue_consensus"],
                                               ["hpa:G:tissue"], ["hpa:G:tissue_consensus"]]


def test_plural_vezes_and_near_equal_levels():
    three = gene_sentences(_consensus("G", {"liver": 30.0, "kidney": 10.0}), None)[1].text
    assert three.endswith("o nível no fígado é 3 vezes o do rim.")
    same = gene_sentences(_consensus("G", {"liver": 10.2, "skin": 10.0}), None)[1].text
    assert same.endswith("o nível no fígado é praticamente igual ao da pele.")


def test_gene_detected_nowhere():
    [sentence] = gene_sentences(_consensus("G", {"liver": 0.5, "kidney": 0.1}), None)
    assert "não foi detectado pelo HPA" in sentence.text and "em nenhum dos 2 tecidos medidos" in sentence.text


def _drug(query, facts):
    return DrugFacts(query=query, inn=query, parent_chembl_id="CHEMBL1",
                     facts=[Fact(source="hpa", url="https://www.proteinatlas.org", **f) for f in facts])


LABEL = {"id": "openfda:label:L:mechanism_of_action", "kind": "label_mechanism_of_action", "data": {}}
MECHANISM = {"id": "chembl:mechanism:P:T:INHIBITOR", "kind": "mechanism", "data": {}}


def test_section_opens_with_the_may_act_warning_before_any_number():
    facts = [_consensus("G", {"liver": 3.0}), CLASSIFICATION, LABEL]
    for query, phrase in (("losartana", "onde a losartana pode agir, e não onde ela age: onde ela age, segundo a bula"),
                          ("ibuprofeno", "onde o ibuprofeno pode agir, e não onde ele age: onde ele age, segundo a bula")):
        section = tissue_section(_drug(query, facts))
        first = section["accepted"][0]
        assert phrase in first["text"] and first["text"].endswith("está em “Como funciona”.")
        assert "nTPM" not in first["text"] and "nTPM" in section["accepted"][1]["text"]
        assert first["fact_ids"] == ["hpa:G:tissue_consensus", LABEL["id"]]
        assert section["model"].startswith("code") and section["usage"] == {} and section["rejected"] == []


def test_without_a_label_mechanism_the_warning_points_to_chembl():
    section = tissue_section(_drug("paracetamol", [_consensus("G", {"liver": 3.0}), MECHANISM]))
    first = section["accepted"][0]
    assert "segundo o ChEMBL, está em “Como funciona”" in first["text"]
    assert first["fact_ids"] == ["hpa:G:tissue_consensus", MECHANISM["id"]]


def test_no_hpa_facts_no_section():
    assert tissue_section(_drug("x", [])) is None
