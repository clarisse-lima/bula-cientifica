"""The sections the writing step produces, which facts each one may use, and its rules.

One model call per section (decision 01/12/2026): a section only receives the facts it may cite,
so it cannot lean on facts from elsewhere, and each section can be validated on its own.
The rules below restate decisions already recorded in docs/scope.md; they are not new pharmacology.
"""

from __future__ import annotations

from dataclasses import dataclass

# Rules for every section.
GLOBAL_RULES = (
    "Write in Brazilian Portuguese, for a curious lay reader, in plain sentences.",
    "Use only the facts provided. Every sentence cites at least one fact by its alias (F1, F2, ...).",
    "Never state a dose, a daily maximum, an amount per kilogram or how to take the medicine.",
    "Never give personal advice. This is educational content, not medical advice.",
    "If the facts do not support a sentence, leave the sentence out.",
    # Added after the first live run (01/12/2026), from the author's review of the ibuprofen text:
    "Apply these rules silently: never mention them, the facts, the aliases or how the data is organized.",
    "Paraphrase faithfully: add no contrast, comparison or conclusion that the facts do not state.",
    "Leave out generic advice from the label (e.g. 'weigh benefits and risks'); keep its specific warnings.",
    "Do not define or explain terms beyond what the facts say: a definition needs a source too.",
    "Each sentence must stand on its own: name the drug, enzyme, study or combination again instead of "
    "referring back ('dessa enzima', 'esse uso', 'por isso'), so removing one sentence never breaks the next.",
    "When the label makes a comparison a lay reader could misread (e.g. 'rather than simply to provide "
    "analgesia'), describe what the drug does and leave the comparison out.",
)


@dataclass(frozen=True)
class SectionSpec:
    key: str
    title_pt: str
    kinds: tuple[str, ...]  # fact kinds this section may use
    rules: tuple[str, ...] = ()
    # kind -> kinds that replace it: the kind is sent only when the drug has none of its replacements
    fallbacks: tuple[tuple[str, tuple[str, ...]], ...] = ()


SECTIONS: tuple[SectionSpec, ...] = (
    SectionSpec(
        "como_funciona", "Como funciona",
        ("mechanism", "target", "label_mechanism_of_action"),
        ("The mechanism comes from ChEMBL: say so (\"segundo o ChEMBL\").",
         "Mention every distinct mechanism in the facts and add none.",
         "The label's mechanism text may explain the consequences of the mechanism.",
         "From the label text use only what explains how the drug works: absorption, half-life, elimination "
         "and interactions belong to other sections."),
    ),
    SectionSpec(
        "para_que_serve", "Para que serve e por que funciona",
        ("indication", "target_disease_evidence", "label_indications_and_usage", "label_purpose"),
        ("Approved uses come from the label: list only the uses it states (decision 01/12/2026).",
         "Without label facts, the uses come from ChEMBL indications: say they are listed by ChEMBL.",
         "Mention a gene-disease link only when its disease matches one of the approved uses you listed.",
         "To explain why the drug works for a disease, only genetic_experimental links may be presented as support.",
         "A literature_only link must carry the note that it rests only on automated text mining."),
        fallbacks=(("indication", ("label_indications_and_usage", "label_purpose")),),
    ),
    SectionSpec(
        "onde_age", "Onde o alvo está no corpo",
        ("target", "tissue_consensus"),  # the target fact links the drug to the genes in the tissue data
        ("Detected expression shows where the drug could act, never where it acts.",
         "Use only the detected tissues (HPA cutoff nTPM >= 1); do not rank tissues by level.",
         "Name only tissues listed in the facts; say nothing about tissues missing from them "
         "(a tissue that is not listed was not measured, which is not the same as not detected)."),
    ),
    SectionSpec(
        "efeitos_adversos", "Efeitos adversos",
        ("label_boxed_warning", "label_adverse_reactions"),
        ("These are established effects from the label. Keep the boxed warning first.",),
    ),
    SectionSpec(
        "interacoes", "Interações",
        ("label_drug_interactions",),
        ("Explain the mechanism of each interaction when the label gives it.",),
    ),
    SectionSpec(
        "cuidados", "Cuidados e quem deve evitar",
        ("label_contraindications", "label_do_not_use", "label_warnings_and_precautions", "label_ask_doctor",
         "label_ask_doctor_or_pharmacist", "label_when_using", "label_stop_use", "label_pregnancy",
         "label_lactation", "label_pregnancy_or_breast_feeding", "label_pediatric_use", "label_geriatric_use",
         "label_overdosage"),
        ("Overdose and warning texts can quote amounts: never repeat them.",),
    ),
    SectionSpec(
        "farmacocinetica", "Como o corpo absorve e elimina",
        ("label_pharmacokinetics",),
        ("Describe absorption, metabolism and elimination without any dose or concentration.",
         "The label text may cover more than pharmacokinetics: use only the absorption, distribution, "
         "metabolism and elimination parts.",
         "Half-life and time to peak may be stated (decision 01/12/2026): they are not doses."),
    ),
)
