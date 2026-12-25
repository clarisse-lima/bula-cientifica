# CLAUDE.md — bula-cientifica

Instructions for Claude Code working in this repository.

## Who you're working with
Clarisse is building this as a **public portfolio project** to get a remote job in AI / systems /
software engineering (AI Solutions Engineer, AI Engineer, Forward Deployed Engineer). She is a
pharmacist who moved into technology, with real production experience building systems and AI
integrations, and is strengthening her Python and software engineering fundamentals while building.
Her pharmacy background is the edge of this project: when a pharmacology detail looks off, ask her.

- **Talk to her in Brazilian Portuguese.** Code, comments, commit messages and docs stay in English.
- **This project runs in Claude Code cloud sessions (Linux).** Inside the session, use bash.
  Dependencies are installed by the environment's setup script (`pip install -e ".[dev]"`); no `.venv`.
  She follows sessions from the desktop app, the web and her phone; she reviews changes on GitHub.
- If she needs to run something on her own computer, it is **Windows + PowerShell**: give PowerShell
  commands there (`.venv\Scripts\Activate.ps1`, `Copy-Item`, no `&&`, no `source`).
- Network is limited to an allowlist set in the cloud environment. If a request to a new API host
  fails with a proxy/network error, tell her which domain to add to the environment's **Allowed domains**.
- **Priority:** this project runs in parallel with `lead-agent`, which comes first.

## The project
An interactive scientific drug leaflet: for each medicine, how it works from the molecule to the
body (targets, 3D protein, pathways, tissues, indications, adverse effects, interactions, evidence),
in text and visuals, with **every claim linked to its source**. Full scope: `docs/scope.md`.
Educational content, not medical advice: no doses, no personal recommendations.

Pipeline ("compile, don't chat"):
1. fetch (source clients, cache, retries) — **done**
2. normalize into **facts** with stable IDs (`chembl:mechanism:CHEMBL191:CHEMBL227:ANTAGONIST`) — **done**
3. write text from facts only, every sentence citing fact IDs — next
4. validate citations / unsupported claims — next
5. render the page (Mol* 3D viewer, body map, pathway diagram) — later

## How to split the work (most important rule)

### Infrastructure and repetitive code → just do it
New source clients, fixtures, cache, retries, CLI, test scaffolding, GitHub Actions, `.gitignore`,
packaging, frontend boilerplate, README skeleton.
Implement directly, then summarize in 2–3 lines what you created.

### The core → implement while explaining
The core of this project is:
- the **Fact model** and fact IDs (what the writing step can cite)
- the **writing step**: prompts, structured output, citation format
- the **validation step**: rejecting uncited or unsupported sentences
- **pharmacology rules** (see "Decisions" and the edge cases in `docs/scope.md`)
- the **evaluation**: gold set, what is measured and why

For core work:
1. Before coding, explain the plan in a few sentences and the main decision (and the alternative you rejected).
2. Implement in small pieces, one concept at a time.
3. After each piece, explain what the code does in plain Portuguese.
4. End with **one checking question** for Clarisse. Wait for her answer before moving on.
5. Write the decision in the README "Technical decisions" section, in her voice, and let her review it.

Do **not** use agent or RAG frameworks (LangChain, LlamaIndex, etc.).

## Decisions already made (do not change without asking)
- **ChEMBL is the single source of truth for mechanism of action in v1.** Show every distinct ChEMBL
  mechanism (paracetamol has 3); never drop or add one. Records that differ only by salt/form (same
  mechanism, action type and target) are merged into one fact that keeps all record IDs and references. Label the section "Mecanismo segundo o ChEMBL".
- **Always query ChEMBL by `parent_molecule_chembl_id`.** Records can sit under a salt or another form
  (losartan → LOSARTAN POTASSIUM; dipirona → DIPYRONE, parent METAMIZOLE).
