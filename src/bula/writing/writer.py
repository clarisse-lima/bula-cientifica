"""Write one section of the page with Claude, from its brief only.

The model returns structured output: a list of sentences, each with the aliases of the facts it
rests on. Aliases are mapped back to real fact IDs here; an alias the brief does not contain is
kept apart as an unknown citation, for the validation step (step 4) to reject.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from bula.writing.briefs import Brief
from bula.writing.sections import GLOBAL_RULES

DEFAULT_MODEL = "claude-opus-5-5"
EFFORT = "high"  # writing grounded medical text: quality over cost
MAX_TOKENS = 16000
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SYSTEM = (
    "You write sections of an educational drug leaflet in Brazilian Portuguese.\n"
    "You receive facts, one JSON object per line, each with an alias (F1, F2, ...). Rules:\n"
    + "\n".join(f"- {rule}" for rule in GLOBAL_RULES)
    + "\n- Cite facts only by their alias, in the `cites` list of each sentence; never write aliases in the text."
)


class WrittenSentence(BaseModel):
    text: str = Field(description="One sentence in Brazilian Portuguese.")
    cites: list[str] = Field(description="Aliases of the facts that support this sentence, e.g. ['F1', 'F3'].")


class WrittenSection(BaseModel):
    sentences: list[WrittenSentence]


@dataclass
class Sentence:
    text: str
    fact_ids: list[str]  # real fact IDs, mapped from the aliases the model cited
    unknown_citations: list[str] = field(default_factory=list)  # aliases not in the brief


@dataclass
class SectionDraft:
    section: str
    model: str
    sentences: list[Sentence]
    stop_reason: str | None
    usage: dict[str, Any] = field(default_factory=dict)

    @property
    def refused(self) -> bool:
        return self.stop_reason == "refusal"


def user_message(brief: Brief, drug_name: str) -> str:
    rules = "\n".join(f"- {rule}" for rule in brief.section.rules) or "- (none)"
    return (
        f"Drug: {drug_name}\n"
        f"Section: {brief.section.title_pt}\n"
        f"Section rules:\n{rules}\n\n"
        f"Facts:\n{brief.prompt_facts()}"
    )


def to_draft(brief: Brief, written: WrittenSection | None, model: str, stop_reason: str | None,
             usage: dict[str, Any]) -> SectionDraft:
    sentences = []
    for sentence in (written.sentences if written else []):
        known = [alias for alias in sentence.cites if alias in brief.alias_to_id]
        unknown = [alias for alias in sentence.cites if alias not in brief.alias_to_id]
        sentences.append(Sentence(sentence.text, [brief.alias_to_id[a] for a in known], unknown))
    return SectionDraft(brief.section.key, model, sentences, stop_reason, usage)


def write_section(client: Any, brief: Brief, drug_name: str, model: str | None = None) -> SectionDraft:
    """One request per section. `client` is an anthropic.Anthropic (or a fake in tests)."""
    model = model or os.environ.get("MODEL") or DEFAULT_MODEL
    response = client.beta.messages.parse(
        model=model,
        max_tokens=MAX_TOKENS,
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user_message(brief, drug_name)}],
        output_format=WrittenSection,
        output_config={"effort": EFFORT},
        # If a safety classifier declines, the API reruns the request on a fallback model.
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    written = response.parsed_output if response.stop_reason != "refusal" else None
    usage = response.usage.model_dump() if hasattr(response.usage, "model_dump") else dict(response.usage or {})
    return to_draft(brief, written, response.model, response.stop_reason, usage)
