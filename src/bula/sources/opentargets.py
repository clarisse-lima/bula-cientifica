"""Open Targets: genetic and other evidence linking a target to a disease.

Used for "why this drug fits its indication": drug -> target (ChEMBL) -> disease (Open Targets).
The API is GraphQL and only accepts POST (a GET attempt returned HTTP 500 in the first check).

Disease IDs do not line up directly. ChEMBL still writes indications with EFO IDs
(hypertension = EFO:0000537), while Open Targets moved most diseases to MONDO
(hypertensive disorder = MONDO_0005044). The MONDO record keeps the old ID in `obsoleteTerms`
and in `dbXRefs`, so an indication is matched in this order, keeping only the best tier:
    1. same ID              2. old ID in obsoleteTerms
    3. EFO in dbXRefs       4. MeSH in dbXRefs
Each fact keeps both names and both IDs, so the page can show that the link was made by an
ontology mapping (decision 30/11/2026: show both names). There is one fact per (disease, ChEMBL
indication) pair, ID `opentargets:<ensembl>:<disease>:<indication>`, so two indications that map to
the same disease never overwrite each other.

Evidence types (decision 30/11/2026, by the author, a pharmacist). "Clinical" evidence comes from
drugs already used for the disease, so citing it to explain why a drug works is circular. Only
these count as independent support: genetic association, genetic literature, animal model and
literature. "Literature" in Open Targets is automated text mining (Europe PMC), and is marked so.
Types the author chose to leave out (rna_expression, 30/11/2026) go to `excluded_evidence` and count
for nothing. Any other type is left unclassified (never guessed) and reported, so the author can decide.

Evidence level (decision 30/11/2026): each link gets one of three levels, strongest first, with no
minimum score (a score above zero only means "evidence of this type exists"):
    genetic_experimental  genetic association, genetic literature or animal model
    literature_only       only literature, shown with a note that it rests on automated text mining
    clinical_only         only clinical evidence (circular: never an explanation)
A link with none of these (only excluded or unclassified types) gets no level (None), and is not
shown in "why it works" (decision 30/11/2026).
"""

from __future__ import annotations

from bula.http import Fetcher
from bula.models import Fact

API = "https://api.platform.opentargets.org/api/v4/graphql"
PAGE_SIZE = 500

QUERY = """
query TargetDiseases($ensemblId: String!, $index: Int!, $size: Int!) {
  target(ensemblId: $ensemblId) {
    approvedSymbol
    associatedDiseases(page: {index: $index, size: $size}) {
      count
      rows {
        disease { id name obsoleteTerms dbXRefs }
        score
        datatypeScores { id score }
      }
    }
  }
}
"""

MATCH_TIERS = ("same_id", "obsolete_term", "efo_cross_reference", "mesh_cross_reference")

# Closed lists: a type that is in neither goes to `unclassified_evidence` until the author decides.
INDEPENDENT_EVIDENCE_TYPES = ("genetic_association", "genetic_literature", "animal_model", "literature")
CLINICAL_EVIDENCE_TYPES = ("clinical",)
# Left out by the author's decision (30/11/2026, "for now"): not independent, not clinical, no warning.
EXCLUDED_EVIDENCE_TYPES = ("rna_expression",)
TEXT_MINING_EVIDENCE_TYPES = ("literature",)  # Europe PMC text mining, not curated

GENETIC_EXPERIMENTAL_TYPES = ("genetic_association", "genetic_literature", "animal_model")
LITERATURE_ONLY_NOTE = "Supported only by automated text mining of the literature (Europe PMC)."


def _evidence_level(independent: list[dict], clinical: dict[str, float]) -> str | None:
    """The strongest level present; a type counts when its score is above zero (no other cutoff)."""
    present = {item["type"] for item in independent if item["score"] > 0}
    if present & set(GENETIC_EXPERIMENTAL_TYPES):
        return "genetic_experimental"
    if present & set(TEXT_MINING_EVIDENCE_TYPES):
        return "literature_only"
    if any(score > 0 for score in clinical.values()):
        return "clinical_only"
    return None


