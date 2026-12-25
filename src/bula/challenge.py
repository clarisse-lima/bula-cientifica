"""Challenge set: how many wrong sentences does the judge catch when we know they are wrong?

    python -m bula.challenge            # every file in eval/challenge/; calls the model, needs BULA_ANTHROPIC_API_KEY
    python -m bula.challenge --dry-run  # shows the calls that would be made, no key and no cost

Real output has few unsupported sentences (4 in the first 30 reviewed), too few to measure the judge. So each
case here takes a sentence the author marked as supported and breaks it on purpose in one known way:
- inverted: the meaning is flipped;            - number: a value is changed;
- overstated: a "may" becomes a certainty;     - swapped: a drug, disease or tissue is replaced;
- invented: something the cited fact does not say is added, even if it is true;
- omission: faithful to the fact, but misleading because a caution was left out.
`omission` is reported apart: the judge is asked whether the fact supports the sentence, not what is missing.

The judge runs exactly as in the pipeline (`judge_section`, one call per section). Broken sentences sit among
the approved ones, and a call never holds two versions of the same sentence, because the contrast between them
would give the answer away.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from bula.evaluation import PRICES, wilson_interval
from bula.models import Fact
from bula.writing.judge import judge_section
from bula.writing.validate import ValidationReport
from bula.writing.writer import Sentence

ROOT = Path(__file__).resolve().parents[2]
APART = "omission"
NO_VERDICT = "no verdict from the judge"


def sample_facts(sample: dict[str, Any]) -> dict[str, Fact]:
    """The sample keeps what the judge saw of each fact; wrap it back into Fact objects."""
    return {fact_id: Fact(id=fact_id, source=payload["source"], kind=payload["kind"], url="",
                          data={k: v for k, v in payload.items() if k not in ("kind", "source")})
            for fact_id, payload in sample["facts"].items()}


def build_calls(challenge: dict[str, Any], sample: dict[str, Any],
                labels: dict[str, dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    """(section, items) per judge call. Each approved sentence appears either as it is or in one broken version.

    A section gets one call more than the highest number of broken versions of one sentence, so every
    approved sentence is also judged unbroken at least once.
    """
    versions = defaultdict(list)
    for case in challenge["cases"]:
        versions[case["base"]].append(case)
    by_section = defaultdict(list)
    for item in sample["items"]:
        if labels.get(item["id"], {}).get("verdict") == "supported":
            by_section[item["section"]].append(item)
    unknown = set(versions) - {item["id"] for items in by_section.values() for item in items}
    if unknown:
        raise ValueError(f"cases built on sentences the author did not mark as supported: {sorted(unknown)}")

    calls = []
    for section, items in by_section.items():
        most = max(len(versions[item["id"]]) for item in items)
        if not most:
            continue  # nothing broken in this section
        rounds = most + 1
        for n in range(rounds):
            call = []
            for position, item in enumerate(items):
                slot = (n + position) % rounds  # shifted per sentence, so broken ones spread over the calls
                broken = versions[item["id"]]
                case = broken[slot] if slot < len(broken) else None
                call.append({"id": case["id"] if case else item["id"], "type": case["type"] if case else "approved",
                             "text": case["text"] if case else item["text"], "fact_ids": item["fact_ids"]})
            calls.append((section, call))
    return calls


def run(client: Any, calls: list[tuple[str, list[dict[str, Any]]]], facts: dict[str, Fact],
        model: str | None = None) -> dict[str, Any]:
    """Judge every call. `removed` is None when the judge gave no verdict (that measures nothing)."""
    results, usage_total = [], {"input_tokens": 0, "output_tokens": 0}
    for section, items in calls:
        sentences = [Sentence(item["text"], item["fact_ids"]) for item in items]
        report, usage = judge_section(client, ValidationReport(section, accepted=list(sentences)), facts, model=model)
        notes = {id(r.sentence): r.note for r in report.rejected}
        for item, sentence in zip(items, sentences):
            note = notes.get(id(sentence))
            removed = None if note == NO_VERDICT else note is not None
            results.append({"id": item["id"], "type": item["type"], "removed": removed, "note": note})
        for key in usage_total:
            usage_total[key] += int(usage.get(key) or 0)
    return {"results": results, "usage": usage_total}


def score(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Catch rate over all broken sentences and per type, and how many approved sentences the judge removed."""
    judged = [r for r in results if r["removed"] is not None]

    def catch(rows: list[dict[str, Any]]) -> dict[str, Any]:
        caught = sum(r["removed"] for r in rows)
        return {"caught": caught, "total": len(rows), "rate": round(caught / len(rows), 3) if rows else None,
                "ci95": wilson_interval(caught, len(rows)), "missed": [r["id"] for r in rows if not r["removed"]]}

    broken = [r for r in judged if r["type"] not in ("approved", APART)]
    approved = {r["id"] for r in judged if r["type"] == "approved"}
    removed = {r["id"] for r in judged if r["type"] == "approved" and r["removed"]}
    types = list(dict.fromkeys(r["type"] for r in broken))
    return {"catch": catch(broken),
            "by_type": {t: catch([r for r in broken if r["type"] == t]) for t in types},
            APART: catch([r for r in judged if r["type"] == APART]),
            # An approved sentence is judged in several calls; it counts once, as removed if any call removed it.
            "approved_removed": {"removed": len(removed), "total": len(approved), "ids": sorted(removed)},
            "no_verdict": len(results) - len(judged)}


