"""Human Protein Atlas: in which tissues a target gene is expressed.

Caution found in the first data check: for AGTR1 (losartan's target) HPA reports
"Tissue enhanced" in liver and placenta. Losartan's clinical effects, though, come from
vessels, adrenal gland and kidney. "Enhanced" means "higher than the average tissue",
not "where the drug acts". The page must not turn this field into "the drug acts in the liver".

So one request returns two separate facts, which the text cites separately:
- `hpa:<ensembl>:tissue`: HPA's classification (specificity, distribution, enhanced tissues);
- `hpa:<ensembl>:tissue_consensus`: the measured consensus RNA level (nTPM) in every one of the
  51 tissues, which is what the body map draws. The only classification is HPA's own cutoff
  (nTPM >= 1 = "detected"; decision 30/11/2026); no "high/low" bands.
"""

from __future__ import annotations

from bula.http import Fetcher
from bula.models import Fact

API = "https://www.proteinatlas.org/api/search_download.php"

# Tissues of HPA's consensus dataset, as named in the search_download column codes
# (`t_RNA_<tissue>`, returned as "Tissue RNA - <tissue name> [nTPM]"). Skin and stomach were added on
# 01/12/2026 at the author's request: HPA names them "skin 1" and "stomach 1" (codes t_RNA_skin_1,
# t_RNA_stomach_1); they are stored as "skin" and "stomach". Endometrium (t_RNA_endometrium_1, "endometrium 1") was added
# the same way, also at the author's request.
TISSUES = (
    "adipose_tissue", "adrenal_gland", "amygdala", "appendix", "basal_ganglia", "blood_vessel",
    "bone_marrow", "breast", "cerebellum", "cerebral_cortex", "cervix", "choroid_plexus", "colon",
    "duodenum", "epididymis", "esophagus", "fallopian_tube", "gallbladder", "heart_muscle",
    "hippocampal_formation", "hypothalamus", "kidney", "liver", "lung", "lymph_node", "midbrain",
    "ovary", "pancreas", "parathyroid_gland", "pituitary_gland", "placenta", "prostate", "rectum",
    "retina", "salivary_gland", "seminal_vesicle", "skeletal_muscle", "small_intestine",
    "smooth_muscle", "spinal_cord", "spleen", "testis", "thymus", "thyroid_gland", "tongue",
    "tonsil", "urinary_bladder", "vagina", "skin_1", "stomach_1", "endometrium_1",
)
RENAME = {"skin 1": "skin", "stomach 1": "stomach", "endometrium 1": "endometrium"}  # HPA's numbered names -> plain tissue names
COLUMNS = "g,up,eg,rnats,rnatd,rnatsm," + ",".join(f"t_RNA_{tissue}" for tissue in TISSUES)

# HPA's own cutoff: a gene counts as "detected" in a tissue at nTPM >= 1.
HPA_DETECTION_CUTOFF_NTPM = 1.0


def _consensus(row: dict) -> dict[str, float]:
    """{'kidney': 17.2, ...} from the 'Tissue RNA - kidney [nTPM]' columns."""
    profile = {}
    for key, value in row.items():
        if key.startswith("Tissue RNA - ") and key.endswith(" [nTPM]") and value is not None:
            name = key.removeprefix("Tissue RNA - ").removesuffix(" [nTPM]")
            profile[RENAME.get(name, name)] = float(value)
    return profile


def tissue_expression(fetcher: Fetcher, gene_symbol: str) -> list[Fact]:
    rows = fetcher.get_json(
        API,
        params={"search": gene_symbol, "format": "json", "columns": COLUMNS, "compress": "no"},
    ) or []
    # The search is fuzzy (searching AGTR1 can also return related genes); keep the exact match.
    matches = [row for row in rows if row.get("Gene", "").upper() == gene_symbol.upper()]
    if not matches:
        return []
    row = matches[0]
    ensembl = row["Ensembl"]
    url = f"https://www.proteinatlas.org/{ensembl}-{row['Gene']}/tissue"
    enhanced = {tissue: float(ntpm) for tissue, ntpm in (row.get("RNA tissue specific nTPM") or {}).items()}

    facts = [Fact(
        id=f"hpa:{ensembl}:tissue",
        source="hpa",
        kind="tissue_expression",
        url=url,
        data={
            "gene": row["Gene"],
            "ensembl_id": ensembl,
            "specificity": row.get("RNA tissue specificity"),
            "distribution": row.get("RNA tissue distribution"),
            "enhanced_tissues_ntpm": enhanced,
            "note": "Enhanced tissues are relative to other tissues; they are not where the drug acts.",
        },
    )]

    profile = _consensus(row)
    if profile:
        facts.append(Fact(
            id=f"hpa:{ensembl}:tissue_consensus",
            source="hpa",
            kind="tissue_consensus",
            url=url,
            data={
                "gene": row["Gene"],
                "ensembl_id": ensembl,
                "ntpm_by_tissue": profile,
                "hpa_detection_cutoff_ntpm": HPA_DETECTION_CUTOFF_NTPM,
                "detected_tissues": sorted(
                    tissue for tissue, ntpm in profile.items() if ntpm >= HPA_DETECTION_CUTOFF_NTPM),
                "note": "RNA level of the target gene in each tissue. Expression shows where the drug "
                        "could act, not where it does.",
            },
        ))
    return facts
