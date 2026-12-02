"""Build the public site: one page per drug plus a home page that lists them, in site/.

    python prototype/build_site.py                  # every drug with validated text in out/
    python prototype/build_site.py losartana ...    # only these drugs

Run it after `collect` and `bula.writing.pipeline`. It renders each page (render_page.py), copies it to
site/<drug>/ and writes site/index.html. By default only drugs with validated Portuguese text
(out/<drug>.sections.json) are published: a page that still shows the FDA label in English is not
ready for readers. Commit site/ in a pull request after reviewing the pages; the Pages workflow
(.github/workflows/pages.yml) publishes it when it reaches main.
"""

from __future__ import annotations

import html
import json
import shutil
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from render_page import render  # noqa: E402

OUT = ROOT / "out"
SITE = ROOT / "site"
REPO_URL = "https://github.com/clarisse-lima/bula-cientifica"
SITE_URL = "https://clarisse-lima.github.io/bula-cientifica/"
OG_IMAGE = HERE / "og.png"  # 1200x628 preview shown when a link is shared (LinkedIn, WhatsApp, e-mail)
SITE_DESCRIPTION = "Como cada medicamento funciona, da molécula ao corpo. Cada frase traz a fonte que a sustenta."
HOME_LINK = (
    '<a href="../" style="display:inline-block;margin:12px 16px 0;font:500 14px/1.4 Inter,system-ui,sans-serif;'
    'color:inherit;opacity:.75;text-decoration:none">&larr; Todos os medicamentos</a>'
)
e = html.escape


def social_tags(title: str, url: str) -> str:
    """Open Graph tags: link previews need an absolute image URL, so they point at the live site."""
    return (f'<meta name="description" content="{e(SITE_DESCRIPTION)}">\n'
            f'<meta property="og:type" content="website">\n'
            f'<meta property="og:title" content="{e(title)}">\n'
            f'<meta property="og:description" content="{e(SITE_DESCRIPTION)}">\n'
            f'<meta property="og:url" content="{e(url)}">\n'
            f'<meta property="og:image" content="{SITE_URL}og.png">\n'
            f'<meta property="og:image:width" content="1200">\n'
            f'<meta property="og:image:height" content="628">\n'
            f'<meta name="twitter:card" content="summary_large_image">\n')


def add_social_tags(page: str, title: str, url: str) -> str:
    """Insert the tags right after </title>, once."""
    if 'property="og:image"' in page:
        return page
    return page.replace("</title>\n", "</title>\n" + social_tags(title, url), 1)


def written_drugs() -> list[str]:
    """Drugs that have both collected facts and validated text."""
    return sorted(p.name.removesuffix(".sections.json") for p in OUT.glob("*.sections.json")
                  if (OUT / p.name.replace(".sections.json", ".facts.json")).exists())


def sentence_count(drug: str) -> int:
    """Validated sentences on the page (out/<drug>.sections.json, written by bula.writing.pipeline)."""
    data = json.loads((OUT / f"{drug}.sections.json").read_text(encoding="utf-8"))
    return sum(len(section["accepted"]) for section in data["sections"])


def copy_page(drug: str) -> dict:
    """Render one drug, copy its page into site/<drug>/ and return what the home page shows."""
    render(drug)
    target = SITE / drug
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(OUT / "pages" / drug, target)
    index = target / "index.html"
    page = index.read_text(encoding="utf-8")
    page = add_social_tags(page, f"{drug.capitalize()} · Bula científica", f"{SITE_URL}{drug}/")
    index.write_text(page.replace("<body>", "<body>" + HOME_LINK, 1), encoding="utf-8")
    facts = json.loads((OUT / f"{drug}.facts.json").read_text(encoding="utf-8"))
    written = (OUT / f"{drug}.sections.json").exists()
    return {"drug": drug, "inn": facts.get("inn") or "", "facts": len(facts.get("facts", [])),
            "sentences": sentence_count(drug) if written else None}


