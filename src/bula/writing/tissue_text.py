"""The tissue section ("Onde o alvo está no corpo"), written by code from the HPA facts. No model call.

Decision (01/12/2026, replacing the model-written version): this section is numbers and lists, so code
writes it and every value is exactly HPA's. Per target gene:
- the tissue with the highest RNA level, with its nTPM;
- how it compares with the second highest;
- HPA's own tissue specificity classification, quoted in HPA's words;
- the other tissues where the gene is detected (nTPM >= 1, HPA's cutoff), from highest to lowest.
Then, once, the warning that expression shows where the drug may act, not where it acts.
Each sentence cites the HPA fact it comes from, like the model-written sections.

    python -m bula.writing.tissue_text ibuprofeno   # replaces the section in out/ibuprofeno.sections.json
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from bula.models import DrugFacts
from bula.writing.writer import Sentence

ROOT = Path(__file__).resolve().parents[3]
_TERMS = json.loads((ROOT / "prototype" / "terms_pt.json").read_text(encoding="utf-8"))
TISSUE_PT, TISSUE_IN = _TERMS["tissues"], _TERMS["tissues_in"]  # "rim" / "no rim" (hand-written, reviewed)
KEY, TITLE = "onde_age", "Onde o alvo está no corpo"


def _num(value: float) -> str:
    """90.3 -> '90,3'; 1234.5 -> '1.234,5' (Brazilian format, one decimal like HPA)."""
    return f"{value:,.1f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _times(ratio: float) -> str:
    """1.5 -> '1,5 vez'; 3.0 -> '3 vezes' (Portuguese: singular below 2)."""
    return f"{_num(ratio).removesuffix(',0')} {'vez' if ratio < 2 else 'vezes'}"


def _in(tissue: str) -> str:
    return TISSUE_IN.get(tissue, f"em {_pt(tissue)}")


def _of(tissue: str) -> str:
    """'no rim' -> 'do rim', 'na pele' -> 'da pele', 'nos vasos' -> 'dos vasos'."""
    return "d" + _in(tissue)[1:] if _in(tissue).startswith("n") else f"de {_pt(tissue)}"


def _article(drug: str) -> str:
    """'a losartana', 'o ibuprofeno': every v1 drug name ending in -a is feminine."""
    return "a" if drug.endswith("a") else "o"


def _pt(tissue: str) -> str:
    return TISSUE_PT.get(tissue, tissue)


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " e " + items[-1]


def gene_sentences(consensus: dict[str, Any], classification: dict[str, Any] | None) -> list[Sentence]:
    data = consensus["data"]
    gene, profile = data["gene"], data["ntpm_by_tissue"]
    cite = [consensus["id"]]
    detected = sorted(data["detected_tissues"], key=lambda t: (-profile[t], _pt(t)))
    if not detected:
        return [Sentence(f"Segundo o Human Protein Atlas, o RNA do gene {gene} não foi detectado (pelo menos "
                         f"1 nTPM) em nenhum dos {len(profile)} tecidos medidos.", cite)]
    top = detected[0]
    out = [Sentence(f"Segundo o Human Protein Atlas, o maior nível de RNA do gene {gene} está "
                    f"{_in(top)}: {_num(profile[top])} nTPM.", cite)]
    if len(detected) > 1:
        second = detected[1]
        ratio = profile[top] / profile[second]
        comparison = ("é praticamente igual ao" if ratio < 1.05 else f"é {_times(ratio)} o")
        out.append(Sentence(f"O segundo maior nível está {_in(second)}, com {_num(profile[second])} nTPM; "
                            f"o nível {_in(top)} {comparison} {_of(second)}.", cite))
    if classification and classification["data"].get("specificity"):
        cdata = classification["data"]
        words = f"“{cdata['specificity']}”"
        if cdata.get("distribution"):
            words += f", com distribuição “{cdata['distribution']}”"
        out.append(Sentence(f"O HPA classifica a especificidade do gene {gene} nos tecidos como {words}.",
                            [classification["id"]]))
    rest = detected[2:]
    if rest:
        out.append(Sentence(f"O RNA do gene {gene} também foi detectado (pelo menos 1 nTPM) nestes tecidos, do maior "
                            f"para o menor nível (valores em nTPM): "
                            f"{_join([f'{_pt(t)} ({_num(profile[t])})' for t in rest])}.", cite))
    return out


def tissue_section(drug: DrugFacts) -> dict[str, Any] | None:
    """The section in the same shape as a written one (pipeline output), or None without HPA facts."""
    facts = [f.model_dump() for f in drug.facts]
    consensus = [f for f in facts if f["kind"] == "tissue_consensus"]
    if not consensus:
        return None
    classification = {f["data"]["gene"]: f for f in facts if f["kind"] == "tissue_expression"}
    sentences = [s for c in consensus for s in gene_sentences(c, classification.get(c["data"]["gene"]))]
    article = _article(drug.query)
    sentences.append(Sentence(f"Ter o RNA de um gene-alvo em um tecido mostra onde {article} {drug.query} pode agir, "
                              f"e não onde {'ela' if article == 'a' else 'ele'} age.", [c["id"] for c in consensus]))
    return {"key": KEY, "title": TITLE, "model": "code (bula.writing.tissue_text)", "stop_reason": None,
            "accepted": [asdict(s) for s in sentences], "rejected": [], "usage": {}, "judge_usage": {}}


def main(argv: list[str]) -> int:
    from bula.writing.pipeline import merge

    if len(argv) != 1:
        print("usage: python -m bula.writing.tissue_text <drug in Portuguese>")
        return 2
    name = argv[0].lower()
    drug = DrugFacts(**json.loads((ROOT / "out" / f"{name}.facts.json").read_text(encoding="utf-8")))
    section = tissue_section(drug)
    if section is None:
        print(f"{name}: no HPA tissue facts (non-human target?): nothing to write")
        return 0
    out = ROOT / "out" / f"{name}.sections.json"
    previous = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"drug": name, "sections": [],
                                                                                   "warnings": []}
    result = merge(previous, {"drug": name, "sections": [section], "warnings": []})
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for s in section["accepted"]:
        print("-", s["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
