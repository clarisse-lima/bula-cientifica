from conftest import CHEMBL, FakeFetcher

from bula.collect import collect, load_drug
from bula.http import FetchError


def test_losartan_end_to_end(losartan_fetcher):
    result = collect(load_drug("losartana"), losartan_fetcher)

    assert result.parent_chembl_id == "CHEMBL191"
    kinds = {fact.kind for fact in result.facts}
    for expected in ("mechanism", "indication", "target", "structure", "pathway",
                     "tissue_expression", "label_mechanism_of_action", "label_drug_interactions",
                     "target_disease_evidence", "tissue_consensus"):
        assert expected in kinds, f"missing {expected}"
    assert result.warnings == []
    # Fact IDs are unique: they are what the writing step will cite.
    ids = [fact.id for fact in result.facts]
    assert len(ids) == len(set(ids))


def test_unknown_drug_name_is_rejected():
    import pytest
    with pytest.raises(KeyError):
        load_drug("remedio inventado")


def test_drug_without_fda_label_still_collects():
    drug = {"pt": "dipirona", "chembl_name": "METAMIZOLE", "fda_name": None}
    fetcher = FakeFetcher({
        f"{CHEMBL}/molecule.json": {"molecules": [{"molecule_chembl_id": "CHEMBL461522",
                                                    "molecule_hierarchy": {"parent_chembl_id": "CHEMBL461522"}}]},
        f"{CHEMBL}/mechanism.json": {"mechanisms": [{"mec_id": 6238, "mechanism_of_action": "Cyclooxygenase inhibitor",
                                                      "action_type": "INHIBITOR", "target_chembl_id": "CHEMBL2094253",
                                                      "molecule_chembl_id": "CHEMBL3989803"}]},
    })
    result = collect(drug, fetcher)
    assert [f.kind for f in result.facts if f.kind == "mechanism"] == ["mechanism"]
    assert any("not approved in the US" in w for w in result.warnings)
    assert any("target CHEMBL2094253 not found" in w for w in result.warnings)


def test_failing_source_becomes_warning(losartan_fetcher):
    class Flaky(type(losartan_fetcher)):
        def get_json(self, url, params=None):
            if "alphafold" in url:
                raise FetchError("503 from alphafold")
            return super().get_json(url, params)

    fetcher = Flaky(losartan_fetcher.routes)
    result = collect(load_drug("losartana"), fetcher)
    assert "structure" not in {f.kind for f in result.facts}
    assert any("alphafold" in w and "unavailable" in w for w in result.warnings)
    assert "mechanism" in {f.kind for f in result.facts}  # the rest of the page still works


def test_unknown_molecule_stops_early_with_warning():
    result = collect({"pt": "x", "chembl_name": "NOPE", "fda_name": None},
                     FakeFetcher({f"{CHEMBL}/molecule.json": {"molecules": []}}))
    assert result.facts == []
    assert result.warnings == ["chembl: no molecule named NOPE"]


def test_unclassified_evidence_type_becomes_a_warning(losartan_fetcher):
    import copy

    from conftest import load

    response = copy.deepcopy(load("opentargets_AGTR1.json"))
    for row in response["data"]["target"]["associatedDiseases"]["rows"]:
        if row["disease"]["id"] == "MONDO_0005044":
            row["datatypeScores"].append({"id": "new_type", "score": 0.2})
            row["datatypeScores"].append({"id": "rna_expression", "score": 0.2})  # excluded: no warning
    losartan_fetcher.routes["https://api.platform.opentargets.org/api/v4/graphql"] = response

    result = collect(load_drug("losartana"), losartan_fetcher)
    assert result.warnings == [
        "opentargets: evidence type 'new_type' is not classified as independent "
        "or clinical (AGTR1 - hypertensive disorder); ask the author"
    ]