def home_page(entries: list[dict]) -> str:
    cards = "".join(
        f'<a class="card" href="{e(x["drug"])}/"><span class="name">{e(x["drug"].capitalize())}</span>'
        f'<span class="inn">{e(x["inn"].capitalize())}</span>'
        f'<span class="meta">{x["facts"]} fatos com fonte'
        + (f' · {x["sentences"]} frases validadas' if x["sentences"] else "")
        + "</span></a>"
        for x in entries)
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bula científica</title>
{social_tags("Bula científica", SITE_URL)}<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,500;8..60,650&family=Inter:wght@400;500;600&display=swap">
<style>
:root {{ --paper: #f6f8f9; --sheet: #ffffff; --ink: #172026; --muted: #56636c; --rule: #dde3e6;
  --accent: #1d5c63; --accent-soft: #e1eff0; --note: #fff5d8; --note-ink: #6b5310; color-scheme: light dark; }}
@media (prefers-color-scheme: dark) {{ :root {{ --paper: #0f1416; --sheet: #161d20; --ink: #e3e9ec;
  --muted: #98a6ad; --rule: #273236; --accent: #7cc6cc; --accent-soft: #19302f; --note: #2a2414; --note-ink: #e9cf86; }} }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--paper); color: var(--ink); font: 16px/1.55 Inter, system-ui, sans-serif; }}
main {{ max-width: 960px; margin: 0 auto; padding: clamp(28px, 5vw, 64px) max(5vw, 16px); }}
h1 {{ font: 650 clamp(34px, 5vw, 48px)/1.05 "Source Serif 4", Georgia, serif; letter-spacing: -.02em; margin: 0 0 12px; }}
.lede {{ color: var(--muted); max-width: 62ch; margin: 0 0 28px; }}
.note {{ background: var(--note); color: var(--note-ink); border-radius: 8px; padding: 12px 16px; font-size: 14px; margin: 0 0 28px; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 260px), 1fr)); gap: 14px; }}
.card {{ display: flex; flex-direction: column; gap: 4px; background: var(--sheet); border: 1px solid var(--rule);
  border-radius: 10px; padding: 18px; color: inherit; text-decoration: none; min-height: 44px; }}
.card:hover, .card:focus-visible {{ border-color: var(--accent); outline: none; background: var(--accent-soft); }}
.name {{ font: 650 22px/1.2 "Source Serif 4", Georgia, serif; }}
.inn {{ color: var(--muted); font-size: 14px; }}
.meta {{ color: var(--accent); font-size: 13px; margin-top: 6px; }}
footer {{ color: var(--muted); font-size: 13px; margin-top: 40px; }}
footer a {{ color: inherit; }}
</style>
</head>
<body>
<main>
<h1>Bula científica</h1>
<p class="lede">Como cada medicamento funciona, da molécula ao corpo: alvos, proteína em 3D, onde o alvo está
no organismo, usos aprovados, efeitos adversos e interações. Cada frase traz a fonte que a sustenta.</p>
<p class="note">Conteúdo educativo e científico. Não é orientação médica, não traz doses nem recomendações
pessoais. Converse com um médico ou farmacêutico sobre qualquer medicamento.</p>
<div class="grid">{cards}</div>
<footer>{len(entries)} medicamentos publicados · atualizado em {date.today():%d/%m/%Y} ·
<a href="{REPO_URL}">código e metodologia no GitHub</a></footer>
</main>
</body>
</html>
"""


def main(argv: list[str]) -> int:
    drugs = [d.lower() for d in argv] or written_drugs()
    if not drugs:
        print("nothing to publish: run collect and bula.writing.pipeline first (out/<drug>.sections.json)")
        return 1
    SITE.mkdir(exist_ok=True)
    entries = [copy_page(drug) for drug in drugs]
    (SITE / "index.html").write_text(home_page(entries), encoding="utf-8")
    shutil.copyfile(OG_IMAGE, SITE / "og.png")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")  # serve files as they are
    print(f"site/ ready with {len(entries)} drug(s): {', '.join(drugs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
