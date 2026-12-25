"""Collect, write and validate several drugs in one run, stopping at a spending limit.

    python -m bula.batch                          # every drug in data/drugs.json without a page in site/
    python -m bula.batch enalapril metformina     # only these
    python -m bula.batch --max-usd 5              # stop before the next drug once US$ 5 are spent

Needs BULA_ANTHROPIC_API_KEY. It runs in GitHub Actions (.github/workflows/write-pages.yml), because Claude Code
cloud sessions refuse Claude API keys of another organization. Results stay in out/, one pair of files per drug.
A drug that fails is reported and does not stop the others; its spending up to the failure is not known, so
the limit is a guard, not an invoice.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from bula.collect import DRUGS_FILE, collect, load_drug
from bula.evaluation import PRICES
from bula.http import Fetcher, HttpFetcher
from bula.writing.pipeline import make_client, write_drug

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MAX_USD = 8.0


def missing_drugs(site: Path = ROOT / "site") -> list[str]:
    drugs = json.loads(DRUGS_FILE.read_text(encoding="utf-8"))["drugs"]
    return [d["pt"] for d in drugs if not (site / d["pt"] / "index.html").exists()]


def spent(result: dict[str, Any]) -> float:
    """US$ of one drug. A model without a known price counts as the most expensive one we know."""
    models = {s["model"] for s in result["sections"] if not s["model"].startswith("code")}
    dearest = max(PRICES.values())
    price = max((PRICES.get(m, dearest) for m in models), default=dearest)
    usage = result["usage"]
    return (usage["input_tokens"] * price[0] + usage["output_tokens"] * price[1]) / 1e6


def run(names: list[str], client: Any, fetcher: Fetcher, out: Path, max_usd: float) -> dict[str, Any]:
    out.mkdir(exist_ok=True)
    total, done, failed = 0.0, [], []
    for position, name in enumerate(names):
        if total >= max_usd:
            left = names[position:]
            print(f"! limit of US$ {max_usd:.2f} reached; not written: {', '.join(left)}")
            return {"usd": total, "done": done, "failed": failed, "left": left}
        try:
            facts = collect(load_drug(name), fetcher)
            (out / f"{name}.facts.json").write_text(facts.model_dump_json(indent=2), encoding="utf-8")
            result = write_drug(facts, client)
        except Exception as error:  # one bad drug must not lose the ones already paid for
            print(f"! {name} failed: {type(error).__name__}: {error}")
            failed.append(name)
            continue
        (out / f"{name}.sections.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        usd = spent(result)
        total += usd
        done.append(name)
        accepted = sum(len(s["accepted"]) for s in result["sections"])
        rejected = sum(len(s["rejected"]) for s in result["sections"])
        print(f"{name}: {accepted} accepted, {rejected} rejected, US$ {usd:.2f} (total US$ {total:.2f})", flush=True)
        for warning in [*facts.warnings, *result["warnings"]]:
            print(f"  ! {warning}")
    return {"usd": total, "done": done, "failed": failed, "left": []}


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect, write and validate several drugs.")
    parser.add_argument("drugs", nargs="*", help="Portuguese names; default: every drug without a page")
    parser.add_argument("--max-usd", type=float, default=DEFAULT_MAX_USD)
    args = parser.parse_args()
    names = [n.lower() for n in args.drugs] or missing_drugs()
    for name in names:
        load_drug(name)  # an unknown name stops here, before anything is spent
    print(f"{len(names)} drug(s): {', '.join(names)}")
    summary = run(names, make_client(), HttpFetcher(), ROOT / "out", args.max_usd)
    return 1 if summary["failed"] or summary["left"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
