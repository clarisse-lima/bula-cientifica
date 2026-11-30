"""Open Targets: genetic and other evidence linking a target to a disease.

Used for "why this drug fits its indication": drug -> target (ChEMBL) -> disease (Open Targets).
The API is GraphQL and only accepts POST (a GET attempt returned HTTP 500 in the first check).

STATUS: not yet validated against the live API. Run `python scripts/check_sources.py` first;
until it passes, `collect` keeps this source off by default.
"""

from __future__ import annotations

from bula.http import Fetcher
from bula.models import Fact

API = "https://api.platform.opentargets.org/api/v4/graphql"

QUERY = """
query TargetDiseases($ensemblId: String!, $size: Int!) {
  target(ensemblId: $ensemblId) {
    approvedSymbol
    associatedDiseases(page: {index: 0, size: $size}) {
      rows {
        disease { id name }
        score
        datatypeScores { id score }
      }
    }
  }
}
"""


def _ot_id(term_id: str) -> str:
    """ChEMBL writes 'EFO:0000537'; Open Targets writes 'EFO_0000537'."""
    return term_id.replace(":", "_")


def associations_for_indications(
    fetcher: Fetcher, ensembl_id: str, indication_ids: list[str], size: int = 500
) -> list[Fact]:
    data = fetcher.post_json(API, {"query": QUERY, "variables": {"ensemblId": ensembl_id, "size": size}})
    target = ((data or {}).get("data") or {}).get("target")
    if not target:
        return []

    wanted = {_ot_id(term) for term in indication_ids if term}
    facts = []
    for row in target["associatedDiseases"]["rows"]:
        disease = row["disease"]
        if disease["id"] not in wanted:
            continue
        facts.append(
            Fact(
                id=f"opentargets:{ensembl_id}:{disease['id']}",
                source="opentargets",
                kind="target_disease_evidence",
                url=f"https://platform.opentargets.org/evidence/{ensembl_id}/{disease['id']}",
                data={
                    "gene": target["approvedSymbol"],
                    "disease": disease["name"],
                    "disease_id": disease["id"],
                    "overall_score": row["score"],
                    "scores_by_evidence_type": {item["id"]: item["score"] for item in row["datatypeScores"]},
                },
            )
        )
    return facts
