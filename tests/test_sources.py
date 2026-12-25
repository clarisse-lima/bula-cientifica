import pytest

from conftest import CHEMBL, FakeFetcher, load

from bula.sources import alphafold, chembl, hpa, openfda, opentargets, reactome
from bula.models import Fact


# --- ChEMBL ---------------------------------------------------------------------------

def test_mechanism_is_queried_by_parent_id(losartan_fetcher):
    facts = chembl.mechanisms(losartan_fetcher, "CHEMBL191")
    _, url, params = losartan_fetcher.calls[0]
    assert url.endswith("/mechanism.json")
    assert params == {"parent_molecule_chembl_id": "CHEMBL191"}
    # The record lives under the salt (losartan potassium), not the parent: keep that visible.
    assert facts[0].data["recorded_under"] == ["CHEMBL995"]
    assert facts[0].data["action_type"] == "ANTAGONIST"
    assert facts[0].data["chembl_record_ids"] == [220]
    assert facts[0].id == "chembl:mechanism:CHEMBL191:CHEMBL227:ANTAGONIST"


def test_dipyrone_mechanism_found_through_metamizole_parent():
    fetcher = FakeFetcher({f"{CHEMBL}/mechanism.json": load("chembl_mechanism_dipyrone.json")})
    facts = chembl.mechanisms(fetcher, "CHEMBL461522")
    assert len(facts) == 1
    assert facts[0].data["mechanism_of_action"] == "Cyclooxygenase inhibitor"
    assert facts[0].data["recorded_under"] == ["CHEMBL3989803"]


def test_paracetamol_keeps_all_three_mechanisms_and_sorts_pubmed_first():
    fetcher = FakeFetcher({f"{CHEMBL}/mechanism.json": load("chembl_mechanism_paracetamol.json")})
    facts = chembl.mechanisms(fetcher, "CHEMBL112")
    assert {f.data["mechanism_of_action"] for f in facts} == {
        "Cyclooxygenase inhibitor",
        "Anandamide amidohydrolase inhibitor",
        "Vanilloid receptor opener",
    }
    cox = next(f for f in facts if f.data["mechanism_of_action"] == "Cyclooxygenase inhibitor")
    assert [ref["type"] for ref in cox.data["references"]] == ["PubMed", "Wikipedia"]


def test_pagination_follows_next_link():
    page_1 = {"mechanisms": [{"mec_id": 1, "mechanism_of_action": "A", "action_type": "X",
                              "target_chembl_id": "T1", "molecule_chembl_id": "M"}],
              "page_meta": {"next": "/chembl/api/data/mechanism.json?offset=20"}}
    page_2 = {"mechanisms": [{"mec_id": 2, "mechanism_of_action": "B", "action_type": "X",
                              "target_chembl_id": "T2", "molecule_chembl_id": "M"}],
              "page_meta": {"next": None}}
    fetcher = FakeFetcher({
        f"{CHEMBL}/mechanism.json": page_1,
        "https://www.ebi.ac.uk/chembl/api/data/mechanism.json?offset=20": page_2,
    })
    assert [f.id for f in chembl.mechanisms(fetcher, "P")] == ["chembl:mechanism:P:T1:X", "chembl:mechanism:P:T2:X"]


def test_same_mechanism_recorded_per_salt_becomes_one_fact():
    # Real response: clopidogrel has 4 records of the same P2Y12 antagonism, one per salt.
    fetcher = FakeFetcher({f"{CHEMBL}/mechanism.json": load("chembl_mechanism_clopidogrel.json")})
    [fact] = chembl.mechanisms(fetcher, "CHEMBL1771")
    assert fact.id == "chembl:mechanism:CHEMBL1771:CHEMBL2001:ANTAGONIST"
    assert fact.data["chembl_record_ids"] == [1501, 9915, 9963, 10003]
    assert fact.data["recorded_under"] == ["CHEMBL1083385", "CHEMBL6068338", "CHEMBL6068333", "CHEMBL6068343"]
    assert fact.data["comments"] == ["Irreversible inhibitor"]
    # References from every record are kept, without duplicates.
    types = [ref["type"] for ref in fact.data["references"]]
    assert "DailyMed" in types and "EMA" in types
    keys = [(ref["type"], ref["id"]) for ref in fact.data["references"]]
    assert len(keys) == len(set(keys))