def markdown(scored: dict[str, Any]) -> str:
    lines = ["| Kind of error | Caught | Rate (95% CI) |", "|-|-|-|"]
    for name, row in [*scored["by_type"].items(), ("**all**", scored["catch"]),
                      (f"{APART} (apart)", scored[APART])]:
        if row["total"]:
            low, high = row["ci95"]
            lines.append(f"| {name} | {row['caught']} of {row['total']} | {row['rate']:.0%} ({low:.0%}–{high:.0%}) |")
    good = scored["approved_removed"]
    lines.append(f"\nApproved sentences removed: {good['removed']} of {good['total']}. "
                 f"No verdict: {scored['no_verdict']}.")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if argv not in ([], ["--dry-run"]):
        print("usage: python -m bula.challenge [--dry-run]")
        return 2
    client = None
    for path in sorted((ROOT / "eval" / "challenge").glob("*.json")):
        challenge = json.loads(path.read_text(encoding="utf-8"))
        name = challenge["sample"]
        sample = json.loads((ROOT / "eval" / "samples" / f"{name}.json").read_text(encoding="utf-8"))
        labels = json.loads((ROOT / "eval" / "gold" / f"{name}.labels.json").read_text(encoding="utf-8"))
        calls = build_calls(challenge, sample, labels)
        print(f"{path.stem}: {len(challenge['cases'])} broken sentences, {len(calls)} judge calls")
        if not challenge["reviewed_by_author"]:
            print("! the author has not reviewed these cases yet: treat the numbers as provisional")
        if argv:
            for section, items in calls:
                print(f"  {section}: {', '.join(item['id'].split(':')[-1] for item in items)}")
            continue
        if client is None:
            import os

            from bula.writing.pipeline import make_client
            from bula.writing.writer import DEFAULT_MODEL
            client, model = make_client(), os.environ.get("MODEL") or DEFAULT_MODEL
        outcome = run(client, calls, sample_facts(sample), model=model)
        scored = score(outcome["results"])
        price, usage = PRICES.get(model), outcome["usage"]
        usd = round((usage["input_tokens"] * price[0] + usage["output_tokens"] * price[1]) / 1e6, 2) if price else None
        out = ROOT / "eval" / "results" / f"{path.stem}.{model}.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps({"challenge": path.stem, "model": model, "usage": usage, "usd": usd,
                                   "reviewed_by_author": challenge["reviewed_by_author"], "score": scored,
                                   "results": outcome["results"]}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{markdown(scored)}\nmodel {model}, US$ {usd}, saved to {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
