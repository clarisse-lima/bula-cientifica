# bula-cientifica — Scope (v1, draft)

> Working name. Final repo name still open.

## Status (30/11/2026)
Running in parallel with lead-agent (lead-agent stays the priority).
- Done: data layer (steps 1–2): source clients with cache and retries, Fact model, `collect` for one drug,
  24 offline tests with recorded responses, live smoke script `scripts/check_sources.py`.
- Checked in the cloud session: 26 tests pass, all 20 drug names resolve in ChEMBL, every source answers live
  (27/27 in `scripts/check_sources.py`). Open Targets fixed (EFO → MONDO) and turned on.
- Then: step 3 (writing from facts, prompts) and evals — core work, done by Clarisse with explanations.

## Problem
A drug leaflet (bula) lists *what* a medicine does, but never *why*: why it works for its indication,
why it causes a given side effect, why it interacts with another drug. The scientific answer exists,
but it is scattered across a dozen databases and thousands of papers that students, pharmacists and
curious patients will never cross-reference by hand.

## Goal
An interactive "scientific leaflet": for each medicine, a page that explains and *shows* its full
mechanism of action, from the molecule to the body, in text and visuals, with every claim linked
to its source.

## What a page contains (v1) and where each part comes from

| Section | What it shows | Source |
|-|-|-|
| 1. Identity | Brand name (BR) → active ingredient, drug class | ANVISA open data (registered medicines, includes active ingredient); v1 uses a curated mapping in `data/drugs.json` |
| 2. Mechanism of action | Primary target(s) and action type (inhibitor, agonist...), the target protein in 3D with the binding site highlighted, the pathway it changes | ChEMBL (mechanisms), AlphaFold DB + PDBe ligand-bound structures when available (Mol* viewer), Reactome (pathways) |
| 3. Indications and why it fits | Approved indications + the chain "drug → target → pathway → disease" that explains why it works | ChEMBL (drug indications), Open Targets (target–disease evidence) |
| 4. Where it acts in the body | Tissues where each target is expressed, on a body map | Human Protein Atlas |
| 5. Adverse effects | Three kinds of evidence, always shown separately: (a) established effects from the label; (b) mechanistic hypotheses: off-targets × tissue expression; (c) reporting signal (number of reports, never presented as causation) | openFDA drug labels, ChEMBL bioactivity (off-targets), openFDA FAERS |
| 6. Interactions | Mechanism of pharmacokinetic interactions (shared CYP enzymes / transporters: who inhibits, who depends on it) + label interaction text | FDA table of substrates/inhibitors/inducers, openFDA labels |
| 7. Evidence | Key papers + literature-derived residue annotations on the protein | Europe PMC, AlphaFold DB residue annotations (Oct 2026) |

## Architecture: compile, don't chat
1. **Fetch**: one client per source; results cached. *(done)*
2. **Normalize**: everything becomes a JSON of *facts*, each with a source ID and URL. *(done)*
3. **Write**: the LLM writes the text sections using *only* those facts; every sentence cites fact IDs.
4. **Validate**: sentences without a valid citation are rejected; unsupported-claim check.
5. **Store and render**: pages are generated in batch, reviewed, and served. The frontend only renders.
6. (v2) Grounded chat "ask about this medicine", answering only from the page's facts.

The same data layer (steps 1–2) is reused by **mcp-server** (portfolio project 4).

### Source hierarchy
1. Curated structured databases (ChEMBL, Open Targets, HPA, Reactome, AlphaFold DB, openFDA, ANVISA): the backbone of every page.
2. Peer-reviewed literature (Europe PMC): further reading in v1; may add or contest mechanisms from v2.
3. General web: never the only source of a claim.

### Decision (30/11/2026): ChEMBL is the single source of truth for mechanism of action in v1
- The mechanism section shows exactly what ChEMBL records: every distinct mechanism, with its references.
  When ChEMBL has several mechanisms (paracetamol: 3), all are shown; none is dropped.