def test_different_mechanisms_are_never_merged():
    records = [{"mec_id": n, "mechanism_of_action": "Cyclooxygenase inhibitor", "action_type": action,
                "target_chembl_id": target, "molecule_chembl_id": "M"}
               for n, action, target in [(1, "INHIBITOR", "T1"), (2, "INHIBITOR", "T2"), (3, "AGONIST", "T1")]]
    fetcher = FakeFetcher({f"{CHEMBL}/mechanism.json": {"mechanisms": records}})
    assert len(chembl.mechanisms(fetcher, "P")) == 3


def test_target_extracts_accession_gene_and_pdb_structures(losartan_fetcher):
    target, fact = chembl.target(losartan_fetcher, "CHEMBL227")
    assert target.uniprot_accessions == ["P30556"]
    assert target.gene_symbols == ["AGTR1"]  # GENE_SYMBOL only, not GENE_SYMBOL_OTHER
    assert "4ZUD" in target.pdb_ids
    assert fact.kind == "target"


def test_unknown_molecule_returns_none():
    fetcher = FakeFetcher({f"{CHEMBL}/molecule.json": {"molecules": []}})
    assert chembl.resolve_parent(fetcher, "NOT A DRUG") is None


# --- Other sources ----------------------------------------------------------------------

def test_alphafold_keeps_confidence(losartan_fetcher):
    fact = alphafold.structure(losartan_fetcher, "P30556")
    assert fact.id == "alphafold:AF-P30556-F1"
    assert fact.data["mean_plddt"] == 82.31
    assert fact.data["fraction_plddt"]["very_low"] == 0.123
    assert fact.data["model_url"].endswith(".bcif")


def test_alphafold_missing_model_returns_none():
    assert alphafold.structure(FakeFetcher({}), "P00000") is None


def test_reactome_pathways(losartan_fetcher):
    facts = reactome.pathways(losartan_fetcher, "P30556")
    assert "G alpha (q) signalling events" in {f.data["name"] for f in facts}


def test_reactome_non_human_target_sends_no_species(losartan_fetcher):
    reactome.pathways(losartan_fetcher, "P30556", species=None)
    assert losartan_fetcher.calls[-1][2] is None


def test_hpa_keeps_only_exact_gene_match():
    rows = load("hpa_AGTR1.json") + [{"Gene": "AGTR1-AS1", "Ensembl": "ENSG0", "RNA tissue specific nTPM": {}}]
    fetcher = FakeFetcher({"https://www.proteinatlas.org/api/search_download.php": rows})
    classification, consensus = hpa.tissue_expression(fetcher, "AGTR1")
    assert classification.data["ensembl_id"] == "ENSG00000144891"
    assert classification.data["enhanced_tissues_ntpm"] == {"liver": 90.3, "placenta": 133.2}
    assert consensus.data["ensembl_id"] == "ENSG00000144891"


