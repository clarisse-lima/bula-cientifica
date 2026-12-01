# Page prototype

A static page per drug, built from the facts that `collect` writes. It shows the visual direction of the
final site: Portuguese interface, the target protein in 3D, the body map and every section with its source.
When `out/<drug>.sections.json` exists (from `python -m bula.writing.pipeline <drug>`), the page shows the
validated Portuguese text, each sentence with numbered links to the facts it cites, and keeps the FDA
label text in a collapsed block. Without it, label texts stay as the FDA wrote them (English).

```bash
python -m bula.collect ibuprofeno
python -m bula.writing.pipeline ibuprofeno   # optional: Portuguese text (needs BULA_ANTHROPIC_API_KEY)
python prototype/render_page.py ibuprofeno
python -m http.server --directory out/pages/ibuprofeno 8000
```

Then open http://localhost:8000. The page must be served over HTTP: it fetches its 3D and body-map files.
Output goes to `out/pages/<drug>/` (ignored by git).

## Files

| File | What it is |
|-|-|
| `render_page.py` | Builds `out/pages/<drug>/index.html` and copies or downloads the files the page needs |
| `page_template.html` | Layout, styles and the browser code (3D viewer, body map) |
| `terms_pt.json` | Portuguese for tissues, mechanisms, targets and label section titles. Hand-written: to be reviewed |
| `hpa_uberon.json` | Human Protein Atlas tissue → UBERON IDs drawn in the anatomogram. Hand-written: to be reviewed |
| `ligand_structures.json` | Experimental structures with the drug bound, chosen by hand (ibuprofen: PDB 4PH9) |
| `assets/anatomogram/` | EBI Expression Atlas anatomograms, CC BY 4.0 (see `NOTICE.md`) |

## What the page shows

- **Como funciona**: every distinct ChEMBL mechanism, with its target.
- **A proteína em 3D** ([3Dmol.js](https://3dmol.csb.pitt.edu/), loaded from a CDN): the experimental structure with
  the drug bound when one is configured, then up to 4 AlphaFold models coloured by prediction confidence (pLDDT).
- **Onde o alvo está no corpo**: the anatomogram, with the tissues where each target gene is detected
  (HPA, nTPM ≥ 1) painted. Tissues with no shape in the drawing appear only in the list.
- **Para que serve e por que funciona**: ChEMBL indications with the strongest Open Targets evidence level.
- **Bula**: every FDA label section the label has, never dosing.
- **Vias** and **Lacunas nos dados** (the warnings from `collect`).

## Not yet

- Portuguese disease and pathway names in the evidence table and pathway list (needs a sourced translation).
- Experimental ligand structures for the other 19 drugs.

## Publish

```bash
python prototype/build_site.py        # every drug with validated text -> site/
```

`build_site.py` renders each drug that has validated Portuguese text (`out/<drug>.sections.json`), copies the
page into `site/<drug>/`, adds a link back to the list and writes `site/index.html`, the home page that lists
the drugs. Pages still showing the FDA label in English are left out. Commit `site/` in a pull request after
reviewing every page; when it reaches `main`, `.github/workflows/pages.yml` publishes it to GitHub Pages.
