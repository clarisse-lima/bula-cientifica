"""Reactome: the biological pathways a target protein takes part in."""

from __future__ import annotations

from bula.http import Fetcher
from bula.models import Fact

API = "https://reactome.org/ContentService/data/mapping/UniProt"
HUMAN = 9606


def pathways(fetcher: Fetcher, uniprot_accession: str, species: int | None = HUMAN) -> list[Fact]:
    """Pathways for a protein. Non-human targets (e.g. bacterial proteins for antibiotics)
    usually have none in Reactome; that is a gap to report, not an error."""
    params = {"species": species} if species else None
    records = fetcher.get_json(f"{API}/{uniprot_accession}/pathways", params=params) or []
    return [
        Fact(
            id=f"reactome:{record['stId']}",
            source="reactome",
            kind="pathway",
            url=f"https://reactome.org/content/detail/{record['stId']}",
            data={
                "pathway_id": record["stId"],
                "name": record["displayName"],
                "protein": uniprot_accession,
                "has_diagram": record.get("hasDiagram", False),
                "in_disease": record.get("isInDisease", False),
            },
        )
        for record in records
    ]
