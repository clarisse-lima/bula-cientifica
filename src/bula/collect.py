"""Collect every fact about one drug, from all sources, before any text is written.

Order of the chain:
    name -> ChEMBL parent -> mechanisms -> targets -> UniProt accessions
         -> AlphaFold structure, Reactome pathways (per protein), HPA expression (per gene)
         -> Open Targets evidence linking each human target to the drug's approved indications
    parent -> approved indications
    US name -> openFDA label sections

Missing data is recorded in `warnings` instead of stopping the run: a page with a known gap
is useful; a crash on drug 11 of 20 is not.

Usage:
    python -m bula.collect losartana
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from bula.http import Fetcher, FetchError, HttpFetcher
from bula.models import DrugFacts, Fact
from bula.sources import alphafold, chembl, hpa, openfda, opentargets, reactome

DRUGS_FILE = Path(__file__).resolve().parents[2] / "data" / "drugs.json"


def load_drug(pt_name: str, drugs_file: Path = DRUGS_FILE) -> dict:
    drugs = json.loads(drugs_file.read_text(encoding="utf-8"))["drugs"]
    for drug in drugs:
        if drug["pt"] == pt_name.lower():
            return drug
    raise KeyError(f"'{pt_name}' is not in the v1 drug set ({drugs_file.name})")


def collect(drug: dict, fetcher: Fetcher, use_opentargets: bool = True) -> DrugFacts:
    result = DrugFacts(query=drug["pt"], inn=drug["chembl_name"].lower())
    facts: dict[str, Fact] = {}  # keyed by id: the same protein can be reached twice

    def add(items: list[Fact] | Fact | None) -> None:
        if items is None:
            return
        for fact in items if isinstance(items, list) else [items]:
            facts[fact.id] = fact

    def safely(label: str, call):
        """Run one source call; a failing source becomes a warning, not a crash."""
        try:
            return call()
        except FetchError as error:
            result.warnings.append(f"{label}: source unavailable ({error})")
            return None

    parent = safely("chembl molecule", lambda: chembl.resolve_parent(fetcher, drug["chembl_name"]))
    if not parent:
        result.warnings.append(f"chembl: no molecule named {drug['chembl_name']}")
        result.facts = list(facts.values())
        return result
    result.parent_chembl_id = parent

    mechanism_facts = safely("chembl mechanisms", lambda: chembl.mechanisms(fetcher, parent)) or []
    add(mechanism_facts)
    if not mechanism_facts:
        result.warnings.append("chembl: no mechanism of action recorded")

    indication_facts = safely("chembl indications", lambda: chembl.indications(fetcher, parent)) or []
    add(indication_facts)

    seen_proteins: set[str] = set()
    seen_genes: set[str] = set()
    for target_id in dict.fromkeys(f.data["target_chembl_id"] for f in mechanism_facts):
        found = safely(f"chembl target {target_id}", lambda: chembl.target(fetcher, target_id))
        if not found:
            result.warnings.append(f"chembl: target {target_id} not found")
            continue
        target, target_fact = found
        add(target_fact)
        is_human = target.organism == "Homo sapiens"

        for accession in target.uniprot_accessions:
            if accession in seen_proteins:
                continue
            seen_proteins.add(accession)
            structure = safely(f"alphafold {accession}", lambda: alphafold.structure(fetcher, accession))
            if structure:
                add(structure)
            else:
                result.warnings.append(f"alphafold: no model for {accession}")
            add(safely(
                f"reactome {accession}",
                lambda: reactome.pathways(fetcher, accession, species=9606 if is_human else None),
            ))

        if not is_human:
            result.warnings.append(f"{target_id} is a {target.organism} target: no human tissue map")
            continue
        for gene in target.gene_symbols:
            if gene in seen_genes:
                continue
            seen_genes.add(gene)
            expression = safely(f"hpa {gene}", lambda: hpa.tissue_expression(fetcher, gene))
            if expression:
                add(expression)
                if use_opentargets:
                    evidence = safely(
                        f"opentargets {gene}",
                        lambda: opentargets.associations_for_indications(
                            fetcher, expression[0].data["ensembl_id"], indication_facts
                        ),
                    ) or []
                    add(evidence)
                    for fact in evidence:
                        for kind in fact.data["unclassified_evidence"]:
                            result.warnings.append(
                                f"opentargets: evidence type '{kind}' is not classified as independent "
                                f"or clinical ({gene} - {fact.data['disease']}); ask the author"
                            )
            else:
                result.warnings.append(f"hpa: no expression data for {gene}")

    if drug.get("fda_name"):
        label_facts = safely(
            "openfda label",
            lambda: openfda.label_sections(
                fetcher, drug["fda_name"], drug.get("fda_route"), drug.get("fda_product_type")
            ),
        ) or []
        add(label_facts)
        if not label_facts:
            result.warnings.append(f"openfda: no single-ingredient label for {drug['fda_name']}")
        elif not label_facts[0].data["route_matched"]:
            result.warnings.append(
                f"openfda: no label for the main route ({drug['fda_route']}); "
                f"using a {'/'.join(label_facts[0].data['route']) or 'unknown'} label"
            )
    else:
        result.warnings.append("openfda: not approved in the US, no FDA label")

    result.facts = list(facts.values())
    return result


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m bula.collect <drug name in Portuguese>")
        return 2
    drug = load_drug(argv[0])
    result = collect(drug, HttpFetcher())

    out_dir = Path("out")
    out_dir.mkdir(exist_ok=True)
    out_file = out_dir / f"{drug['pt']}.facts.json"
    out_file.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    counts: dict[str, int] = {}
    for fact in result.facts:
        counts[fact.kind] = counts.get(fact.kind, 0) + 1
    print(f"{drug['pt']} (ChEMBL parent {result.parent_chembl_id}): {len(result.facts)} facts")
    for kind, count in sorted(counts.items()):
        print(f"  {kind}: {count}")
    for warning in result.warnings:
        print(f"  ! {warning}")
    print(f"saved to {out_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
