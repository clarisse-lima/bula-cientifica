"""Step 4 of the pipeline, judge part: does each cited fact really support its sentence?

Runs after the deterministic rules (validate.py), on the sentences they accepted. One call per section:
the judge sees each sentence with only the facts it cites, never the writer's prompt or the other facts,
so its verdict depends on the evidence alone.

Decision (01/12/2026): only `supported` reaches the page. `partial` and `unsupported` are rejected with
the reason `unsupported` and the judge's explanation, because every claim on the page must be sourced in
full. If the judge gives no verdict for a sentence, or declines the section, the sentence is rejected too
(fail closed).
"""

from __future__ import annotations

import json
import os
from typing import Any, Literal

from pydantic import BaseModel, Field

from bula.models import Fact
from bula.writing.briefs import fact_payload
from bula.writing.validate import Rejection, ValidationReport
from bula.writing.writer import DEFAULT_MODEL, FALLBACK_BETA, MAX_TOKENS

JUDGE_EFFORT = "high"

SYSTEM = (
    "You check an educational drug leaflet written in Brazilian Portuguese against its sources.\n"
    "For each numbered sentence you receive the facts it cites (JSON, often in English). Decide only whether "
    "the cited facts support the sentence:\n"
    "- supported: every claim in the sentence is stated in, or directly follows from, the cited facts. "
    "Translation, simplification and lay wording are fine.\n"
    "- partial: some claim in the sentence is not in the cited facts.\n"
    "- unsupported: the main claim is not in the cited facts, or contradicts them.\n"
    "Judge support only, not style or tone. Give one verdict per sentence, with a one-line reason in English."
)


class SentenceVerdict(BaseModel):
    index: int = Field(description="The sentence number, as given.")
    verdict: Literal["supported", "partial", "unsupported"]
    reason: str = Field(description="One line: which claim is or is not in the cited facts.")


class Judgement(BaseModel):
    verdicts: list[SentenceVerdict]


def judge_message(report: ValidationReport, facts: dict[str, Fact]) -> str:
    blocks = []
    for n, sentence in enumerate(report.accepted, start=1):
        cited = "\n".join(json.dumps(fact_payload(facts[fid]), ensure_ascii=False) for fid in sentence.fact_ids)
        blocks.append(f"Sentence {n}: {sentence.text}\nCited facts:\n{cited}")
    return "\n\n".join(blocks)


def apply_judgement(report: ValidationReport, judgement: Judgement | None) -> ValidationReport:
    """Keep only sentences judged `supported`; everything else becomes a rejection (fail closed)."""
    verdicts = {v.index: v for v in (judgement.verdicts if judgement else [])}
    kept = []
    for n, sentence in enumerate(report.accepted, start=1):
        verdict = verdicts.get(n)
        if verdict and verdict.verdict == "supported":
            kept.append(sentence)
        else:
            note = f"{verdict.verdict}: {verdict.reason}" if verdict else "no verdict from the judge"
            report.rejected.append(Rejection(sentence, ["unsupported"], note))
    report.accepted = kept
    if judgement is None:
        report.warnings.append(f"{report.section}: the judge declined; sentences rejected unchecked")
    if report.empty:
        report.warnings.append(f"{report.section}: no sentence passed the judge; section left out")
    return report


def judge_section(client: Any, report: ValidationReport, facts: dict[str, Fact],
                  model: str | None = None) -> tuple[ValidationReport, dict[str, Any]]:
    """Returns the updated report and the judge call's token usage."""
    if report.empty:
        return report, {}
    model = model or os.environ.get("MODEL") or DEFAULT_MODEL
    response = client.beta.messages.parse(
        model=model,
        max_tokens=MAX_TOKENS,
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": judge_message(report, facts)}],
        output_format=Judgement,
        output_config={"effort": JUDGE_EFFORT},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    judgement = response.parsed_output if response.stop_reason != "refusal" else None
    usage = response.usage.model_dump() if hasattr(response.usage, "model_dump") else dict(response.usage or {})
    return apply_judgement(report, judgement), usage