- Update (01/12/2026): ChEMBL records the same mechanism once per salt or form (clopidogrel: 4 records,
  amlodipine: 3, ibuprofen: 3). Records with the same mechanism, action type and target are merged into one
  fact, which keeps every record ID, every form and the union of the references. Different mechanisms are
  never merged.
- Why: one source = consistent, reproducible pages, and an automatic eval (target correctness vs ChEMBL).
- Trade-off: ChEMBL can lag behind the literature (e.g. dipirona: only COX recorded, while papers discuss
  other pathways). Mitigation: the section is labelled "Mecanismo segundo o ChEMBL", with a link to the record.
- v2: mechanisms proposed in the literature but absent from ChEMBL, shown separately as "under discussion".

### Decision (30/11/2026): "why it works" uses only independent evidence from Open Targets
- Open Targets "clinical" evidence comes from drugs already used for the disease. Using it to explain why a
  drug works for that disease is circular, so it never counts as support.
- Independent evidence types: genetic association, genetic literature, animal model, literature.
  "Literature" is automated text mining (Europe PMC) and is always labelled as such.
- Each Open Targets fact keeps the two groups apart (`independent_evidence`, `clinical_evidence`). The overall
  Open Targets score mixes both, so it is never used as support either.
- Three evidence levels per link (`evidence_level`), strongest present wins, no minimum score (above zero only
  means "evidence of this type exists"):
  - `genetic_experimental`: genetic association, genetic literature or animal model;
  - `literature_only`: only literature; always shown with the note that it rests only on automated text mining;
  - `clinical_only`: only clinical evidence; never presented as an explanation.
  A link with none of these (only excluded or unclassified types) gets no level and is not shown in
  "why it works". On 30/11/2026, across the
  20 drugs: 57 genetic/experimental, 245 literature only, 114 clinical only, 0 without a level.
- `rna_expression` (seen in 5 links on 30/11/2026: ibuprofeno, metformina, prednisona, salbutamol) is left
  out for now: stored apart as `excluded_evidence`, it counts as neither independent nor clinical.
- Any other evidence type is left unclassified and raises a warning in `collect`; the author decides.

## Source validation (losartan, 30/11/2026)
| Source | Result |
|-|-|
| ChEMBL molecule → parent | OK. LOSARTAN = CHEMBL191 |
| ChEMBL mechanism | OK, by parent. Record stored under LOSARTAN POTASSIUM (CHEMBL995); 1 ref (DailyMed) |
| ChEMBL indications (phase 4) | OK. 6: hypertension, proteinuria, cardiovascular disease, kidney disease, stroke, CKD |
| ChEMBL target | OK. CHEMBL227 → UniProt P30556 (AGTR1); xrefs list experimental PDB structures (4YAY, 4ZUD...) → candidates for ligand-bound views |
| AlphaFold DB (new schema) | OK. AF-P30556-F1 v6, mean pLDDT 82.3, ~12% very low confidence |
| Reactome | OK. 4 pathways incl. "G alpha (q) signalling events" |
| Human Protein Atlas | OK, but see edge case "tissue enhanced" below |
| openFDA labels | OK. Phrase search matches salts; sort by date works; combination labels appear (filtered out) |
| Open Targets | GET → HTTP 500; GraphQL needs POST. Validated live 30/11/2026 after fixing the EFO → MONDO ID mismatch (see edge cases); on in `collect` |

## v1 drug set (20, chosen to interact with each other)
losartana, enalapril, anlodipino, atorvastatina, sinvastatina, metformina, omeprazol, clopidogrel,
varfarina, ibuprofeno, dipirona, paracetamol, amoxicilina, claritromicina, sertralina, fluoxetina,
loratadina, salbutamol, levotiroxina, prednisona.

Built-in interaction stories: omeprazol × clopidogrel (CYP2C19), sinvastatina × claritromicina (CYP3A4),
varfarina × ibuprofeno, fluoxetina × other CYP2D6 drugs.

