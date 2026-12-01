"""Build the input of one section: its facts, under short aliases (F1, F2, ...).

The model sees aliases instead of long fact IDs (e.g. opentargets:ENSG00000144891:MONDO_0005044:EFO_0000537):
fewer tokens, fewer copying mistakes, and an alias that is not in the map is an invalid citation by
construction. `alias_to_id` turns the model's citations back into real fact IDs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from bula.models import DrugFacts, Fact
from bula.writing.sections import SectionSpec

# Fields the model needs, per kind; everything else (scores, raw ids) stays out of the prompt.
KEEP = {
    "target_disease_evidence": ("gene", "chembl_indication", "disease", "evidence_level", "evidence_level_note"),
    "tissue_consensus": ("gene", "detected_tissues", "hpa_detection_cutoff_ntpm", "note"),
    "target": ("chembl_id", "name", "target_type", "organism", "gene_symbols"),
    "mechanism": ("mechanism_of_action", "action_type", "target_chembl_id", "comments"),
    "indication": ("term", "mesh_heading"),
}


@dataclass
class Brief:
    section: SectionSpec
    facts: list[Fact]
    alias_to_id: dict[str, str] = field(default_factory=dict)

    def prompt_facts(self) -> str:
        """One JSON object per line: alias, kind, source and the fields the model needs."""
        id_to_alias = {fact_id: alias for alias, fact_id in self.alias_to_id.items()}
        return "\n".join(json.dumps({"alias": id_to_alias[fact.id], **fact_payload(fact)}, ensure_ascii=False)
                         for fact in self.facts)


def fact_payload(fact: Fact) -> dict:
    """What a model sees of one fact: kind, source and the fields that carry its content.

    Shared by the writer and the judge, so both read the same thing."""
    data = fact.data
    if fact.kind in KEEP:
        data = {key: data[key] for key in KEEP[fact.kind] if data.get(key) not in (None, [], "")}
    elif fact.kind.startswith("label_"):
        data = {"section": data["section"], "text": data["text"]}
    return {"kind": fact.kind, "source": fact.source, **data}


# Evidence levels the writer may see. Links without a level never appear in "why it works"
# (decision 30/11/2026); clinical_only links are not sent either, so the writer cannot present
# circular evidence as an explanation (decision 01/12/2026).
WRITABLE_EVIDENCE_LEVELS = ("genetic_experimental", "literature_only")


def _usable(fact: Fact) -> bool:
    return fact.kind != "target_disease_evidence" or fact.data.get("evidence_level") in WRITABLE_EVIDENCE_LEVELS


def build_brief(drug: DrugFacts, section: SectionSpec) -> Brief | None:
    """The facts one section may use, in collection order. None when the section has nothing to say,
    or when code writes it (no model ever sees its facts)."""
    if section.by_code:
        return None
    present = {fact.kind for fact in drug.facts}
    replaced = {kind for kind, replacements in section.fallbacks if present & set(replacements)}
    facts = [fact for fact in drug.facts
             if fact.kind in section.kinds and fact.kind not in replaced and _usable(fact)]
    if not facts:
        return None
    return Brief(section, facts, {f"F{n}": fact.id for n, fact in enumerate(facts, start=1)})