def test_hpa_consensus_profile_is_a_separate_fact_with_every_tissue():
    fetcher = FakeFetcher({"https://www.proteinatlas.org/api/search_download.php": load("hpa_AGTR1.json")})
    classification, consensus = hpa.tissue_expression(fetcher, "AGTR1")

    # Two facts, two IDs: text about kidney expression must not cite the "enhanced" classification.
    assert classification.id == "hpa:ENSG00000144891:tissue"
    assert consensus.id == "hpa:ENSG00000144891:tissue_consensus"
    assert consensus.kind == "tissue_consensus"

    profile = consensus.data["ntpm_by_tissue"]
    assert len(profile) == len(hpa.TISSUES) == 51
    assert {"skin", "stomach", "endometrium"} <= set(profile)  # HPA's numbered names, renamed
    # Where losartan acts is in the profile, even though HPA does not call it "enhanced".
    assert profile["kidney"] == 17.2
    assert profile["adrenal gland"] == 34.1
    assert profile["blood vessel"] == 11.4
    assert profile["bone marrow"] == 0.0

    # HPA's own cutoff, nTPM >= 1 = detected: the body map paints exactly these tissues.
    detected = consensus.data["detected_tissues"]
    assert {"kidney", "adrenal gland", "blood vessel", "liver", "placenta"} <= set(detected)
    assert "bone marrow" not in detected and "cerebral cortex" not in detected  # 0.0 and 0.1
    assert "appendix" in detected and "duodenum" not in detected  # 1.7 and 0.8: either side of 1
    assert all(profile[t] >= 1.0 for t in detected)
    assert len(detected) == sum(1 for v in profile.values() if v >= 1.0)
    assert fetcher.calls[0][2]["columns"].endswith("t_RNA_skin_1,t_RNA_stomach_1,t_RNA_endometrium_1")


def test_hpa_unknown_gene_returns_no_facts():
    assert hpa.tissue_expression(FakeFetcher({}), "NOPE") == []


def test_openfda_skips_combination_labels(losartan_fetcher):
    facts = openfda.label_sections(losartan_fetcher, "losartan")
    assert facts, "expected sections from the single-ingredient label"
    assert {f.data["generic_name"] for f in facts} == {"LOSARTAN POTASSIUM"}
    # The most recent label is single-ingredient here; the combination one comes second.
    assert all("df4f55f0-fb11-4f6f-a7ed-127b50f955fc" in f.id for f in facts)
    assert "label_drug_interactions" in {f.kind for f in facts}


def test_openfda_no_label():
    assert openfda.label_sections(FakeFetcher({}), "metamizole") == []


def _losartan_indications(losartan_fetcher):
    return chembl.indications(losartan_fetcher, "CHEMBL191")


def test_opentargets_maps_chembl_efo_indications_to_mondo(losartan_fetcher):
    # Real response: ChEMBL says EFO:0000537 "hypertension", Open Targets says MONDO_0005044.
    losartan_fetcher.routes[opentargets.API] = load("opentargets_AGTR1.json")
    facts = opentargets.associations_for_indications(
        losartan_fetcher, "ENSG00000144891", _losartan_indications(losartan_fetcher))
    by_disease = {f.data["disease_id"]: f.data for f in facts}

    hypertension = by_disease["MONDO_0005044"]
    assert hypertension["disease"] == "hypertensive disorder"
    assert hypertension["chembl_indication"] == "hypertension"
    assert hypertension["chembl_indication_id"] == "EFO:0000537"
    assert hypertension["chembl_indication_fact_id"] == "chembl:indication:CHEMBL191:EFO:0000537"
    assert hypertension["matched_via"] == "obsolete_term"
    assert by_disease["HP_0000093"]["matched_via"] == "same_id"
    # Associated with AGTR1 but not an approved indication of losartan: left out.
    assert "MONDO_0017609" not in by_disease and "MONDO_0005252" not in by_disease
    assert losartan_fetcher.calls[-1][0] == "POST"
    ids = [f.id for f in facts]
    assert "opentargets:ENSG00000144891:MONDO_0005044:EFO_0000537" in ids
    assert len(ids) == len(set(ids))