## Out of scope (v1)
- Doses, posology, or any personal recommendation
- A clinical interaction *checker* (v1 explains mechanisms; it does not clear combinations)
- Any medicine on demand (v1 = the curated 20; on-demand pages are v2, labelled "not reviewed")
- Mechanisms from the literature that ChEMBL does not record (v2)
- Custom animations (v1 visuals: 3D protein, body map, pathway diagram)
- Parsing Brazilian leaflet PDFs (v2)
- DrugBank (license does not fit a public app)

## Edge cases (from real pharmacy experience and first data checks)
- **Dipirona**: widely used in Brazil, not approved in the US → no FDA label; page must degrade gracefully
- **Parent vs child IDs in ChEMBL** (checked 30/11/2026): mechanisms can be stored under a salt or other form
  (losartan → LOSARTAN POTASSIUM; dipirona → DIPYRONE CHEMBL3989803, parent METAMIZOLE CHEMBL461522).
  Always resolve the parent and query by `parent_molecule_chembl_id`
- **Multiple mechanism records** (checked 30/11/2026): paracetamol has 3 in ChEMBL
  (COX inhibition, FAAH, TRPV1 via the metabolite AM404). Show all three
- **Same mechanism once per salt** (checked 01/12/2026): 6 of the 20 drugs repeat one mechanism per salt or
  form (anlodipino, clopidogrel, ibuprofeno, omeprazol, varfarina, salbutamol). Merged into one fact
- **Reference quality inside curated data**: some ChEMBL mechanism references are Wikipedia →
  show PubMed references first and label the rest
- **"Tissue enhanced" ≠ "where the drug acts"** (checked 30/11/2026): HPA marks AGTR1 as enhanced in liver
  and placenta, while losartan acts on vessels, adrenal gland and kidney. The text must never turn this
  field into "acts in the liver". The body map uses the full consensus profile (51 tissues incl. skin, stomach and endometrium, nTPM), stored as a
  separate fact, with HPA's own cutoff (nTPM ≥ 1 = detected) and no custom bands (decided 30/11/2026).
  Updated 01/12/2026: the tissue text is written by code from these facts (top tissue with nTPM, ratio to the
  second, HPA's classification quoted in HPA's words, the other detected tissues with values), opening with
  the "may act, not acts" warning and a link to "Como funciona" for where the drug acts, and the map paints detected tissues with intensity proportional to nTPM
- **Many labels per drug** (161–164 for losartan, one per manufacturer, plus combinations). Rule (01/12/2026):
  single-ingredient prescription label for the drug's main route (`fda_route`: oral, inhalation for salbutamol),
  current label format first, then the most recent; any route as a last resort, with a warning
- **Main route matters**: sorting by date alone picked intravenous ibuprofen (Caldolor)
- **Paracetamol uses the over-the-counter label** (decision 01/12/2026): in the US oral acetaminophen is sold
  over the counter, so there is no oral prescription label. `fda_product_type: HUMAN OTC DRUG` picks the oral
  "Drug Facts" label: purpose, uses, warnings, do not use, ask a doctor, stop use, pregnancy or breast-feeding.
  It has no mechanism section (ChEMBL covers it). Its warnings quote a daily maximum: never turn it into a dose
- **Two label formats**: older labels have no mechanism section (all 91 oral ibuprofen labels); the mechanism is
  read from "clinical pharmacology", and warnings + precautions are joined. In current labels lactation often
  sits only inside section 8 ("8.2 Lactation"), so it is cut out of that section
