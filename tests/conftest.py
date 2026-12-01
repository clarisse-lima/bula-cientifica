import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeFetcher:
    """Answers requests from recorded fixtures, keyed by URL (query params ignored).

    Unknown URLs return None, which is how the real fetcher reports a 404.
    Every call is recorded so tests can assert *what* was requested.
    """

    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, str, Any]] = []

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        self.calls.append(("GET", url, params))
        return self.routes.get(url)

    def post_json(self, url: str, body: dict[str, Any]) -> Any:
        self.calls.append(("POST", url, body))
        return self.routes.get(url)

    def get_text(self, url: str) -> str | None:
        self.calls.append(("GET", url, None))
        return self.routes.get(url)


CHEMBL = "https://www.ebi.ac.uk/chembl/api/data"

LOSARTAN_ROUTES = {
    f"{CHEMBL}/molecule.json": load("chembl_molecule_losartan.json"),
    f"{CHEMBL}/mechanism.json": load("chembl_mechanism_losartan.json"),
    f"{CHEMBL}/drug_indication.json": load("chembl_indication_losartan.json"),
    f"{CHEMBL}/target/CHEMBL227.json": load("chembl_target_CHEMBL227.json"),
    "https://alphafold.ebi.ac.uk/api/prediction/P30556": load("alphafold_P30556.json"),
    "https://reactome.org/ContentService/data/mapping/UniProt/P30556/pathways": load("reactome_P30556.json"),
    "https://www.proteinatlas.org/api/search_download.php": load("hpa_AGTR1.json"),
    "https://api.fda.gov/drug/label.json": load("openfda_label_losartan.json"),
    "https://api.platform.opentargets.org/api/v4/graphql": load("opentargets_AGTR1.json"),
}


@pytest.fixture
def losartan_fetcher() -> FakeFetcher:
    return FakeFetcher(dict(LOSARTAN_ROUTES))
