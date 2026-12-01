"""Step 4 of the pipeline, deterministic part: decide sentence by sentence what reaches the page.

A sentence is rejected when:
- it cites no fact (`no_citation`);
- it cites an alias the brief does not contain (`unknown_citation`);
- it cites a fact that is not part of its section's brief (`fact_not_in_section`);
- it states a dose or how to take the medicine (`dose`): this project never gives doses.

Rejection is per sentence (decision 01/12/2026): good sentences stay, every rejected one is reported
with its reasons. Whether a cited fact really supports the sentence needs a judge model (next piece).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from bula.writing.briefs import Brief
from bula.writing.writer import SectionDraft, Sentence

# Amounts with a unit, counts of a dosage form and dosing schedules. Percentages, nTPM values, half-lives
# and receptor names are not doses and do not match.
_NUMBER = r"\d+(?:[.,]\d+)*"
_COUNT = rf"(?:{_NUMBER}|uma?|dois|duas|três|quatro|cinco|mei[oa])"
_FORMS = (r"comprimidos?|c[áa]psulas?|dr[áa]geas?|gotas?|sach[êe]s?|ampolas?|jatos?|inala[çc][õo]es|inala[çc][ãa]o"
          r"|puffs?|borrifadas?|colher(?:es)?|doses?|aplica[çc][õo]es|aplica[çc][ãa]o|supposit[óo]rios?|adesivos?")
DOSE_PATTERNS = (
    # amount + unit: "400 mg", "0,5 mL", "10 mg/kg", "5.000 UI"
    re.compile(rf"\b{_NUMBER}\s*(?:mg|g|mcg|µg|μg|ml|mL|l|L|UI|IU|unidades)(?:\s*/\s*(?:kg|dia|m2|m²))?\b", re.I),
    # count + dosage form: "2 comprimidos", "20 gotas", "uma cápsula", "dois jatos"
    re.compile(rf"\b{_COUNT}\s+(?:{_FORMS})\b", re.I),
    # schedules: "3 vezes ao dia", "a cada 8 horas" / "a cada 8 h", "de 12 em 12 horas"
    re.compile(r"\b(?:\d+|uma|duas|três|quatro)\s+vez(?:es)?\s+(?:ao|por)\s+dia\b", re.I),
    re.compile(r"\ba\s+cada\s+\d+\s*(?:horas?|h)\b", re.I),
    re.compile(r"\bde\s+\d+\s+em\s+\d+\s*(?:horas?|h)\b", re.I),
)


@dataclass
class Rejection:
    sentence: Sentence
    reasons: list[str]
    note: str | None = None  # the judge's explanation, for `unsupported`


@dataclass
class ValidationReport:
    section: str
    accepted: list[Sentence] = field(default_factory=list)
    rejected: list[Rejection] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not self.accepted


def mentions_dose(text: str) -> bool:
    return any(pattern.search(text) for pattern in DOSE_PATTERNS)


def check_sentence(sentence: Sentence, allowed_ids: set[str]) -> list[str]:
    reasons = []
    if not sentence.fact_ids and not sentence.unknown_citations:
        reasons.append("no_citation")
    if sentence.unknown_citations:
        reasons.append("unknown_citation")
    if any(fact_id not in allowed_ids for fact_id in sentence.fact_ids):
        reasons.append("fact_not_in_section")
    if mentions_dose(sentence.text):
        reasons.append("dose")
    return reasons


def validate_draft(draft: SectionDraft, brief: Brief) -> ValidationReport:
    report = ValidationReport(draft.section)
    if draft.refused:
        report.warnings.append(f"{draft.section}: the model declined to write this section")
        return report
    allowed = set(brief.alias_to_id.values())
    for sentence in draft.sentences:
        reasons = check_sentence(sentence, allowed)
        if reasons:
            report.rejected.append(Rejection(sentence, reasons))
        else:
            report.accepted.append(sentence)
    if report.empty:
        report.warnings.append(f"{draft.section}: no sentence passed validation; section left out")
    return report
