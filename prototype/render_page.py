"""Prototype page renderer: one static page per drug, from its collected facts.

    python -m bula.collect ibuprofeno            # first, writes out/ibuprofeno.facts.json
    python prototype/render_page.py ibuprofeno   # writes out/pages/ibuprofeno/index.html

This is a visual prototype, not the final pipeline: there is no writing step yet, so label texts are
shown as the FDA wrote them (English) and only fixed terms are translated (prototype/terms_pt.json).
Serve the folder over HTTP to open it (the page fetches its 3D and body-map files):

    python -m http.server --directory out/pages/ibuprofeno 8000
"""

from __future__ import annotations

import html
import json
import math
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bula.http import HttpFetcher  # noqa: E402

HERE = Path(__file__).resolve().parent
TERMS = json.loads((HERE / "terms_pt.json").read_text(encoding="utf-8"))
UBERON = json.loads((HERE / "hpa_uberon.json").read_text(encoding="utf-8"))["tissues"]
LIGANDS = json.loads((HERE / "ligand_structures.json").read_text(encoding="utf-8"))
MOL_JS = "https://cdn.jsdelivr.net/npm/3dmol@2.5.3/build/3Dmol-min.js"
MAX_MODELS = 4  # AlphaFold models shown per page (metformin's target complex has 50 proteins)
LABEL_ORDER = ("boxed_warning", "purpose", "indications_and_usage", "mechanism_of_action", "contraindications",
               "do_not_use", "warnings_and_precautions", "ask_doctor", "ask_doctor_or_pharmacist", "when_using",
               "stop_use", "adverse_reactions", "drug_interactions", "pregnancy", "lactation",
               "pregnancy_or_breast_feeding", "pediatric_use", "geriatric_use", "pharmacokinetics", "overdosage")
LEVELS = {"genetic_experimental": ("Genética/experimental", "lv-gen", 0), "literature_only": ("Só literatura", "lv-lit", 1),
          "clinical_only": ("Só clínica", "lv-cli", 2)}
e = html.escape


def pt(group: str, term: str) -> str:
    return TERMS[group].get(term, term)


def cite(fact: dict) -> str:
    return f'<a class="cite" href="{e(fact["url"])}" target="_blank" rel="noopener">{e(fact["id"])}</a>'


def section(anchor: str, title: str, layer: str, body: str) -> str:
    cls = "bula" if layer == "Bula" else "sci"
    return (f'<section id="{anchor}"><header><h2>{title}</h2><span class="layer {cls}">{layer}</span></header>'
            f'{body}</section>')


def binding_residues(pdb_text: str, chain: str, ligand: str, cutoff: float = 4.0) -> tuple[str, list[int]]:
    """Keep one chain (protein + ligand) and list the residues within `cutoff` Å of the ligand."""
    keep = [line for line in pdb_text.splitlines()
            if line.startswith(("ATOM", "HETATM")) and line[21] == chain
            and (line.startswith("ATOM") or line[17:20] == ligand)]
    xyz = lambda line: (float(line[30:38]), float(line[38:46]), float(line[46:54]))  # noqa: E731
    lig = [xyz(line) for line in keep if line[17:20] == ligand]
    near = sorted({int(line[22:26]) for line in keep if line.startswith("ATOM")
                   and min(math.dist(xyz(line), p) for p in lig) <= cutoff})
    return "\n".join(keep) + "\nEND\n", near


