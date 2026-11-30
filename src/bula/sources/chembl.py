"""ChEMBL: molecule identity, mechanism of action (single source of truth in v1), targets, indications.

Lesson from the first data checks: ChEMBL stores a drug as a *family* of molecules
(parent + salts and other forms). The mechanism can be recorded under a child form:
- losartan: mechanism recorded under LOSARTAN POTASSIUM (CHEMBL995), parent LOSARTAN (CHEMBL191)
- dipirona: mechanism recorded under DIPYRONE (CHEMBL3989803), parent METAMIZOLE (CHEMBL461522)
So we always resolve the parent first and query by `parent_molecule_chembl_id`.
"""

from __future__ import annotations

from typing import Any

from bula.http import Fetcher
from bula.models import Fact, Target

API = "https://www.ebi.ac.uk/chembl/api/data"
HOST = "https://www.ebi.ac.uk"


def _report_card(chembl_id: str) -> str:
    return f"https://www.ebi.ac.uk/chembl/explore/compound/{chembl_id}"


def _paginate(fetcher: Fetcher, url: str, params: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """ChEMBL returns 20 records per page by default; follow `page_meta.next` until the end."""
    items: list[dict[str, Any]] = []
    data = fetcher.get_json(url, params=params)
    while data:
        items.extend(data.get(key, []))
        next_path = (data.get("page_meta") or {}).get("next")
        if not next_path:
            break
        data = fetcher.get_json(HOST + next_path)  # `next` already carries the query string
    return items


def resolve_parent(fetcher: Fetcher, chembl_name: str) -> str | None:
    """Exact preferred-name lookup, then the parent of what we found."""
    data = fetcher.get_json(
        f"{API}/molecule.json",
        params={"pref_name__iexact": chembl_name, "only": "molecule_chembl_id,pref_name,max_phase,molecule_hierarchy"},
    )
    molecules = (data or {}).get("molecules", [])
    if not molecules:
        return None
    molecule = molecules[0]
    hierarchy = molecule.get("molecule_hierarchy") or {}
    return hierarchy.get("parent_chembl_id") or molecule["molecule_chembl_id"]


def _sort_refs(refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Primary literature first: PubMed, then regulatory labels, then anything else (e.g. Wikipedia)."""
    rank = {"PubMed": 0, "DailyMed": 1, "FDA": 1}
    return sorted(refs, key=lambda ref: rank.get(ref.get("ref_type", ""), 2))


def mechanisms(fetcher: Fetcher, parent_id: str) -> list[Fact]:
    records = _paginate(
        fetcher, f"{API}/mechanism.json", {"parent_molecule_chembl_id": parent_id}, "mechanisms"
    )
    facts = []
    for record in records:
        refs = _sort_refs(record.get("mechanism_refs") or [])
        facts.append(
            Fact(
                id=f"chembl:mechanism:{record['mec_id']}",
                source="chembl",
                kind="mechanism",
                url=_report_card(parent_id),
                data={
                    "mechanism_of_action": record["mechanism_of_action"],
                    "action_type": record["action_type"],
                    "target_chembl_id": record["target_chembl_id"],
                    "recorded_under": record["molecule_chembl_id"],  # salt/form the record belongs to
                    "comment": record.get("mechanism_comment"),
                    "direct_interaction": bool(record.get("direct_interaction")),
                    "references": [
                        {"type": ref.get("ref_type"), "id": ref.get("ref_id"), "url": ref.get("ref_url")}
                        for ref in refs
                    ],
                },
            )
        )
    return facts


def indications(fetcher: Fetcher, parent_id: str) -> list[Fact]:
    """Approved indications only (max phase 4)."""
    records = _paginate(
        fetcher,
        f"{API}/drug_indication.json",
        {
            "parent_molecule_chembl_id": parent_id,
            "max_phase_for_ind": 4,
            "only": "efo_term,mesh_heading,mesh_id,efo_id,max_phase_for_ind",
        },
        "drug_indications",
    )
    facts = []
    for record in records:
        term_id = record.get("efo_id") or record.get("mesh_id")
        facts.append(
            Fact(
                id=f"chembl:indication:{parent_id}:{term_id}",
                source="chembl",
                kind="indication",
                url=_report_card(parent_id),
                data={
                    "term": record.get("efo_term") or record.get("mesh_heading"),
                    "efo_id": record.get("efo_id"),
                    "mesh_id": record.get("mesh_id"),
                    "mesh_heading": record.get("mesh_heading"),
                },
            )
        )
    return facts


def target(fetcher: Fetcher, target_id: str) -> tuple[Target, Fact] | None:
    data = fetcher.get_json(
        f"{API}/target/{target_id}.json",
        params={"only": "target_chembl_id,pref_name,target_type,organism,target_components"},
    )
    if not data:
        return None

    accessions: list[str] = []
    genes: list[str] = []
    pdb_ids: list[str] = []
    for component in data.get("target_components", []):
        if component.get("component_type") != "PROTEIN":
            continue
        if component.get("accession"):
            accessions.append(component["accession"])
        for synonym in component.get("target_component_synonyms", []):
            if synonym.get("syn_type") == "GENE_SYMBOL":
                genes.append(synonym["component_synonym"])
        for xref in component.get("target_component_xrefs", []):
            if xref.get("xref_src_db") == "PDBe" and xref["xref_id"] not in pdb_ids:
                pdb_ids.append(xref["xref_id"])

    result = Target(
        chembl_id=data["target_chembl_id"],
        name=data["pref_name"],
        target_type=data["target_type"],
        organism=data["organism"],
        uniprot_accessions=accessions,
        gene_symbols=genes,
        pdb_ids=pdb_ids,
    )
    fact = Fact(
        id=f"chembl:target:{target_id}",
        source="chembl",
        kind="target",
        url=f"https://www.ebi.ac.uk/chembl/explore/target/{target_id}",
        data=result.model_dump(),
    )
    return result, fact
