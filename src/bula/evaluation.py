"""Evaluation, automatic part: measures computed from saved outputs, with no model call (no cost).

    python -m bula.evaluation            # every drug with out/<drug>.sections.json

What is measured and why (decision 01/12/2026):
- rejection rate by reason: how often the writer breaks a rule, and which one;
- mechanism coverage: every distinct ChEMBL mechanism must be cited in "Como funciona" (ChEMBL is the
  single source of truth for mechanism: none dropped);
- tissue claims: the tissue section must never say the drug acts somewhere, and must not name a tissue
  where no target gene is detected;
- doses: accepted sentences with a dose (must be 0: the validation should have removed them);
- cost: tokens and US$ per page.
Sections written by code (the tissue section) are checked by the tissue measures too, but they are left out
of the rejection rate, which measures the writer model.
How often the judge is right needs the author's review of a sample (next piece), not this module.
"""

from __future__ import annotations

import json
import math
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

from bula.writing.validate import mentions_dose

ROOT = Path(__file__).resolve().parents[2]
TISSUE_PT = json.loads((ROOT / "prototype" / "terms_pt.json").read_text(encoding="utf-8"))["tissues"]

# US$ per million tokens (input, output), from Anthropic's price list on 01/12/2026.
PRICES = {"claude-opus-5-5": (4.0, 20.0)}

# "age no fígado", "atua nos rins", "agindo em": an action claim about a tissue.
ACTION_CLAIM = re.compile(r"\b(?:age|agem|atua|atuam|agindo|atuando)\s+(?:n[oa]s?|em)\b", re.I)


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def _plural(word: str) -> str:
    for singular, plural in (("ao", "oes"), ("al", "ais"), ("el", "eis"), ("ar", "ares"), ("or", "ores"), ("m", "ns")):
        if word.endswith(singular):
            return word[: -len(singular)] + plural
    return word if word.endswith("s") else word + "s"


def _forms(name_pt: str) -> set[str]:
    """Singular and plural forms of a Portuguese tissue name, without accents ("glândula salivar" also matches
    "glândulas salivares"). Short linking words ("do", "da") stay as they are."""
    words = _plain(name_pt).split()
    singular = " ".join(words)
    plural = " ".join(w if len(w) <= 2 else _plural(w) for w in words)
    return {singular, plural}


def tissues_mentioned(text: str) -> set[str]:
    """HPA tissue names (English keys) mentioned in a Portuguese sentence."""
    plain = _plain(text)
    return {tissue for tissue, name in TISSUE_PT.items()
            if any(re.search(rf"\b{re.escape(form)}\b", plain) for form in _forms(name))}


def evaluate_drug(facts: dict[str, Any], sections: dict[str, Any]) -> dict[str, Any]:
    by_key = {s["key"]: s for s in sections["sections"]}
    by_model = [sec for sec in sections["sections"] if not sec["model"].startswith("code")]
    accepted = [s for sec in by_model for s in sec["accepted"]]
    rejected = [r for sec in by_model for r in sec["rejected"]]
    every_accepted = [s for sec in sections["sections"] for s in sec["accepted"]]
    reasons = Counter(reason for r in rejected for reason in r["reasons"])

    mechanisms = [f["id"] for f in facts["facts"] if f["kind"] == "mechanism"]
    cited_how = {fid for s in by_key.get("como_funciona", {}).get("accepted", []) for fid in s["fact_ids"]}
    missing_mechanisms = [m for m in mechanisms if m not in cited_how]

    detected = {t for f in facts["facts"] if f["kind"] == "tissue_consensus" for t in f["data"]["detected_tissues"]}
    tissue_sentences = by_key.get("onde_age", {}).get("accepted", [])
    action_claims = [s["text"] for s in tissue_sentences if ACTION_CLAIM.search(s["text"])]
    not_detected = sorted({t for s in tissue_sentences for t in tissues_mentioned(s["text"]) if t not in detected})

    usage = sections["usage"]
    models = {sec["model"] for sec in by_model}
    price = PRICES.get(next(iter(models)), None) if len(models) == 1 else None
    cost = (usage["input_tokens"] * price[0] + usage["output_tokens"] * price[1]) / 1e6 if price else None

    total = len(accepted) + len(rejected)
    return {
        "drug": sections["drug"],
        "sentences": {"written": total, "accepted": len(accepted), "rejected": len(rejected),
                      "rejection_rate": round(len(rejected) / total, 3) if total else None,
                      "rejected_by_reason": dict(reasons)},
        "mechanism_coverage": {"mechanisms": len(mechanisms), "missing": missing_mechanisms},
        "tissue_claims": {"action_claims": action_claims, "tissues_not_detected": not_detected},
        "doses_in_accepted": [s["text"] for s in every_accepted if mentions_dose(s["text"])],
        "cost": {"models": sorted(models), "input_tokens": usage["input_tokens"],
                 "output_tokens": usage["output_tokens"], "usd": round(cost, 2) if cost is not None else None},
    }


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% confidence interval for a proportion. Unlike the textbook formula, it stays honest with few cases."""
    if not total:
        return None
    p = successes / total
    center = p + z * z / (2 * total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return round((center - margin) / scale, 3), round((center + margin) / scale, 3)


def judge_agreement(sample: dict[str, Any], labels: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compare the judge with the author on a reviewed sample (eval/samples + eval/gold).

    Only "supported" reaches the page, so verdicts are compared as supported / not supported:
    - judge_missed: the judge let through a sentence the author says is not supported (the dangerous error);
    - judge_too_strict: the judge removed a sentence the author says is supported (lost text, not wrong text).

    Agreement alone flatters the judge: most sentences are good, so a judge that approved everything would still
    agree most of the time (`agreement_if_all_approved`). `catch_rate` is the number that matters: of the
    sentences the author says are not supported, how many the judge removed.
    """
    rows = [(item, labels[item["id"]]) for item in sample["items"] if item["id"] in labels]
    missed = [item["text"] for item, label in rows
              if item["judge"]["verdict"] == "supported" and label["verdict"] != "supported"]
    strict = [item["text"] for item, label in rows
              if item["judge"]["verdict"] != "supported" and label["verdict"] == "supported"]
    reviewed = len(rows)
    agreed = reviewed - len(missed) - len(strict)
    bad = sum(label["verdict"] != "supported" for _, label in rows)
    caught = bad - len(missed)
    return {"drug": sample["drug"], "sample_size": len(sample["items"]), "reviewed": reviewed,
            "agreement": round(agreed / reviewed, 3) if reviewed else None,
            "agreement_ci95": wilson_interval(agreed, reviewed),
            "agreement_if_all_approved": round((reviewed - bad) / reviewed, 3) if reviewed else None,
            "unsupported": bad, "caught": caught, "catch_rate": round(caught / bad, 3) if bad else None,
            "catch_rate_ci95": wilson_interval(caught, bad),
            "judge_missed": missed, "judge_too_strict": strict}


