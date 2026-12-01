"""openFDA drug labels: established adverse reactions, interactions, indications, boxed warnings.

There are many labels per drug (161 for losartan potassium: one per generic manufacturer).
Selection rule: single-ingredient labels that have a mechanism section, most recent first, for the
drug's main route (decision 01/12/2026: `fda_route` in data/drugs.json; oral for most, inhalation for
salbutamol). Without that filter ibuprofen got the intravenous label (Caldolor). If no label exists
for the main route, any route is used and the facts say so (`route_matched: false`).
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


def _search(fetcher: Fetcher, fda_name: str, route: str | None) -> list[dict]:
    query = f'openfda.generic_name:"{fda_name}" AND _exists_:mechanism_of_action'
    if route:
        query += f' AND openfda.route:"{route}"'
    data = fetcher.get_json(API, params={"search": query, "sort": "effective_time:desc", "limit": 10})
    return [label for label in (data or {}).get("results", []) if _is_single_ingredient(label)]


def label_sections(fetcher: Fetcher, fda_name: str, route: str | None = None) -> list[Fact]:
    labels = _search(fetcher, fda_name, route) if route else []
    route_matched = bool(labels) or route is None
    if not labels:
        labels = _search(fetcher, fda_name, None)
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
                    "route": (label.get("openfda") or {}).get("route") or [],
                    "wanted_route": route,
                    "route_matched": route_matched,
                },
            )
        )
    return facts
