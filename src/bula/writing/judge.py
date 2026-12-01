"""Step 4 of the pipeline, judge part: does each cited fact really support its sentence?

Runs after the deterministic rules (validate.py), on the sentences they accepted. One call per section:
the judge sees the section's sentences and the facts they cite (each fact once, under an alias), never
the writer's prompt or facts no sentence cites, and judges each sentence only against its own facts.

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
    "You receive facts (JSON, often in English) under aliases, then numbered sentences with the aliases they "
    "cite. Judge each sentence only against the facts it cites, never against other facts. Decide only "
    "whether its cited facts support it:\n"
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
    """Each cited fact once (long label texts would otherwise repeat for every sentence), then the sentences."""
    alias: dict[str, str] = {}
    for sentence in report.accepted:
        for fact_id in sentence.fact_ids:
            alias.setdefault(fact_id, f"S{len(alias) + 1}")
    fact_lines = [json.dumps({"alias": a, **fact_payload(facts[fid])}, ensure_ascii=False) for fid, a in alias.items()]
    sentence_lines = [f"Sentence {n}: {s.text}\nCites: {', '.join(alias[fid] for fid in s.fact_ids)}"
                      for n, s in enumerate(report.accepted, start=1)]
    return "Facts:\n" + "\n".join(fact_lines) + "\n\nSentences:\n" + "\n\n".join(sentence_lines)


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
