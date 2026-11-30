"""Human Protein Atlas: in which tissues a target gene is expressed.

Caution found in the first data check: for AGTR1 (losartan's target) HPA reports
"Tissue enhanced" in liver and placenta. Losartan's clinical effects, though, come from
vessels, adrenal gland and kidney. "Enhanced" means "higher than the average tissue",
not "where the drug acts". The page must not turn this field into "the drug acts in the liver";
the body map needs the full expression profile (v1 TODO: HPA consensus tissue table).
"""

from __future__ import annotations

from bula.http import Fetcher
from bula.models import Fact

API = "https://www.proteinatlas.org/api/search_download.php"


def tissue_expression(fetcher: Fetcher, gene_symbol: str) -> Fact | None:
    rows = fetcher.get_json(
        API,
        params={
            "search": gene_symbol,
            "format": "json",
            "columns": "g,up,eg,rnats,rnatd,rnatsm",
            "compress": "no",
        },
    ) or []
    # The search is fuzzy (searching AGTR1 can also return related genes); keep the exact match.
    matches = [row for row in rows if row.get("Gene", "").upper() == gene_symbol.upper()]
    if not matches:
        return None
    row = matches[0]
    ensembl = row["Ensembl"]
    enhanced = {tissue: float(ntpm) for tissue, ntpm in (row.get("RNA tissue specific nTPM") or {}).items()}

    return Fact(
        id=f"hpa:{ensembl}:tissue",
        source="hpa",
        kind="tissue_expression",
        url=f"https://www.proteinatlas.org/{ensembl}-{row['Gene']}/tissue",
        data={
            "gene": row["Gene"],
            "ensembl_id": ensembl,
            "specificity": row.get("RNA tissue specificity"),
            "distribution": row.get("RNA tissue distribution"),
            "enhanced_tissues_ntpm": enhanced,
            "note": "Enhanced tissues are relative to other tissues; they are not where the drug acts.",
        },
    )
