"""The data model shared by the whole pipeline.

The central idea is the *Fact*: one piece of information, from one source, with a stable ID
and a link a reader can open. The writing step (LLM) may only use facts, and every sentence it
writes must cite fact IDs. That is what makes each claim on a page traceable and evaluable.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Source = Literal["anvisa", "chembl", "alphafold", "reactome", "hpa", "openfda", "opentargets", "europepmc"]


class Fact(BaseModel):
    """One sourced piece of information.

    id: stable and human-readable, e.g. "chembl:mechanism:CHEMBL191:CHEMBL227:ANTAGONIST" or "alphafold:AF-P30556-F1".
        Stable IDs let us diff two runs and let the eval check citations mechanically.
    kind: what the fact is about (mechanism, indication, structure, ...), used to route
        facts to the right section of the page.
    data: the normalized payload (small, only what the page needs).
    """

    id: str
    source: Source
    kind: str
    url: str
    data: dict[str, Any]


class Target(BaseModel):
    chembl_id: str
    name: str
    target_type: str
    organism: str
    uniprot_accessions: list[str] = Field(default_factory=list)
    gene_symbols: list[str] = Field(default_factory=list)
    pdb_ids: list[str] = Field(default_factory=list)


class DrugFacts(BaseModel):
    """Everything collected for one drug, before any text is written."""

    query: str  # the name we were asked for, e.g. "losartana"
    inn: str  # international name used to query the sources, e.g. "losartan"
    parent_chembl_id: str | None = None
    facts: list[Fact] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)  # gaps found while collecting

    def by_kind(self, kind: str) -> list[Fact]:
        return [fact for fact in self.facts if fact.kind == kind]