def _classify_evidence(datatype_scores: list[dict]) -> dict:
    """Split Open Targets evidence scores into independent, clinical (circular), excluded and unclassified."""
    independent, clinical, excluded, unclassified = [], {}, {}, {}
    for item in datatype_scores:
        kind, score = item["id"], item["score"]
        if kind in INDEPENDENT_EVIDENCE_TYPES:
            independent.append({
                "type": kind,
                "score": score,
                "automated_text_mining": kind in TEXT_MINING_EVIDENCE_TYPES,
            })
        elif kind in CLINICAL_EVIDENCE_TYPES:
            clinical[kind] = score
        elif kind in EXCLUDED_EVIDENCE_TYPES:
            excluded[kind] = score
        else:
            unclassified[kind] = score
    return {
        "independent_evidence": independent,
        "clinical_evidence": clinical,
        "excluded_evidence": excluded,
        "unclassified_evidence": unclassified,
        "evidence_level": (level := _evidence_level(independent, clinical)),
        "evidence_level_note": LITERATURE_ONLY_NOTE if level == "literature_only" else None,
    }


def _norm(term_id: str) -> str:
    """'EFO:0000537' and 'EFO_0000537' -> 'EFO_0000537'; 'MESH:D006973' -> 'MESH_D006973'."""
    prefix, _, local = term_id.replace(":", "_").partition("_")
    return f"{prefix.upper()}_{local}"


def _indication_key(indication: Fact) -> str:
    """The ChEMBL indication's ID in Open Targets form: 'EFO_0000537', or 'MESH_D006973' if no EFO."""
    efo = indication.data.get("efo_id")
    return _norm(efo) if efo else f"MESH_{indication.data.get('mesh_id')}"


def _all_rows(fetcher: Fetcher, ensembl_id: str) -> tuple[str, list[dict]] | None:
    """Every associated disease, page by page (AGTR1 alone has more than 1,400)."""
    rows: list[dict] = []
    symbol = None
    index = 0
    while True:
        variables = {"ensemblId": ensembl_id, "index": index, "size": PAGE_SIZE}
        data = fetcher.post_json(API, {"query": QUERY, "variables": variables})
        target = ((data or {}).get("data") or {}).get("target")
        if not target:
            return None
        symbol = target["approvedSymbol"]
        page = target["associatedDiseases"]
        rows.extend(page["rows"])
        if len(page["rows"]) < PAGE_SIZE or len(rows) >= page["count"]:
            return symbol, rows
        index += 1


def _match_tier(indication: Fact, disease: dict) -> str | None:
    efo = indication.data.get("efo_id")
    mesh = indication.data.get("mesh_id")
    xrefs = {_norm(x) for x in disease.get("dbXRefs") or []}
    if efo and _norm(efo) == disease["id"]:
        return "same_id"
    if efo and _norm(efo) in {_norm(x) for x in disease.get("obsoleteTerms") or []}:
        return "obsolete_term"
    if efo and _norm(efo).startswith("EFO_") and _norm(efo) in xrefs:
        return "efo_cross_reference"
    if mesh and f"MESH_{mesh}" in xrefs:
        return "mesh_cross_reference"
    return None


def associations_for_indications(
    fetcher: Fetcher, ensembl_id: str, indications: list[Fact]
) -> list[Fact]:
    """Target-disease evidence, only for the drug's approved indications (ChEMBL indication facts)."""
    found = _all_rows(fetcher, ensembl_id)
    if not found:
        return []
    symbol, rows = found

    facts: dict[str, Fact] = {}
    for indication in indications:
        matches = [(tier, row) for row in rows if (tier := _match_tier(indication, row["disease"]))]
        if not matches:
            continue
        best = min(MATCH_TIERS.index(tier) for tier, _ in matches)
        for tier, row in matches:
            if MATCH_TIERS.index(tier) != best:
                continue
            disease = row["disease"]
            # One fact per (disease, ChEMBL indication) pair: when two indications map to the same
            # disease, each keeps its own fact, so every citation points to exactly one link.
            fact_id = f"opentargets:{ensembl_id}:{disease['id']}:{_indication_key(indication)}"
            facts.setdefault(fact_id, Fact(
                id=fact_id,
                source="opentargets",
                kind="target_disease_evidence",
                url=f"https://platform.opentargets.org/evidence/{ensembl_id}/{disease['id']}",
                data={
                    "gene": symbol,
                    "disease": disease["name"],
                    "disease_id": disease["id"],
                    "chembl_indication": indication.data.get("term"),
                    "chembl_indication_id": indication.data.get("efo_id") or indication.data.get("mesh_id"),
                    "chembl_indication_fact_id": indication.id,
                    "matched_via": tier,
                    "overall_score": row["score"],
                    "overall_score_note": "Open Targets overall score; it includes clinical evidence, "
                                          "so it is not independent support.",
                    **_classify_evidence(row["datatypeScores"]),
                },
            ))
    return list(facts.values())