- **Mislabelled FDA fields** (checked 01/12/2026): for claritromicina (and paracetamol's IV label), openFDA's
  `nursing_mothers` field holds "8.3 Females and Males of Reproductive Potential", not lactation. Undecided: how to catch this
- **Approved uses = the label's** (decision 01/12/2026): the "para que serve" section lists the label's uses;
  ChEMBL indications only when there is no label (dipirona), named as ChEMBL's. ChEMBL lists uses a Brazilian
  reader would not recognise (ibuprofen: cardiovascular disease, vaginal inflammation)
- **Older labels mix mechanism and pharmacokinetics** in "clinical pharmacology": it feeds both sections, and
  each keeps only its part
- **No definition without a source** (decision 01/12/2026): lay definitions of technical terms are rejected unless
  a fact provides them. Future source: a glossary reviewed by the author, or DeCS scope notes
- **Half-life is not a dose** (decision 01/12/2026): half-life and time to peak may appear in the pharmacokinetics
  section; amounts, concentrations and schedules may not
- **Leaflet sections read from the FDA label**: indications, mechanism, boxed warning, contraindications,
  warnings and precautions, adverse reactions, interactions, pregnancy, lactation, pediatric use, geriatric
  use, pharmacokinetics, overdose. Never dosing. Overdose text can quote amounts: never turn them into doses
- **Prodrugs** (clopidogrel, enalapril, prednisona, sinvastatina, omeprazol, and losartana's active metabolite):
  the active molecule ≠ what is swallowed
- **Non-human targets** (amoxicilina, claritromicina → bacterial proteins; AlphaFold DB has them too; no human tissue map)
- **Hormone replacement** (levotiroxina): "target" is the natural hormone's receptor
- **Name mismatch** PT ↔ EN and salts (losartana potássica → losartan potassium; salbutamol → ALBUTEROL;
  paracetamol → ACETAMINOPHEN)
- **Combination products** (one brand, several active ingredients)
- **Disease IDs differ between ChEMBL and Open Targets** (checked 30/11/2026): ChEMBL indications use EFO
  (hypertension EFO:0000537), Open Targets uses MONDO (hypertensive disorder MONDO_0005044). Match through the
  MONDO record's `obsoleteTerms` / `dbXRefs`; the page shows both names and says the link is an ontology mapping
- **Low-confidence regions** of the AlphaFold model: show the confidence, never hide it
- **Reports ≠ causation**: FAERS counts always labelled as reports

## Safety and framing
Educational and scientific content, not medical advice. No doses. Every claim sourced.
Visible disclaimer. The gold set is reviewed by a pharmacist (the author).

## Evals
- Gold set: 20 drugs × fixed checks, written and reviewed by the author
- Target correctness vs ChEMBL mechanisms (every ChEMBL record present, nothing added)
- Citation coverage: % of sentences with a valid source
- Rejection rate by reason (no_citation, unknown_citation, fact_not_in_section, dose), from the validation report
- Judge vs author: blind review of a fixed sample (`eval/samples`, labels in `eval/gold`); criterion "does the cited
  fact say it?" (decision 01/12/2026). Ibuprofen v1: 93% agreement, 2 of 4 unsupported sentences missed, 0 too strict
- Unsupported-claim rate (LLM judge + manual sample). The judge runs in the pipeline (`writing/judge.py`); the eval
  measures how often it is right against the author's review of a sample
- Tissue claims: no sentence presents "tissue enhanced" as "where the drug acts"
- Circularity: no "why it works" sentence is supported only by Open Targets clinical evidence (or by the
  overall score, which includes it); a `clinical_only` link is never presented as an explanation
- Evidence level wording: every sentence built on a `literature_only` link carries the text-mining note, and
  no sentence presents a `literature_only` link with the strength of a `genetic_experimental` one; no "why it works"
  sentence cites a link without an evidence level
- Cost and time per generated page
All numbers in the README.

## Stack
Python (httpx, pydantic), Anthropic SDK (structured outputs / tool calling, no agent framework),
Postgres/Supabase (or JSON files in v1), FastAPI, pytest, GitHub Actions.
Frontend kept light: Mol* (pdbe-molstar web component) + SVG body map + Reactome diagram.

## Timeline
Started in parallel on 30/11/2026 (data layer). Original slot: weeks 8–11 shared with mcp-server:
- Week 8: data layer + 5 drugs end to end (data layer already done)
- Week 9: text generation + evals
- Week 10: frontend + all 20 drugs
- Week 11: mcp-server exposing the same data layer
