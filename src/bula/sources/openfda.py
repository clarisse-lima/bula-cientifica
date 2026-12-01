"""openFDA drug labels: every leaflet section except dosing (indications, warnings, adverse reactions,
interactions, pregnancy and lactation, use in children and older adults, pharmacokinetics, overdose).

There are many labels per drug (161 for losartan potassium: one per generic manufacturer).
Selection rule: single-ingredient prescription labels (or over-the-counter ones when the drug sets
`fda_product_type`, as paracetamol does) for the drug's main route, preferring the
current label format (it has a mechanism section), then the most recent; older-format labels are
accepted when no current one exists (oral ibuprofen: all 91 are older format).
Main route (decision 01/12/2026): `fda_route` in data/drugs.json, oral for most, inhalation for
salbutamol. Without it ibuprofen got the intravenous label (Caldolor). If no label exists for the
main route, any route is used and the facts say so (`route_matched: false`).
Drugs not approved in the US (dipirona) have no label: the page must work without this source.
"""

from __future__ import annotations

import re

from bula.http import Fetcher
from bula.models import Fact

API = "https://api.fda.gov/drug/label.json"

# Section kept -> label fields to read it from. The first field is the current (PLR) label format;
# the others are older formats, joined in order when the first is missing.
# Never read: dosage_and_administration, dosage_forms_and_strengths (no doses in this project).
SECTIONS: dict[str, tuple[str, ...]] = {
    "indications_and_usage": ("indications_and_usage",),
    # Older labels have no mechanism section; their "clinical pharmacology" section holds it.
    "mechanism_of_action": ("mechanism_of_action", "clinical_pharmacology"),
    "boxed_warning": ("boxed_warning",),
    "contraindications": ("contraindications",),
    "warnings_and_precautions": ("warnings_and_cautions", "warnings", "precautions"),
    "adverse_reactions": ("adverse_reactions",),
    "drug_interactions": ("drug_interactions",),
    "pregnancy": ("pregnancy",),
    # Current labels often keep lactation only inside section 8: see _subsection below.
    "lactation": ("lactation", "nursing_mothers", "use_in_specific_populations#8.2"),
    "pediatric_use": ("pediatric_use",),
    "geriatric_use": ("geriatric_use",),
    # Older labels keep pharmacokinetics inside "clinical pharmacology" (oral ibuprofen); the writer
    # takes only the absorption/elimination part from it.
    "pharmacokinetics": ("pharmacokinetics", "clinical_pharmacology"),
    # May quote amounts taken in overdose: the writing step must not turn them into doses.
    "overdosage": ("overdosage",),
    # Over-the-counter "Drug Facts" labels (paracetamol, decision 01/12/2026) have their own sections.
    # Their warnings can quote a daily maximum: never turn it into a dose either.
    "purpose": ("purpose",),
    "do_not_use": ("do_not_use",),
    "ask_doctor": ("ask_doctor",),
    "ask_doctor_or_pharmacist": ("ask_doctor_or_pharmacist",),
    "when_using": ("when_using",),
    "stop_use": ("stop_use",),
    "pregnancy_or_breast_feeding": ("pregnancy_or_breast_feeding",),
}
PRESCRIPTION = "HUMAN PRESCRIPTION DRUG"


_SUBSECTION_TITLES = {"8.2": "Lactation"}


def _subsection(label: dict, field: str, number: str) -> str | None:
    """'8.2 Lactation ...' up to the next '8.x Title' heading. Cross-references like '( 8.2 )' are skipped."""
    text = " ".join(label.get(field) or [])
    title = _SUBSECTION_TITLES[number]
    match = re.search(rf"\b{re.escape(number)} {title}\b(.*?)(?=\b8\.\d+ [A-Z][a-z]|$)", text, flags=re.S)
    return f"{number} {title}{match.group(1)}".strip() if match else None


def _read(label: dict, field: str) -> str | None:
    if "#" in field:
        name, number = field.split("#")
        return _subsection(label, name, number)
    return "\n".join(label[field]) if label.get(field) else None


def _section_text(label: dict, fields: tuple[str, ...]) -> tuple[str, list[str]] | None:
    """Text of one section and the label fields it came from.

    Order: the current-format field; else the older whole fields, joined; else a subsection.
    """
    primary, *older = fields
    if (text := _read(label, primary)) is not None:
        return text, [primary]
    whole = [(field, text) for field in older if "#" not in field and (text := _read(label, field)) is not None]
    if whole:
        return "\n".join(text for _, text in whole), [field for field, _ in whole]
    for field in older:
        if "#" in field and (text := _read(label, field)) is not None:
            return text, [field]
    return None


def _is_single_ingredient(label: dict) -> bool:
    names = (label.get("openfda") or {}).get("generic_name") or []
    return bool(names) and all(" AND " not in name.upper() and "," not in name for name in names)


def _search(fetcher: Fetcher, fda_name: str, route: str | None, product_type: str) -> list[dict]:
    query = f'openfda.generic_name:"{fda_name}" AND openfda.product_type:"{product_type}"'
    if route:
        query += f' AND openfda.route:"{route}"'
    data = fetcher.get_json(API, params={"search": query, "sort": "effective_time:desc", "limit": 100})
    labels = [label for label in (data or {}).get("results", []) if _is_single_ingredient(label)]
    # Current-format labels first (stable sort keeps the most recent first within each group).
    return sorted(labels, key=lambda label: not label.get("mechanism_of_action"))


def label_sections(
    fetcher: Fetcher, fda_name: str, route: str | None = None, product_type: str | None = None
) -> list[Fact]:
    product_type = product_type or PRESCRIPTION
    labels = _search(fetcher, fda_name, route, product_type) if route else []
    route_matched = bool(labels) or route is None
    if not labels:
        labels = _search(fetcher, fda_name, None, product_type)
    if not labels:
        return []
    label = labels[0]
    set_id = label["set_id"]

    facts = []
    for section, fields in SECTIONS.items():
        found = _section_text(label, fields)
        if not found:
            continue
        text, used = found
        facts.append(
            Fact(
                id=f"openfda:label:{set_id}:{section}",
                source="openfda",
                kind=f"label_{section}",
                url=f"https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={set_id}",
                data={
                    "section": section,
                    "text": text,
                    "label_fields": used,
                    "generic_name": label["openfda"]["generic_name"][0],
                    "effective_time": label.get("effective_time"),
                    "route": (label.get("openfda") or {}).get("route") or [],
                    "product_type": product_type,
                    "wanted_route": route,
                    "route_matched": route_matched,
                },
            )
        )
    return facts