def test_opentargets_keeps_only_the_best_match_tier():
    indication = Fact(
        id="chembl:indication:X:EFO:0000537", source="chembl", kind="indication", url="u",
        data={"term": "hypertension", "efo_id": "EFO:0000537", "mesh_id": "D006973"})
    rows = [
        {"disease": {"id": "MONDO_0005044", "name": "hypertensive disorder",
                     "obsoleteTerms": ["EFO_0000537"], "dbXRefs": ["MESH:D006973"]},
         "score": 0.7, "datatypeScores": []},
        {"disease": {"id": "MONDO_9999999", "name": "only shares the MeSH code",
                     "obsoleteTerms": [], "dbXRefs": ["MESH:D006973"]},
         "score": 0.4, "datatypeScores": []},
    ]
    response = {"data": {"target": {"approvedSymbol": "AGTR1",
                                    "associatedDiseases": {"count": 2, "rows": rows}}}}
    facts = opentargets.associations_for_indications(
        FakeFetcher({opentargets.API: response}), "ENSG00000144891", [indication])
    assert [f.data["disease_id"] for f in facts] == ["MONDO_0005044"]


def test_opentargets_reads_every_page():
    class PagedFetcher:
        def __init__(self):
            self.indexes = []

        def post_json(self, url, body):
            index = body["variables"]["index"]
            self.indexes.append(index)
            size = opentargets.PAGE_SIZE if index == 0 else 1
            rows = [{"disease": {"id": f"MONDO_{index}_{n}", "name": "x", "obsoleteTerms": [],
                                 "dbXRefs": []}, "score": 0.1, "datatypeScores": []}
                    for n in range(size)]
            return {"data": {"target": {"approvedSymbol": "AGTR1", "associatedDiseases": {
                "count": opentargets.PAGE_SIZE + 1, "rows": rows}}}}

    fetcher = PagedFetcher()
    opentargets.associations_for_indications(fetcher, "ENSG00000144891", [])
    assert fetcher.indexes == [0, 1]


def test_opentargets_two_indications_on_one_disease_keep_both_links():
    def indication(efo, term):
        return Fact(id=f"chembl:indication:X:{efo}", source="chembl", kind="indication", url="u",
                    data={"term": term, "efo_id": efo, "mesh_id": None})

    merged = {"disease": {"id": "MONDO_1", "name": "merged disease",
                          "obsoleteTerms": ["EFO_0000001", "EFO_0000002"], "dbXRefs": []},
              "score": 0.6, "datatypeScores": []}
    response = {"data": {"target": {"approvedSymbol": "G",
                                    "associatedDiseases": {"count": 1, "rows": [merged]}}}}
    indications = [indication("EFO:0000001", "first"), indication("EFO:0000002", "second")]

    for order in (indications, indications[::-1]):
        facts = opentargets.associations_for_indications(
            FakeFetcher({opentargets.API: response}), "ENSG1", order)
        assert sorted(f.data["chembl_indication"] for f in facts) == ["first", "second"]
        assert sorted(f.id for f in facts) == ["opentargets:ENSG1:MONDO_1:EFO_0000001",
                                               "opentargets:ENSG1:MONDO_1:EFO_0000002"]


def test_opentargets_separates_independent_from_clinical_evidence(losartan_fetcher):
    losartan_fetcher.routes[opentargets.API] = load("opentargets_AGTR1.json")
    facts = opentargets.associations_for_indications(
        losartan_fetcher, "ENSG00000144891", _losartan_indications(losartan_fetcher))
    by_disease = {f.data["disease_id"]: f.data for f in facts}

    # Hypertension: independent evidence (literature, animal model, genetic literature) + clinical.
    hypertension = by_disease["MONDO_0005044"]
    assert hypertension["evidence_level"] == "genetic_experimental"  # animal model, genetic literature
    assert hypertension["evidence_level_note"] is None
    assert {e["type"] for e in hypertension["independent_evidence"]} == {
        "literature", "animal_model", "genetic_literature"}
    assert hypertension["clinical_evidence"] == {"clinical": pytest.approx(0.999, abs=1e-3)}
    assert hypertension["unclassified_evidence"] == {}
    assert hypertension["excluded_evidence"] == {}
    assert "scores_by_evidence_type" not in hypertension  # the mixed dict is gone

    # Only literature is marked as automated text mining.
    mining = {e["type"]: e["automated_text_mining"] for e in hypertension["independent_evidence"]}
    assert mining == {"literature": True, "animal_model": False, "genetic_literature": False}

    # Proteinuria: only clinical evidence -> circular, no independent support.
    proteinuria = by_disease["HP_0000093"]
    assert proteinuria["evidence_level"] == "clinical_only"

    # Kidney disorder: literature (text mining) + clinical -> literature only, with the warning note.
    kidney = by_disease["MONDO_0005240"]
    assert kidney["evidence_level"] == "literature_only"
    assert "automated text mining" in kidney["evidence_level_note"]
    assert proteinuria["independent_evidence"] == []
    assert set(proteinuria["clinical_evidence"]) == {"clinical"}


