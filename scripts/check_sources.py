"""Live smoke test: does every source still answer the way the code expects?

Run it before a batch and whenever a source changes its API:
    python scripts/check_sources.py

It does not use the cache, so it really talks to each API. Exit code 1 if anything fails.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import httpx  # noqa: E402

from bula.http import HttpFetcher  # noqa: E402
from bula.sources import alphafold, chembl, hpa, openfda, opentargets, reactome  # noqa: E402

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'OK  ' if ok else 'FAIL'} {name}{' - ' + detail if detail else ''}")


def main() -> int:
    fetcher = HttpFetcher(cache_dir=tempfile.mkdtemp(prefix="bula-check-"))

    print("ChEMBL: every drug in the v1 set resolves and has a mechanism")
    drugs = json.loads((ROOT / "data" / "drugs.json").read_text(encoding="utf-8"))["drugs"]
    for drug in drugs:
        try:
            parent = chembl.resolve_parent(fetcher, drug["chembl_name"])
            count = len(chembl.mechanisms(fetcher, parent)) if parent else 0
            check(f"  {drug['pt']} ({drug['chembl_name']})", bool(parent) and count > 0,
                  f"parent {parent}, {count} mechanism(s)")
        except Exception as error:  # report and keep going
            check(f"  {drug['pt']}", False, str(error))

    print("\nOther sources (losartan / AGTR1 / P30556)")
    probes = [
        ("AlphaFold", lambda: alphafold.structure(fetcher, "P30556")),
        ("Reactome", lambda: reactome.pathways(fetcher, "P30556")),
        ("Human Protein Atlas", lambda: hpa.tissue_expression(fetcher, "AGTR1")),
        ("Human Protein Atlas consensus (all tissues)", lambda: [
            f for f in hpa.tissue_expression(fetcher, "AGTR1")
            if f.kind == "tissue_consensus" and len(f.data["ntpm_by_tissue"]) == len(hpa.TISSUES)]),
        ("openFDA label", lambda: openfda.label_sections(fetcher, "losartan")),
        ("Open Targets (POST GraphQL)", lambda: opentargets.associations_for_indications(
            fetcher, "ENSG00000144891", chembl.indications(fetcher, "CHEMBL191"))),
    ]
    for name, probe in probes:
        try:
            found = probe()
            check(f"  {name}", bool(found), f"{len(found) if isinstance(found, list) else 1} fact(s)" if found else "empty")
        except Exception as error:
            check(f"  {name}", False, str(error))

    print("\nHuman-facing links used on the pages")
    for url in ("https://www.ebi.ac.uk/chembl/explore/compound/CHEMBL191",
                "https://alphafold.ebi.ac.uk/entry/P30556"):
        try:
            status = httpx.get(url, follow_redirects=True, timeout=30).status_code
            check(f"  {url}", status == 200, f"HTTP {status}")
        except Exception as error:
            check(f"  {url}", False, str(error))

    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