def markdown(results: list[dict[str, Any]]) -> str:
    lines = ["| Drug | Sentences | Rejected | By reason | Mechanisms cited | Tissue problems | Doses | US$ |",
             "|-|-|-|-|-|-|-|-|"]
    for r in results:
        s, m, t = r["sentences"], r["mechanism_coverage"], r["tissue_claims"]
        reasons = ", ".join(f"{k} {v}" for k, v in sorted(s["rejected_by_reason"].items())) or "-"
        problems = len(t["action_claims"]) + len(t["tissues_not_detected"])
        lines.append(f"| {r['drug']} | {s['written']} | {s['rejected']} ({s['rejection_rate']:.0%}) | {reasons} | "
                     f"{m['mechanisms'] - len(m['missing'])}/{m['mechanisms']} | {problems} | "
                     f"{len(r['doses_in_accepted'])} | {r['cost']['usd']} |")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    out = ROOT / "out"
    results = []
    for sections_file in sorted(out.glob("*.sections.json")):
        drug = sections_file.name.removesuffix(".sections.json")
        facts = json.loads((out / f"{drug}.facts.json").read_text(encoding="utf-8"))
        results.append(evaluate_drug(facts, json.loads(sections_file.read_text(encoding="utf-8"))))
    (out / "eval").mkdir(exist_ok=True)
    (out / "eval" / "automatic.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(markdown(results))
    for sample_file in sorted((ROOT / "eval" / "samples").glob("*.json")):
        labels_file = ROOT / "eval" / "gold" / sample_file.name.replace(".json", ".labels.json")
        if labels_file.exists():
            sample = json.loads(sample_file.read_text(encoding="utf-8"))
            agreement = judge_agreement(sample, json.loads(labels_file.read_text(encoding="utf-8")))
            print(f"\njudge vs author ({sample_file.stem}): {agreement['reviewed']}/{agreement['sample_size']} reviewed, "
                  f"agreement {agreement['agreement']:.0%}, missed {len(agreement['judge_missed'])}, "
                  f"too strict {len(agreement['judge_too_strict'])}")
            if agreement["unsupported"]:
                low, high = agreement["catch_rate_ci95"]
                print(f"unsupported sentences caught: {agreement['caught']}/{agreement['unsupported']} "
                      f"(95% CI {low:.0%}-{high:.0%}); approving everything would agree "
                      f"{agreement['agreement_if_all_approved']:.0%}")
            for text in agreement["judge_missed"]:
                print(f"! judge missed: {text}")
    for r in results:
        for label, items in (("mechanism not cited", r["mechanism_coverage"]["missing"]),
                             ("action claim", r["tissue_claims"]["action_claims"]),
                             ("tissue not detected", r["tissue_claims"]["tissues_not_detected"]),
                             ("dose", r["doses_in_accepted"])):
            for item in items:
                print(f"! {r['drug']}: {label}: {item}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