def render(pt_name: str) -> Path:
    facts_file = ROOT / "out" / f"{pt_name}.facts.json"
    if not facts_file.exists():
        raise SystemExit(f"{facts_file} not found: run `python -m bula.collect {pt_name}` first")
    result = json.loads(facts_file.read_text(encoding="utf-8"))
    F: dict[str, list[dict]] = defaultdict(list)
    for fact in result["facts"]:
        F[fact["kind"]].append(fact)

    out_dir = ROOT / "out" / "pages" / pt_name
    out_dir.mkdir(parents=True, exist_ok=True)
    for svg in ("homo_sapiens.female.svg", "homo_sapiens.male.svg"):
        shutil.copy(HERE / "assets" / "anatomogram" / svg, out_dir / svg)
    fetcher = HttpFetcher()
    sections = []
    facts_by_id = {fact["id"]: fact for fact in result["facts"]}
    written_file = ROOT / "out" / f"{pt_name}.sections.json"
    written = ({s["key"]: s for s in json.loads(written_file.read_text(encoding="utf-8"))["sections"]}
               if written_file.exists() else {})
    sources: dict[str, int] = {}  # fact id -> number shown next to the sentences that cite it

    def prose(key: str) -> str:
        """The validated Portuguese sentences of one section, each with numbered links to its facts."""
        if key not in written:
            return ""
        out, genes = [], []
        for sentence in written[key]["accepted"]:
            marks = "".join(
                f'<sup><a class="ref" href="#fonte-{sources.setdefault(fid, len(sources) + 1)}">'
                f'{sources[fid]}</a></sup>' for fid in sentence["fact_ids"])
            out.append(f"{e(sentence['text'])}{marks}")
            genes.append({fid.split(":")[1] for fid in sentence["fact_ids"] if fid.startswith("hpa:")})
        removed = len(written[key]["rejected"])
        note = (f'<p class="small">{removed} frase{"s" if removed > 1 else ""} removida{"s" if removed > 1 else ""} '
                f'pela validação.</p>' if removed else "")
        if written[key]["model"].startswith("code"):  # tissue text: the warning alone first, then one paragraph per gene
            out[0] = out[0].replace("“Como funciona”", '<a href="#como-funciona">“Como funciona”</a>', 1)
            groups: list[list[str]] = []
            for n, text in enumerate(out):
                if n <= 1 or genes[n] != genes[n - 1]:
                    groups.append([])
                groups[-1].append(text)
            paragraphs = "".join(f"<p>{' '.join(g)}</p>" for g in groups)
        else:
            paragraphs = "".join(f"<p>{' '.join(out[i:i + 3])}</p>" for i in range(0, len(out), 3))  # 3 sentences each
        return f'<div class="prose">{paragraphs}</div>{note}'

    # --- Como funciona -----------------------------------------------------------------------
    targets = {t["data"]["chembl_id"]: t for t in F["target"]}
    items = []
    for m in F["mechanism"]:
        d = m["data"]
        target = targets.get(d["target_chembl_id"])
        tname = pt("targets", target["data"]["name"]) if target else d["target_chembl_id"]
        genes = ", ".join(target["data"]["gene_symbols"][:6]) if target else ""
        more = f" e mais {len(target['data']['gene_symbols']) - 6}" if target and len(target["data"]["gene_symbols"]) > 6 else ""
        organism = target["data"]["organism"] if target else ""
        org = "" if organism == "Homo sapiens" else f' <span class="tag">alvo em {e(organism)}</span>'
        items.append(f'<li><strong>{e(pt("mechanisms", d["mechanism_of_action"]))}</strong>{org}'
                     f'<span class="small">Alvo: {e(tname)}{f" · genes {e(genes)}{more}" if genes else ""}</span>'
                     f'<span class="small">{cite(m)}{" " + cite(target) if target else ""}</span></li>')
    sections.append(section("como-funciona", "Como funciona", "Ciência", f'''
      {prose("como_funciona")}
      <h4>Mecanismo segundo o ChEMBL</h4>
      <ul class="mechs">{"".join(items) or "<li>Nenhum mecanismo registrado no ChEMBL.</li>"}</ul>'''))

    # --- Proteína 3D ---------------------------------------------------------------------------
    views = []  # (key, tab label, file, caption html, kind)
    lig = LIGANDS.get(pt_name)
    binding: list[int] = []
    if lig:
        text = fetcher.get_text(f"https://www.ebi.ac.uk/pdbe/entry-files/download/pdb{lig['pdb']}.ent")
        if text:
            trimmed, binding = binding_residues(text, lig["chain"], lig["ligand"])
            (out_dir / f"{lig['pdb']}.pdb").write_text(trimmed, encoding="utf-8")
            views.append(("ligand", f"{pt_name.capitalize()} encaixado na {e(lig['protein_pt'])}", f"{lig['pdb']}.pdb",
                          f'<p><strong>Estrutura experimental ({e(lig["method_pt"])}, {e(lig["resolution"])})</strong> com o remédio '
                          f'em laranja e, em branco, os {len(binding)} aminoácidos a até 4 Å dele. '
                          f'<a class="cite" href="https://www.ebi.ac.uk/pdbe/entry/pdb/{e(lig["pdb"])}" target="_blank" '
                          f'rel="noopener">PDB {e(lig["pdb"].upper())}</a></p><p class="small warn-inline">{e(lig["note_pt"])}</p>',
                          "ligand"))
    structures = sorted(F["structure"], key=lambda s: s["data"]["organism"] != "Homo sapiens")
    for s in structures[:MAX_MODELS]:
        d = s["data"]
        url = f"https://alphafold.ebi.ac.uk/files/{d['entry_id']}-model_v{d['model_version']}.pdb"
        text = fetcher.get_text(url)
        if not text:
            continue
        (out_dir / f"{d['entry_id']}.pdb").write_text(text, encoding="utf-8")
        human = d["organism"] == "Homo sapiens"
        views.append((d["entry_id"], f"{e(d['gene'] or d['uniprot_accession'])}{'' if human else ' (' + e(d['organism']) + ')'}",
                      f"{d['entry_id']}.pdb",
                      f'<p><strong>Modelo previsto pelo AlphaFold</strong>: {e(d["protein"])} ({e(d["organism"])}), colorido '
                      f'pela confiança da previsão (pLDDT médio {d["mean_plddt"]:.1f}). {cite(s)}</p>', "model"))
    extra = len(structures) - MAX_MODELS
    if views:
        tabs = "".join(f'<button role="tab" aria-selected="{str(i == 0).lower()}" data-view="{k}">{label}</button>'
                       for i, (k, label, *_rest) in enumerate(views))
        caps = "".join(f'<div class="cap" data-cap="{k}"{"" if i == 0 else " hidden"}>{cap}</div>'
                       for i, (k, _l, _f, cap, _k) in enumerate(views))
        sections.append(section("proteina-3d", "A proteína em 3D", "Ciência", f'''
          <div class="tabs" role="tablist" aria-label="Estrutura">{tabs}</div>
          <div class="viewer-wrap"><div id="viewer" aria-label="Visualizador 3D"></div><p id="viewer-msg" class="viewer-msg" hidden></p></div>
          <p class="small">Arraste para girar; use a roda do mouse ou o gesto de pinça para aproximar.</p>
          {caps}
          <div id="plddt-legend" class="legend" hidden><span><i style="background:#0053D6"></i>muito alta (&gt; 90)</span>
            <span><i style="background:#65CBF3"></i>alta (70–90)</span><span><i style="background:#FFDB13"></i>baixa (50–70)</span>
            <span><i style="background:#FF7D45"></i>muito baixa (&lt; 50)</span></div>
          {f'<p class="small">Mais {extra} proteínas do alvo não aparecem aqui.</p>' if extra > 0 else ""}'''))

    # --- Corpo ---------------------------------------------------------------------------------
    body = {c["data"]["gene"]: {"ntpm": c["data"]["ntpm_by_tissue"], "detected": c["data"]["detected_tissues"]}
            for c in F["tissue_consensus"]}
    if body:
        genes = list(body)
        picker = ("".join(f'<button role="tab" aria-selected="{str(i == 0).lower()}" data-gene="{e(g)}">{e(g)}</button>'
                          for i, g in enumerate(genes)) if len(genes) <= 4 else
                  '<label class="small" for="gene-select">Gene</label> <select id="gene-select">' +
                  "".join(f'<option value="{e(g)}">{e(g)}</option>' for g in genes) + "</select>")
        sections.append(section("corpo", "Onde o alvo está no corpo", "Ciência", f'''
          {prose("onde_age")}
          <p>No mapa, a cor de cada tecido é proporcional ao nível de RNA do gene do alvo (nTPM): quanto mais forte,
          mais alto o nível, em relação ao tecido de maior nível. Cinza = não detectado (menos de 1 nTPM, o corte do
          próprio Human Protein Atlas).</p>
          <div class="controls"><div class="tabs" role="tablist" aria-label="Gene">{picker if len(genes) <= 4 else ""}</div>
            {picker if len(genes) > 4 else ""}
            <div class="tabs" role="tablist" aria-label="Corpo"><button role="tab" aria-selected="true" data-sex="female">Feminino</button>
            <button role="tab" aria-selected="false" data-sex="male">Masculino</button></div></div>
          <div class="bodymap"><div id="anatomogram" aria-label="Mapa do corpo humano"></div>
            <div class="bodyside"><p id="organ-info" class="organ-info" aria-live="polite">Toque ou passe o mouse sobre um órgão.</p>
              <div class="legend"><span class="scale"><span id="scale-min">1</span><i class="sw-scale"></i><span id="scale-max"></span> nTPM</span>
                <span><i class="sw-off"></i>não detectado</span></div>
              <h4 id="count"></h4><div id="chips" class="chips"></div>
              <p class="small">Fontes: {" ".join(cite(c) for c in F["tissue_consensus"][:6])}</p></div></div>'''))
    elif any(t["data"]["organism"] != "Homo sapiens" for t in F["target"]):
        sections.append(section("corpo", "Onde o alvo está no corpo", "Ciência",
                                "<p>O alvo deste remédio é bacteriano: não há mapa de tecidos humanos.</p>"))

    # --- Para que serve ------------------------------------------------------------------------
    by_ind: dict[str, list[dict]] = defaultdict(list)
    for f in F["target_disease_evidence"]:
        by_ind[f["data"]["chembl_indication"]].append(f["data"])
    rows, counts = [], defaultdict(int)
    for ind in F["indication"]:
        term = ind["data"]["term"]
        links = [d for d in by_ind.get(term, []) if d["evidence_level"]]
        if links:
            best = min(links, key=lambda d: LEVELS[d["evidence_level"]][2])
            name, cls, _ = LEVELS[best["evidence_level"]]
            counts[best["evidence_level"]] += 1
            genes_best = sorted({d["gene"] for d in links if d["evidence_level"] == best["evidence_level"]})
            cell = f'<span class="lv {cls}">{name}</span> <span class="small">{e(", ".join(genes_best[:4]))}</span>'
        else:
            cell = '<span class="small">sem ligação no Open Targets</span>'
        rows.append(f"<tr><td>{e(term)}</td><td>{cell}</td></tr>")
    summary = " ".join(f'<span class="lv {LEVELS[k][1]}">{LEVELS[k][0]}</span> {counts.get(k, 0)}' for k in LEVELS)
    evidence_table = f'''
      <p>{len(F["indication"])} indicações registradas no ChEMBL e o tipo de evidência mais forte que liga o alvo à doença
      no Open Targets.</p><p class="levels">{summary}</p>
      <div class="scroll"><table><thead><tr><th>Indicação no ChEMBL (termo original)</th><th>Evidência mais forte</th></tr></thead>
      <tbody>{"".join(rows)}</tbody></table></div>
      <p class="small">“Só literatura”: apoiado apenas por mineração automática de textos científicos (Europe PMC).
      “Só clínica”: a evidência vem do próprio uso do remédio, por isso não explica por que ele funciona.</p>'''
    if "para_que_serve" in written:
        evidence_table = f"<details><summary>Ver as evidências do Open Targets por indicação</summary>{evidence_table}</details>"
    sections.append(section("para-que-serve", "Para que serve e por que funciona", "Ciência",
                            prose("para_que_serve") + evidence_table))

    # --- Bula ----------------------------------------------------------------------------------
    labels = {f["data"]["section"]: f for kind, fs in F.items() if kind.startswith("label_") for f in fs}
    if labels:
        first = next(iter(labels.values()))["data"]
        route = "/".join(first["route"]).lower() or "via desconhecida"
        kind = "venda livre" if first.get("product_type") == "HUMAN OTC DRUG" else "prescrição"
        blocks = []
        for key in LABEL_ORDER:
            if key not in labels:
                continue
            f = labels[key]
            text = f["data"]["text"]
            head, rest = text[:500], text[500:]
            blocks.append(f'''<div class="label{" boxed" if key == "boxed_warning" else ""}"><h4>{e(pt("label_sections", key))}</h4>
              <p class="raw" lang="en">{e(head)}{"…" if rest else ""}</p>
              {f'<details><summary>Ver texto completo</summary><p class="raw" lang="en">{e(text)}</p></details>' if rest else ""}
              <div class="src">Fonte: {cite(f)}</div></div>''')
        origin = f'<p class="small">Bula americana (FDA) de {e(kind)}, via {e(route)}, de {e(first["effective_time"][:4])}.</p>'
        written_label = [(k, t) for k, t in (("efeitos_adversos", "Efeitos adversos"), ("interacoes", "Interações"),
                                             ("cuidados", "Cuidados e quem deve evitar"),
                                             ("farmacocinetica", "Como o corpo absorve e elimina")) if k in written]
        if written_label:
            for key, title in written_label:
                sections.append(section(key.replace("_", "-"), title, "Bula", prose(key)))
            sections.append(section("bula", "Bula original", "Bula", f'''{origin}
              <details><summary>Ver o texto original da FDA, em inglês</summary>{"".join(blocks)}</details>'''))
        else:
            sections.append(section("bula", "Bula", "Bula", f'''{origin}
              <div class="note"><span class="note-k">Protótipo</span>Os textos abaixo estão como a FDA escreveu, em inglês.
              A versão em português sai do passo de escrita: <code>python -m bula.writing.pipeline {e(pt_name)}</code>.</div>
              {"".join(blocks)}'''))
    else:
        sections.append(section("bula", "Bula", "Bula", "<p>Sem bula americana para este remédio.</p>"))

    # --- Vias ----------------------------------------------------------------------------------
    seen: dict[str, dict] = {}
    for p in F["pathway"]:
        seen.setdefault(p["data"]["name"], p)
    if seen:
        sections.append(section("vias", "Vias biológicas envolvidas", "Ciência",
                                '<ul class="paths">' + "".join(f"<li>{e(n)} {cite(p)}</li>" for n, p in seen.items()) +
                                '</ul><p class="small">Nomes originais do Reactome.</p>'))

    # --- Lacunas -------------------------------------------------------------------------------
    if result["warnings"]:
        sections.append(section("lacunas", "Lacunas nos dados", "Bula",
                                '<ul class="paths">' + "".join(f"<li>{e(w)}</li>" for w in result["warnings"]) + "</ul>"))

    # --- Fontes ------------------------------------------------------------------------------
    if sources:
        items = "".join(f'<li id="fonte-{n}">{cite(facts_by_id[fid])}</li>' for fid, n in sources.items())
        sections.append(section("fontes", "Fontes do texto", "Ciência",
                                f'<p class="small">Cada número no texto leva ao fato que sustenta a frase.</p>'
                                f'<ol class="sources">{items}</ol>'))

    nav = "".join(f'<a href="#{a}">{t}</a>' for a, t in [
        ("como-funciona", "Como funciona"), ("proteina-3d", "Proteína 3D"), ("corpo", "No corpo"),
        ("para-que-serve", "Para que serve"), ("efeitos-adversos", "Efeitos adversos"), ("interacoes", "Interações"),
        ("cuidados", "Cuidados"), ("farmacocinetica", "No organismo"), ("bula", "Bula"), ("vias", "Vias"),
        ("fontes", "Fontes")] if f'id="{a}"' in "".join(sections))

    data = {"body": body, "pt": TERMS["tissues"], "uberon": UBERON, "binding": binding,
            "views": {k: {"file": f, "kind": kind} for k, _l, f, _c, kind in views},
            "ligand": lig["ligand"] if lig else None}
    page = TEMPLATE
    for marker, value in {"TITLE": e(pt_name.capitalize()), "NAME": e(pt_name.capitalize()),
                          "INN": e(result["inn"].capitalize()), "PARENT": e(result["parent_chembl_id"] or ""),
                          "N": str(len(result["facts"])), "NAV": nav,
                          "STATUS": ("texto escrito a partir dos fatos e validado" if written
                                     else "texto ainda sem o passo de escrita"), "SECTIONS": "".join(sections), "MOL_JS": MOL_JS,
                          "DATA": json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}.items():
        page = page.replace(f"%%{marker}%%", value)
    out = out_dir / "index.html"
    out.write_text(page, encoding="utf-8")
    return out


TEMPLATE = (HERE / "page_template.html").read_text(encoding="utf-8")

if __name__ == "__main__":
    names = sys.argv[1:]
    if not names:
        raise SystemExit("usage: python prototype/render_page.py <drug in Portuguese> [...]")
    for name in names:
        print("wrote", render(name.lower()))
