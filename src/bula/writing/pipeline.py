"""Write and validate every section of one drug's page.

    python -m bula.collect ibuprofeno            # facts -> out/ibuprofeno.facts.json
    python -m bula.writing.pipeline ibuprofeno   # sections -> out/ibuprofeno.sections.json

Needs BULA_ANTHROPIC_API_KEY (and optionally MODEL): see make_client. Each section is written, checked
by the deterministic rules, then by the judge (the tissue section is written by code, with no model call); the output keeps accepted sentences, rejected ones with
their reasons, warnings and usage (writer + judge).
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from bula.models import DrugFacts
from bula.writing.briefs import build_brief
from bula.writing.judge import judge_section
from bula.writing.sections import SECTIONS
from bula.writing.tissue_text import tissue_section
from bula.writing.validate import drop_dependents, validate_draft
from bula.writing.writer import write_section


API_URL = "https://api.anthropic.com"
KEY_VARIABLE = "BULA_ANTHROPIC_API_KEY"


def make_client():
    """Client for the project's own Claude API key.

    In Claude Code cloud sessions ANTHROPIC_API_KEY is reserved by the session runtime (it is not passed
    to commands) and ANTHROPIC_BASE_URL points at the session's own endpoint. So the key lives in
    BULA_ANTHROPIC_API_KEY and the API address is set explicitly instead of read from the environment.
    """
    import os

    import anthropic

    key = os.environ.get(KEY_VARIABLE)
    if not key:
        raise SystemExit(f"{KEY_VARIABLE} is not set: add it to the bula-cientifica cloud environment")
    return anthropic.Anthropic(api_key=key, base_url=API_URL)


def write_drug(drug: DrugFacts, client: Any, model: str | None = None,
               only: set[str] | None = None) -> dict[str, Any]:
    """Write every section with facts, or only the section keys in `only`."""
    sections, warnings, usage_total = [], [], {"input_tokens": 0, "output_tokens": 0}
    facts = {fact.id: fact for fact in drug.facts}
    for spec in SECTIONS:
        if only is not None and spec.key not in only:
            continue
        if spec.by_code:  # no model call, no cost
            section = tissue_section(drug)
            if section is not None:
                sections.append(section)
            continue
        brief = build_brief(drug, spec)
        if brief is None:
            continue
        draft = write_section(client, brief, drug.query, model=model)
        report = validate_draft(draft, brief)
        report, judge_usage = judge_section(client, report, facts, model=model)
        report = drop_dependents(report, draft.sentences)
        warnings.extend(report.warnings)
        for key in usage_total:
            usage_total[key] += int(draft.usage.get(key) or 0) + int(judge_usage.get(key) or 0)
        sections.append({
            "key": spec.key,
            "title": spec.title_pt,
            "model": draft.model,
            "stop_reason": draft.stop_reason,
            "accepted": [asdict(s) for s in report.accepted],
            "rejected": [{"sentence": asdict(r.sentence), "reasons": r.reasons, "note": r.note}
                         for r in report.rejected],
            "usage": draft.usage,
            "judge_usage": judge_usage,
        })
    return {"drug": drug.query, "sections": sections, "warnings": warnings, "usage": usage_total}


def merge(previous: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Replace the rewritten sections in a previous result, keep the others, in section order."""
    by_key = {s["key"]: s for s in previous["sections"]}
    by_key.update({s["key"]: s for s in new["sections"]})
    order = [spec.key for spec in SECTIONS]
    sections = [by_key[key] for key in order if key in by_key]
    usage = {key: sum(int((s.get("usage") or {}).get(key) or 0) + int((s.get("judge_usage") or {}).get(key) or 0)
                      for s in sections) for key in ("input_tokens", "output_tokens")}
    kept_warnings = [w for w in previous["warnings"] if w.split(":")[0] not in {s["key"] for s in new["sections"]}]
    return {"drug": previous["drug"], "sections": sections, "warnings": kept_warnings + new["warnings"],
            "usage": usage, "rewritten": sorted({*previous.get("rewritten", []), *(s["key"] for s in new["sections"])})}


def main(argv: list[str]) -> int:
    """python -m bula.writing.pipeline <drug> [--sections key,key]  (--sections rewrites only those)."""
    if not argv or len(argv) not in (1, 3) or (len(argv) == 3 and argv[1] != "--sections"):
        print("usage: python -m bula.writing.pipeline <drug in Portuguese> [--sections como_funciona,onde_age]")
        return 2
    name = argv[0].lower()
    only = set(argv[2].split(",")) if len(argv) == 3 else None
    unknown = (only or set()) - {spec.key for spec in SECTIONS}
    if unknown:
        print(f"unknown section(s): {', '.join(sorted(unknown))}")
        return 2
    facts_file = Path("out") / f"{name}.facts.json"
    drug = DrugFacts(**json.loads(facts_file.read_text(encoding="utf-8")))
    out = Path("out") / f"{name}.sections.json"
    result = write_drug(drug, make_client(), only=only)
    run_usage = result["usage"]
    if only is not None and out.exists():
        result = merge(json.loads(out.read_text(encoding="utf-8")), result)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    result = {**result, "usage": run_usage}  # print what this run spent

    for section in result["sections"]:
        print(f"{section['title']}: {len(section['accepted'])} accepted, {len(section['rejected'])} rejected")
        for rejected in section["rejected"]:
            print(f"   x {', '.join(rejected['reasons'])}: {rejected['sentence']['text'][:90]}")
            if rejected.get("note"):
                print(f"     ({rejected['note']})")
    for warning in result["warnings"]:
        print(f"! {warning}")
    print(f"tokens: {result['usage']['input_tokens']} in, {result['usage']['output_tokens']} out")
    print(f"saved to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