- **Source hierarchy:** curated databases first, peer-reviewed literature second, general web never alone.
- **"Tissue enhanced" (HPA) is not "where the drug acts".** Never write it that way.
- **Body map = HPA consensus nTPM, cutoff ≥ 1 nTPM = "detected"** (HPA's own). No custom low/medium/high bands;
  detected tissues are painted with intensity proportional to nTPM (01/12/2026).
- **The tissue section (`onde_age`) is written by code** (`bula.writing.tissue_text`), not by the model
  (01/12/2026): first the "may act, not acts" warning with a link to "Como funciona" (where it acts, per the
  label, or ChEMBL without a label mechanism), then per gene: top tissue + nTPM "measured by HPA", ratio to the
  second, HPA's classification in quotes, the other detected tissues with values. Portuguese tissue names and prepositions are
  hand-written in `prototype/terms_pt.json` (`tissues`, `tissues_in`).
- **Adverse effects in three separate layers:** label (established), off-target × tissue (hypothesis),
  FAERS (reports, never causation).
- **A failing source becomes a warning, not a crash.**
- **v1 = the 20 drugs in `data/drugs.json`.** No on-demand drugs, no doses, no DrugBank (license).

## Technical notes
- All HTTP goes through `bula.http.Fetcher` (`HttpFetcher` in production, `FakeFetcher` in tests).
  Never call httpx directly from a source client.
- Tests run offline from real recorded responses in `tests/fixtures/` (edits documented in its README).
  When adding a source, record a real response first, then write the client and the test.
- **Text is generated in GitHub Actions**, not in cloud sessions: they refuse Claude API keys of another
  organization (403 "Access restricted by network policy"). Workflow `write-pages.yml` runs `python -m bula.batch`
  with the repository secret `BULA_ANTHROPIC_API_KEY`; the result is the `out` artifact.
- `scripts/check_sources.py` hits the live APIs (no cache). Run it after changing a client.
- Open Targets (GraphQL, POST only) is validated live and on in `collect`. ChEMBL indications use EFO IDs,
  Open Targets uses MONDO: match through `obsoleteTerms` / `dbXRefs` and show both disease names.
- `prototype/render_page.py` renders one static page per drug from `out/<drug>.facts.json` into `out/pages/<drug>/`.
  Hand-written Portuguese terms and the tissue → UBERON map live in `prototype/*.json` (Clarisse reviews them).
- Anthropic Python SDK for the writing step. Model from env var `MODEL`. `response.content` is a list
  of blocks: read them by `block.type`, never assume `content[0]` is text.

## Safety rules (never break these)
- **Never read, print, edit or commit `.env`.** `.env.example` keeps placeholders only.
- Never commit `.venv/`, `.vscode/`, `.cache/`, `out/` or anything with credentials.
- **Ask before pushing to `main`**, before deleting files, and before adding a new dependency.
- API keys go in the cloud environment's **network secrets**, never in plain environment variables or files.
  Exception (01/12/2026): the Claude API key cannot be a network secret, so it is the `BULA_ANTHROPIC_API_KEY`
  variable of the personal cloud environment `bula-cientifica` (used only by this project). Never print it.
  Not `ANTHROPIC_API_KEY`: the cloud session reserves that name and does not pass it to commands, and it sets
  `ANTHROPIC_BASE_URL` for itself, so `bula.writing.pipeline.make_client` sets the API address explicitly.
- Be polite with public APIs: keep the cache on, no parallel hammering.

## Git
- Small, frequent commits, one idea per commit, imperative English messages
  (e.g. `Add Reactome pathways client`). The history is part of the portfolio.
- Never commit straight to `main`. Work on a branch per task and open a pull request;
  Clarisse reviews and merges it on GitHub. The PR history shows her review of every change.
- Remote: `origin` = github.com/clarisse-lima/bula-cientifica (public).
- The first commit (data layer) was written by Claude in a claude.ai chat, outside Claude Code.

## Roadmap (update the checkboxes as we go)
- [x] Validate sources with losartan (ChEMBL, AlphaFold, Reactome, HPA, openFDA)
- [x] Data layer: source clients, Fact model, `collect`, offline tests, live smoke script
- [x] Run `pytest` and `scripts/check_sources.py` in the cloud session; fix drug names that fail
- [x] Validate Open Targets live and turn it on
- [x] HPA full tissue profile (consensus table) for the body map
- [ ] Collect all 20 drugs; review warnings with Clarisse
- [x] Writing step: prompt + structured output with fact citations (core) — code and offline tests; first live run needs `BULA_ANTHROPIC_API_KEY`
- [x] Validation step: reject uncited / unsupported sentences (core) — deterministic rules + judge model
- [ ] Eval: gold set for 20 drugs + metrics in the README (core) — automatic metrics + judge-vs-author on a 30-sentence ibuprofen sample done; per-drug gold checks and more drugs next
- [ ] Interactions: FDA CYP substrates/inhibitors table
- [x] Page prototype (`prototype/`): 3Dmol.js viewer, EBI anatomogram body map, all sections in one page
- [ ] Frontend: final site (decide 3Dmol.js vs Mol*), Reactome diagram
- [ ] Portuguese disease and pathway names from a sourced translation (DeCS/BIREME?)
- [ ] Sourced lay definitions of technical terms (author-reviewed glossary or DeCS scope notes)
- [x] Tissue section written by code from HPA facts (01/12/2026): no unsourced opening sentence, covers every
      tissue in the profile (endometrium included), map intensity proportional to nTPM
- [x] Deploy with a live link (GitHub Pages, 01/12/2026)
- [ ] README complete: demo GIF, architecture diagram, technical decisions, eval results, limitations