def test_opentargets_unknown_evidence_type_is_left_unclassified():
    indication = Fact(id="chembl:indication:X:EFO:0000537", source="chembl", kind="indication",
                      url="u", data={"term": "hypertension", "efo_id": "EFO:0000537", "mesh_id": None})
    row = {"disease": {"id": "EFO_0000537", "name": "hypertension", "obsoleteTerms": [], "dbXRefs": []},
           "score": 0.5,
           "datatypeScores": [{"id": "clinical", "score": 0.9}, {"id": "new_type", "score": 0.3}]}
    response = {"data": {"target": {"approvedSymbol": "G",
                                    "associatedDiseases": {"count": 1, "rows": [row]}}}}
    [fact] = opentargets.associations_for_indications(
        FakeFetcher({opentargets.API: response}), "ENSG1", [indication])

    # Not guessed: neither independent nor clinical, and it does not count as independent support.
    assert fact.data["unclassified_evidence"] == {"new_type": 0.3}
    assert fact.data["independent_evidence"] == []
    assert fact.data["evidence_level"] == "clinical_only"  # the unknown type adds nothing


def test_opentargets_zero_score_is_not_independent_support():
    data = opentargets._classify_evidence([{"id": "animal_model", "score": 0.0}])
    assert data["evidence_level"] is None


def test_opentargets_rna_expression_is_excluded_by_decision():
    data = opentargets._classify_evidence([{"id": "rna_expression", "score": 0.3}])
    assert data["excluded_evidence"] == {"rna_expression": 0.3}
    assert data["unclassified_evidence"] == {}
    assert data["evidence_level"] is None  # not one of the three levels: no level is invented


def test_opentargets_evidence_level_takes_the_strongest_present():
    def level(*scores):
        return opentargets._classify_evidence([{"id": k, "score": v} for k, v in scores])["evidence_level"]

    assert level(("literature", 0.9), ("genetic_association", 0.01), ("clinical", 1.0)) == "genetic_experimental"
    assert level(("genetic_literature", 0.2)) == "genetic_experimental"
    assert level(("literature", 0.01), ("clinical", 0.99)) == "literature_only"  # no minimum score
    assert level(("literature", 0.3), ("animal_model", 0.0)) == "literature_only"  # zero = absent
    assert level(("clinical", 0.5), ("rna_expression", 0.8)) == "clinical_only"
    assert level() is None


class _RouteFetcher:
    """openFDA answers differently with and without the route filter."""

    def __init__(self, with_route, without_route):
        self.with_route, self.without_route, self.queries = with_route, without_route, []

    def get_json(self, url, params=None):
        self.queries.append(params["search"])
        return self.with_route if "openfda.route" in params["search"] else self.without_route


def _label(set_id, route, **sections):
    return {"set_id": set_id, "effective_time": "20260101",
            "openfda": {"generic_name": ["IBUPROFEN"], "route": [route]},
            "mechanism_of_action": ["COX inhibitor."], **sections}


