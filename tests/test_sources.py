from conftest import CHEMBL, FakeFetcher, load

from bula.sources import alphafold, chembl, hpa, openfda, opentargets, reactome


# --- ChEMBL ---------------------------------------------------------------------------

def test_mechanism_is_queried_by_parent_id(losartan_fetcher):
    facts = chembl.mechanisms(losartan_fetcher, "CHEMBL191")
    _, url, params = losartan_fetcher.calls[0]
    assert url.endswith("/mechanism.json")
    assert params == {"parent_molecule_chembl_id": "CHEMBL191"}
    # The record lives under the salt (losartan potassium), not the parent: keep that visible.
    assert facts[0].data["recorded_under"] == "CHEMBL995"
    assert facts[0].data["action_type"] == "ANTAGONIST"
    assert facts[0].id == "chembl:mechanism:220"


def test_dipyrone_mechanism_found_through_metamizole_parent():
    fetcher = FakeFetcher({f"{CHEMBL}/mechanism.json": load("chembl_mechanism_dipyrone.json")})
    facts = chembl.mechanisms(fetcher, "CHEMBL461522")
    assert len(facts) == 1
    assert facts[0].data["mechanism_of_action"] == "Cyclooxygenase inhibitor"
    assert facts[0].data["recorded_under"] == "CHEMBL3989803"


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
    assert [f.id for f in chembl.mechanisms(fetcher, "P")] == ["chembl:mechanism:1", "chembl:mechanism:2"]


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
    fact = hpa.tissue_expression(fetcher, "AGTR1")
    assert fact.data["ensembl_id"] == "ENSG00000144891"
    assert fact.data["enhanced_tissues_ntpm"] == {"liver": 90.3, "placenta": 133.2}


def test_openfda_skips_combination_labels(losartan_fetcher):
    facts = openfda.label_sections(losartan_fetcher, "losartan")
    assert facts, "expected sections from the single-ingredient label"
    assert {f.data["generic_name"] for f in facts} == {"LOSARTAN POTASSIUM"}
    # The most recent label is single-ingredient here; the combination one comes second.
    assert all("df4f55f0-fb11-4f6f-a7ed-127b50f955fc" in f.id for f in facts)
    assert "label_drug_interactions" in {f.kind for f in facts}


def test_openfda_no_label():
    assert openfda.label_sections(FakeFetcher({}), "metamizole") == []


def test_opentargets_filters_to_drug_indications():
    # Synthetic response (the live API is not validated yet; see scripts/check_sources.py).
    response = {"data": {"target": {"approvedSymbol": "AGTR1", "associatedDiseases": {"rows": [
        {"disease": {"id": "EFO_0000537", "name": "hypertension"}, "score": 0.8,
         "datatypeScores": [{"id": "genetic_association", "score": 0.7}]},
        {"disease": {"id": "EFO_0000000", "name": "unrelated"}, "score": 0.5, "datatypeScores": []},
    ]}}}}
    fetcher = FakeFetcher({opentargets.API: response})
    facts = opentargets.associations_for_indications(fetcher, "ENSG00000144891", ["EFO:0000537", None])
    assert [f.data["disease"] for f in facts] == ["hypertension"]
    assert fetcher.calls[0][0] == "POST"
