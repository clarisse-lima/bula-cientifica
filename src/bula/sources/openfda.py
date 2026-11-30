"""openFDA drug labels: established adverse reactions, interactions, indications, boxed warnings.

There are many labels per drug (161 for losartan potassium: one per generic manufacturer).
Selection rule: single-ingredient labels that have a mechanism section, most recent first.
Drugs not approved in the US (dipirona) have no label: the page must work without this source.
"""

from __future__ import annotations

from bula.http import Fetcher
from bula.models import Fact

API = "https://api.fda.gov/drug/label.json"

SECTIONS = (
    "indications_and_usage",
    "mechanism_of_action",
    "boxed_warning",
    "contraindications",
    "adverse_reactions",
    "drug_interactions",
)


def _is_single_ingredient(label: dict) -> bool:
    names = (label.get("openfda") or {}).get("generic_name") or []
    return bool(names) and all(" AND " not in name.upper() and "," not in name for name in names)


def label_sections(fetcher: Fetcher, fda_name: str) -> list[Fact]:
    data = fetcher.get_json(
        API,
        params={
            "search": f'openfda.generic_name:"{fda_name}" AND _exists_:mechanism_of_action',
            "sort": "effective_time:desc",
            "limit": 10,
        },
    )
    labels = [label for label in (data or {}).get("results", []) if _is_single_ingredient(label)]
    if not labels:
        return []
    label = labels[0]
    set_id = label["set_id"]

    facts = []
    for section in SECTIONS:
        texts = label.get(section)
        if not texts:
            continue
        facts.append(
            Fact(
                id=f"openfda:label:{set_id}:{section}",
                source="openfda",
                kind=f"label_{section}",
                url=f"https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={set_id}",
                data={
                    "section": section,
                    "text": "\n".join(texts),
                    "generic_name": label["openfda"]["generic_name"][0],
                    "effective_time": label.get("effective_time"),
                },
            )
        )
    return facts