def test_openfda_picks_the_label_of_the_main_route():
    oral = _label("oral-1", "ORAL")
    fetcher = _RouteFetcher({"results": [oral]}, {"results": [_label("iv-1", "INTRAVENOUS"), oral]})
    facts = openfda.label_sections(fetcher, "ibuprofen", "ORAL")
    assert 'openfda.route:"ORAL"' in fetcher.queries[0]
    assert all(":oral-1:" in f.id for f in facts)
    assert facts[0].data["route"] == ["ORAL"] and facts[0].data["route_matched"] is True


def test_openfda_falls_back_to_any_route_and_says_so():
    fetcher = _RouteFetcher({"results": []}, {"results": [_label("iv-1", "INTRAVENOUS")]})
    facts = openfda.label_sections(fetcher, "ibuprofen", "ORAL")
    assert len(fetcher.queries) == 2
    assert facts[0].data["route_matched"] is False
    assert facts[0].data["wanted_route"] == "ORAL"


def test_openfda_reads_every_leaflet_section_from_an_older_format_label():
    # Real response: the most recent oral prescription label is a combination (skipped);
    # the single-ingredient one uses the older label format.
    data = load("openfda_label_ibuprofen_oral.json")
    facts = openfda.label_sections(FakeFetcher({openfda.API: data}), "ibuprofen", "ORAL")
    by_kind = {f.kind: f.data for f in facts}

    assert {f.data["generic_name"] for f in facts} == {"IBUPROFEN"}
    assert facts[0].data["route"] == ["ORAL"]
    # Older format: mechanism lives in "clinical pharmacology", warnings and precautions are split.
    assert by_kind["label_mechanism_of_action"]["label_fields"] == ["clinical_pharmacology"]
    assert "prostaglandin" in by_kind["label_mechanism_of_action"]["text"]
    assert by_kind["label_warnings_and_precautions"]["label_fields"] == ["warnings", "precautions"]
    assert by_kind["label_lactation"]["label_fields"] == ["nursing_mothers"]
    # No pharmacokinetics section in the older format: it is read from clinical pharmacology too.
    assert by_kind["label_pharmacokinetics"]["label_fields"] == ["clinical_pharmacology"]
    for kind in ("label_pregnancy", "label_pediatric_use", "label_geriatric_use", "label_overdosage",
                 "label_boxed_warning", "label_adverse_reactions", "label_drug_interactions"):
        assert kind in by_kind, kind
    # Dosing is never read.
    assert not {"label_dosage_and_administration", "label_dosage_forms_and_strengths"} & set(by_kind)
    assert not any(field.startswith("dosage") for d in by_kind.values() for field in d["label_fields"])


def test_openfda_prefers_the_current_label_format():
    old_newer = {**_label("old", "ORAL"), "effective_time": "20260601"}
    del old_newer["mechanism_of_action"]
    old_newer["clinical_pharmacology"] = ["Older label."]
    current_older = {**_label("current", "ORAL"), "effective_time": "20250101"}
    fetcher = _RouteFetcher({"results": [old_newer, current_older]}, {"results": []})
    facts = openfda.label_sections(fetcher, "ibuprofen", "ORAL")
    assert all(":current:" in f.id for f in facts)


def _chosen(*labels):
    facts = openfda.label_sections(FakeFetcher({openfda.API: {"results": list(labels)}}), "x", "ORAL")
    return facts[0].id.split(":")[2]


def test_openfda_does_not_lose_a_boxed_warning_most_labels_carry():
    boxed = {"boxed_warning": ["WARNING: FETAL TOXICITY"]}
    assert _chosen(_label("newest", "ORAL"), _label("a", "ORAL", **boxed), _label("b", "ORAL", **boxed)) == "a"
    # Carried by a minority only: the most recent label stays.
    assert _chosen(_label("newest", "ORAL"), _label("other", "ORAL"), _label("a", "ORAL", **boxed)) == "newest"


def test_openfda_prefers_the_plain_form_to_a_modified_release_one():
    er = _label("er", "ORAL", indications_and_usage=["X extended-release tablets are indicated for..."])
    assert _chosen(er, _label("plain", "ORAL", indications_and_usage=["X tablets are indicated for..."])) == "plain"
    assert _chosen(er) == "er"


