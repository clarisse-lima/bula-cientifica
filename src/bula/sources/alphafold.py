"""AlphaFold DB: predicted 3D structure of a target protein (current API schema; the legacy one was retired in June 2026)."""

from __future__ import annotations

from bula.http import Fetcher
from bula.models import Fact

API = "https://alphafold.ebi.ac.uk/api/prediction"


def structure(fetcher: Fetcher, uniprot_accession: str) -> Fact | None:
    entries = fetcher.get_json(f"{API}/{uniprot_accession}")
    if not entries:
        return None

    # The endpoint can return several models (e.g. fragments or complexes). Keep the single-chain
    # model of the canonical UniProt entry.
    candidates = [
        entry for entry in entries
        if entry.get("uniprotAccession") == uniprot_accession and not entry.get("isComplex")
    ]
    if not candidates:
        return None
    entry = candidates[0]

    return Fact(
        id=f"alphafold:{entry['entryId']}",
        source="alphafold",
        kind="structure",
        url=f"https://alphafold.ebi.ac.uk/entry/{uniprot_accession}",
        data={
            "entry_id": entry["entryId"],
            "uniprot_accession": uniprot_accession,
            "gene": entry.get("gene"),
            "protein": entry.get("uniprotDescription"),
            "organism": entry.get("organismScientificName"),
            "model_version": entry.get("latestVersion"),
            # Confidence must always be shown with the model, never hidden.
            "mean_plddt": entry.get("globalMetricValue"),
            "fraction_plddt": {
                "very_high": entry.get("fractionPlddtVeryHigh"),
                "confident": entry.get("fractionPlddtConfident"),
                "low": entry.get("fractionPlddtLow"),
                "very_low": entry.get("fractionPlddtVeryLow"),
            },
            "model_url": entry.get("bcifUrl") or entry.get("cifUrl"),
            "pae_image_url": entry.get("paeImageUrl"),
        },
    )