def test_openfda_prefers_a_label_with_interactions():
    older = _label("older-format", "ORAL", drug_interactions=["Warfarin."], clinical_pharmacology=["Older label."])
    del older["mechanism_of_action"]
    assert _chosen(_label("no-interactions", "ORAL"), older) == "older-format"


def test_openfda_skips_combinations_without_a_separator_in_the_name():
    combo = _label("combo", "ORAL")
    combo["openfda"] = {"generic_name": ["LORATADINE PSEUDOEPHEDRINE SULFATE"], "route": ["ORAL"],
                        "substance_name": ["LORATADINE", "PSEUDOEPHEDRINE SULFATE"]}
    slash = _label("slash", "ORAL")
    slash["openfda"] = {"generic_name": ["OLMESARTAN / AMLODIPINE"], "route": ["ORAL"]}
    assert _chosen(combo, slash, _label("single", "ORAL")) == "single"


def test_openfda_current_format_uses_its_own_sections():
    label = _label("plr", "ORAL", warnings_and_cautions=["W."], warnings=["old W."], lactation=["L."])
    facts = openfda.label_sections(FakeFetcher({openfda.API: {"results": [label]}}), "ibuprofen", "ORAL")
    by_kind = {f.kind: f.data for f in facts}
    assert by_kind["label_warnings_and_precautions"]["text"] == "W."
    assert by_kind["label_lactation"]["label_fields"] == ["lactation"]


def test_openfda_takes_lactation_from_section_8_when_it_has_no_field():
    usp = ("8.1 Pregnancy Risk Summary Stop the drug (see 8.2 ). "
           "8.2 Lactation Risk Summary It is not known whether the drug is excreted in human milk. "
           "8.4 Pediatric Use Safety not established.")
    label = _label("plr", "ORAL", use_in_specific_populations=[usp])
    facts = openfda.label_sections(FakeFetcher({openfda.API: {"results": [label]}}), "x", "ORAL")
    lactation = next(f.data for f in facts if f.kind == "label_lactation")
    assert lactation["label_fields"] == ["use_in_specific_populations#8.2"]
    assert lactation["text"] == ("8.2 Lactation Risk Summary It is not known whether the drug "
                                 "is excreted in human milk.")


def test_openfda_over_the_counter_label_for_paracetamol():
    # Real response: oral paracetamol in the US is sold over the counter ("Drug Facts" label).
    data = load("openfda_label_acetaminophen_otc.json")
    fetcher = FakeFetcher({openfda.API: data})
    facts = openfda.label_sections(fetcher, "acetaminophen", "ORAL", "HUMAN OTC DRUG")
    by_kind = {f.kind: f.data for f in facts}

    assert 'openfda.product_type:"HUMAN OTC DRUG"' in fetcher.calls[0][2]["search"]
    assert {f.data["generic_name"] for f in facts} == {"ACETAMINOPHEN"}  # the combination is skipped
    assert {f.data["product_type"] for f in facts} == {"HUMAN OTC DRUG"}
    for kind in ("label_purpose", "label_indications_and_usage", "label_do_not_use", "label_ask_doctor",
                 "label_stop_use", "label_pregnancy_or_breast_feeding", "label_warnings_and_precautions"):
        assert kind in by_kind, kind
    assert "label_mechanism_of_action" not in by_kind  # Drug Facts labels have none: ChEMBL covers it
    # The label has dosing directions; they are never read.
    assert not any(field.startswith("dosage") for d in by_kind.values() for field in d["label_fields"])


def test_openfda_defaults_to_prescription_labels():
    fetcher = FakeFetcher({openfda.API: {"results": []}})
    openfda.label_sections(fetcher, "losartan", "ORAL")
    assert 'openfda.product_type:"HUMAN PRESCRIPTION DRUG"' in fetcher.calls[0][2]["search"]
