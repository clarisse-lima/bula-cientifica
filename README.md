# bula-cientifica

**An interactive scientific drug leaflet. For each medicine it explains how the drug works, from the
molecule to the body, in text and visuals, and every sentence is linked to the source that supports it.**

![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Anthropic API](https://img.shields.io/badge/LLM-Claude%20API-d97757)
![Educational](https://img.shields.io/badge/content-educational%2C%20not%20medical%20advice-lightgrey)

A drug leaflet says *what* a medicine does, never *why*: why it works for its indication, why it causes a
given side effect, why it interacts with another drug. The scientific answer exists, but it is spread
across a dozen databases that students, pharmacists and curious patients will never cross-reference by hand.
This project compiles it into one page per drug, in Portuguese, with the target protein in 3D and a body map
of where that target is expressed.

Built by a pharmacist who now builds AI systems. The domain rules below come from reviewing the output the
way a pharmacist would.

**Live site: [clarisse-lima.github.io/bula-cientifica](https://clarisse-lima.github.io/bula-cientifica/)** (5 drugs so far)

[![Body map on the omeprazol page: the target gene ATP4A is measured at 780 nTPM in the stomach, about 80 times the next tissue](docs/page.png)](https://clarisse-lima.github.io/bula-cientifica/omeprazol/)

*The omeprazol page: where its target's gene is measured in the body (Human Protein Atlas), with every value and its source.*

## Highlights
- **Grounded generation, not a chatbot.** Six open scientific sources are normalized into *facts* with
  stable IDs. The model writes each page section only from the facts it receives, and every sentence
  must cite them.
- **Two validation layers.** Code rejects sentences with missing or invalid citations or any dose. Then an
  LLM judge checks each sentence against the facts it cites, and only fully supported sentences reach the page.
- **Pharmacology rules built into the pipeline.** Clinical evidence is never used to explain why a drug works,
  because that reasoning would be circular. Tissue expression is never written as "where the drug acts".
  The leaflet comes from the label for the route people actually use.
- **Cost-aware.** Fact IDs become short aliases, the system prompt is cached, and each cited fact goes to
  the judge once per section. The judge change alone cut its cost by about ten times.
- **Measured, not assumed.** Across 5 drugs and 396 sentences: every ChEMBL mechanism cited, zero doses,
  zero misleading tissue claims, about US$ 0.50 per page. The judge is itself evaluated against a
  pharmacist's blind review: it agrees on 28 of 30 sentences, but caught only 2 of the 4 unsupported ones,
  so catching more of those is the next goal.
- **116 offline tests**, run on every pull request, that replay real recorded API responses, plus a live check of every source.

## How it works

```mermaid
flowchart LR
    S[(ChEMBL · Open Targets<br/>AlphaFold DB · Reactome<br/>Human Protein Atlas · openFDA)] --> F[Fetcher<br/>cache · retries]
    F --> N[Facts<br/>stable IDs + source URL]
    N --> B[Section briefs<br/>only the facts each section may use]
    B --> W[Writer · Claude<br/>structured output,<br/>each sentence cites facts]
    W --> V{Code rules<br/>citations · doses}
    V -- rejected --> X[Report with reason]
    V --> J{Judge · Claude<br/>supported?}
    J -- partial / unsupported --> X
    J -- supported --> P[Validated sections]
    P --> R[Static page<br/>3D protein · body map]
    P --> E[Evaluation<br/>no model call]
```

| What the page shows | Source |
|-|-|
| Mechanism of action, targets | ChEMBL (single source of truth for mechanism in v1) |
| Approved uses | FDA label, or ChEMBL indications when there is no label (dipirona) |
| Why it works for that use | Open Targets target–disease evidence, independent evidence only |
| Target in 3D, with model confidence | AlphaFold DB, and drug-bound structures from PDBe |
| Pathways | Reactome |
| Where the target is expressed | Human Protein Atlas (consensus RNA, all tissues) |
| Leaflet sections except dosing | openFDA drug labels |
| Body map drawing | EBI Expression Atlas anatomogram (CC BY 4.0) |

## Status
| Step | State |
|-|-|
| Fetch and normalize facts from 6 sources | Done; all 20 drugs in `data/drugs.json` resolve in ChEMBL |
| Write sections in Portuguese from facts | Done for 5 drugs (396 sentences) |
| Validate: code rules + judge | Done |
| Evaluation | Done: automatic metrics for 5 drugs; judge checked against the author's review (first 30 sentences) |
| Page prototype: 3D viewer, body map, every section | Done (`prototype/`) |
| Live site | 5 drugs published on GitHub Pages, with a home page listing them |
| Next | The other 15 drugs |

## Run it locally (Windows / PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

pytest                                  # offline tests with recorded responses
python scripts/check_sources.py         # live check: do the APIs still answer as expected?
python -m bula.collect losartana        # collect facts -> out/losartana.facts.json
python prototype/render_page.py losartana             # prototype page -> out/pages/losartana/
python -m bula.evaluation               # automatic eval over saved outputs (no model call)
python -m bula.challenge --dry-run      # judge challenge set: shows the calls (without --dry-run it calls the model)
python -m http.server --directory out/pages/losartana 8000   # open http://localhost:8000
```

## Technical decisions
What I chose, what I rejected and why. Most of these came from reviewing real output as a pharmacist.

- **Compile, don't chat.** Pages are generated in batch and reviewed, not answered live.
- **ChEMBL is the single source of truth for mechanism of action (v1).** Consistent pages and an
  automatic eval. Trade-off: ChEMBL can lag behind the literature; the section says "according to ChEMBL".
- **One mechanism per mechanism, not per salt.** ChEMBL records the same mechanism once for each salt or
  form, so the clopidogrel page would say "P2Y12 antagonist" four times. Records with the same mechanism,
  action type and target become one fact that keeps all the record IDs and references. Mechanisms that
  are really different stay apart: paracetamol still shows three.
- **Always query ChEMBL by parent molecule.** Mechanisms can be recorded under a salt or another form
  (losartan → losartan potassium; dipirona → dipyrone, parent metamizole).
- **A failing source becomes a warning, not a crash.** A page with a known gap is still useful.
- **Writing: one call per section, sentences that cite facts, no free text to parse.** Each section of the
  page (how it works, why it works, where the target is, adverse effects, interactions, precautions,
  pharmacokinetics) is written in its own call and receives only the facts it may use, so it cannot lean
  on anything else. The answer is structured: a list of sentences, each with the facts it rests on. The
  model sees short aliases (F1, F2...) instead of long fact IDs, which the code maps back; an alias that
  does not exist is caught as an invalid citation. Clinical-only evidence links are not even sent to the
  writer: they can never explain why a drug works, so the safest rule is not to offer them.
- **Approved uses come from the label, not from ChEMBL.** ChEMBL lists 21 indications for ibuprofen,
  including "cardiovascular disease" and "vaginal inflammation", which no Brazilian reader would recognise
  as uses of ibuprofen. The page lists what the label says. ChEMBL indications are used only when a drug
  has no label (dipirona), and then the text says where they come from. Evidence links appear only for a
  use the label lists.
- **The first live text was reviewed by a pharmacist, and the prompt learned from it.** The writer now
  applies its rules without describing them to the reader, paraphrases without adding conclusions of its
  own, and leaves out generic label advice ("weigh benefits and risks") while keeping specific warnings.
  It also drops label comparisons a lay reader could misread: ibuprofen's label says its mechanism in
  menstrual cramps is "to inhibit prostaglandin synthesis rather than simply to provide analgesia", but
  blocking prostaglandins is exactly how it relieves pain, so the page says what the drug does instead.
- **A judge checks every sentence against the facts it cites.** Code can check that a citation exists, not
  that it says what the sentence says. After the code rules, a second call reads each section's sentences
  and the facts they cite, and decides per sentence: supported, partial or unsupported. Only supported
  sentences reach the page; a partly supported sentence still has an unsourced part, so it goes too. If the
  judge gives no verdict, the sentence is dropped. On ibuprofen it caught a sentence that added "prostaglandins
  take part in kidney function", which the label does not say. Each cited fact is shown once per section:
  repeating long label texts for every sentence cost ten times more for the same verdicts.
- **Evaluation reads saved outputs and uses me as the reference, not another model.** The automatic part
  costs nothing: it reads what the pipeline saved and measures the rejection rate by reason, whether every
  ChEMBL mechanism is cited, whether the tissue section ever says the drug "acts" somewhere or names a tissue
  where the target is not detected, doses left in the text, and cost per page. Whether the judge is right
  cannot be measured by a second model judging the first; that would be circular and cost money. So the
  judge is measured against my own review of a sample of sentences.
- **Agreement alone flatters the judge, so I report what it catches.** 26 of the 30 sentences I reviewed were
  fine, so a judge that approved everything would already agree with me on 87%. Next to that, 93% says little.
  The error that matters is an unsupported sentence reaching the page, so the main number is the catch rate:
  of the sentences I marked as not supported, how many the judge removed. It comes with a 95% interval
  (Wilson), because with 4 bad sentences the range is wide and hiding that would be misleading.
- **Wrong sentences made on purpose, to measure the judge with a known answer.** Real output has too few bad
  sentences to measure what the judge misses. So I start from sentences I had already approved and break each
  one in a known way: flip the meaning, change a number, turn a "may" into a certainty, swap a drug or a disease,
  or add something the cited text does not say, even if it is true. The alternative was to review hundreds of real
  sentences until enough errors turned up. The judge sees the broken sentences mixed with good ones, one call per
  section as in the pipeline, and never two versions of the same sentence, because the contrast would give the
  answer away. Sentences that are faithful but leave out a caution are reported apart, because today the judge is
  not asked about what is missing. The limit: these errors are ones we thought of, and real ones can be subtler.
- **The reference for "supported" is what the cited fact says, not what is true.** When I first reviewed the
  judge's sample I marked three sentences as supported because, as a pharmacist, I knew they were right
  (what primary dysmenorrhea is, what prostaglandins do). But the project's rule is that every claim has a
  source, so the question is "does the cited fact say this?". Under that criterion the judge was right
  about two sentences I had let through.
- **No definition without a source.** On ibuprofen the judge rejected two helpful lay explanations
  ("primary dysmenorrhea, that is, menstrual cramps with no other disease behind them"; "prostaglandins
  take part in pain and inflammation"). Both are true, but nothing in the project's sources says them, and
  the rule is that every claim on the page has a source. So the writer is told not to define terms beyond
  what the facts say. Definitions will come from a source of their own: a glossary I review, or DeCS.
- **Validation rejects sentences, not sections.** Before a sentence reaches the page, code checks it: it
  must cite at least one fact, every citation must exist and belong to that section, and it must not
  state a dose or a dosing schedule ("400 mg", "a cada 8 horas"). A failing sentence is dropped and
  reported with its reason; the good sentences around it stay. Throwing away a whole section for one bad
  sentence would waste good text. The risk is a gap in the reasoning, which a rewrite of only the
  rejected sentences can fix later. Whether a cited fact really supports its sentence is a judgement
  code cannot make: that is the judge's job (below).
- **The leaflet comes from the label of the form people actually use.** Taking the most recent FDA label
  gave ibuprofen the intravenous product, whose adverse effects and interactions are not those of a tablet.
  Each drug now has a main route (oral, inhalation for salbutamol) and the label must match it. Many
  generic labels still use the older format, with no mechanism section, so I accept both formats and
  prefer the current one. The page shows every leaflet section the label has, except dosing. Paracetamol
  is the exception to "prescription label": in the US the oral form is sold over the counter, so its page
  uses the over-the-counter "Drug Facts" label, which is shorter but is the product people actually take.
- **Injected fetcher.** One place for timeouts, retries (5xx/429) and the disk cache; tests run offline.
- **"Tissue enhanced" is not "where the drug acts".** AGTR1 is enhanced in liver and placenta, but
  losartan acts on vessels, adrenal gland and kidney. The page must not confuse the two. So HPA gives
  two separate facts: the classification ("tissue enhanced") and the measured RNA level in all 51 tissues
  (consensus nTPM), which feeds the body map. "Detected" is HPA's own cutoff, nTPM ≥ 1, and I still use no
  low / medium / high bands of my own.
  *Updated 01/12/2026:* the section "Onde o alvo está no corpo" is now written by code, not by the model.
  It is numbers and lists, so code gives every value exactly as HPA has it, for free. For each target gene it
  says which tissue has the highest level and its nTPM, how many times it is the second one, HPA's
  classification in HPA's own words (in quotes, e.g. "Tissue enhanced"), and the other detected tissues from
  highest to lowest with their values. Each sentence cites the HPA fact it comes from, and the first one says
  the level was "measured by HPA". The warning that having the RNA in a tissue shows where the drug *may* act,
  not where it acts, comes **before** any number, and it links to "Como funciona", which is where the page says
  where the drug acts according to the label (or to ChEMBL when the label has no mechanism section, as with
  paracetamol's over-the-counter label). At the end of the text the warning was not enough: reading "the
  highest level of AGTR1 is in the placenta" first, a lay reader could still conclude that losartan acts there. On 30/11 I had
  decided not to rank tissues because a ranking suggests a clinical meaning: the adrenal gland (34) and the
  kidney (17) are far below the liver (90) for AGTR1, yet that is where losartan acts. I changed my mind
  because hiding the numbers does not prevent that misreading; showing the real values, with HPA's
  classification in its own words and the warning, is more honest than a vague text. The body map now
  paints each detected tissue with intensity proportional to its nTPM (relative to the gene's highest
  tissue, with a small floor so 1 nTPM stays distinguishable from "not detected", which stays grey).
- **Open Targets indications are matched through the ontology mapping, and both names are shown.**
  ChEMBL still records indications with EFO IDs (hypertension = EFO:0000537), but Open Targets moved
  most diseases to MONDO (hypertensive disorder = MONDO_0005044), so a plain ID comparison found nothing.
  I match by the same ID first, then by the old ID that the MONDO record keeps (`obsoleteTerms`), then
  by EFO or MeSH cross-references, and keep only the best match. The two names are not always the same
  concept to a pharmacist ("hypertension" vs "hypertensive disorder"), so the page shows both and says
  the link comes from an ontology mapping. There is one fact per (disease, ChEMBL indication) pair, so when two
  indications map to the same disease each one keeps its own fact, and every citation points to one link.
- **"Why it works" never leans on clinical evidence.** In Open Targets, "clinical" evidence comes from
  drugs already used for the disease, so citing it to explain why a drug works for that disease is
  circular: it is the conclusion used as the proof. I count as independent only genetic association,
  genetic literature, animal model and literature, and I label literature as what it is in Open Targets:
  automated text mining, not a curated review. RNA expression is left out for now: it counts for nothing.
  I do not classify new evidence types by default: if Open Targets returns another one, `collect` warns and
  I decide.
- **Three levels of evidence, not "independent: yes/no".** A link backed by genetics or an animal model is
  not the same as a link that only shows up in text-mined papers, and the page should not say both the same
  way. Each link gets the strongest level it has: genetic/experimental (genetic association, genetic
  literature, animal model), literature only (always shown with a note that it rests only on automated text
  mining) or clinical only (never used as an explanation). There is no minimum score: any minimum I picked
  would be arbitrary, so a type either has evidence or it does not. A link that fits none of the three
  levels (only evidence types I left out or have not classified yet) does not appear in "why it works".

## Evaluation
`python -m bula.evaluation` reads what the pipeline saved and calls no model, so it costs nothing. It measures:

- **Rejection rate by reason**: how often the writer breaks a rule, and which one.
- **Mechanism coverage**: every distinct ChEMBL mechanism must be cited, and none may be dropped.
- **Tissue claims**: the tissue section must never say the drug "acts" somewhere, and must never name a tissue
  where no target gene is detected.
- **Doses**: accepted sentences with a dose must be zero.
- **Cost**: tokens and US$ per page.

Whether the judge is right is measured against my own review of a sample of sentences, not against another model.

| Drug | Sentences | Rejected (by reason) | Mechanisms cited | Tissue problems | Doses | Cost per page | Model | Date |
|-|-|-|-|-|-|-|-|-|
| clopidogrel | 87 | 0 (0%) | 1/1 | 0 | 0 | US$ 0.45 | claude-opus-5-5 | 2026-12-01 |
| ibuprofeno | 83 | 0 (0%) | 1/1 | 0 | 0 | US$ 0.59 | claude-opus-5-5 | 2026-12-01 |
| losartana | 73 | 0 (0%) | 1/1 | 0 | 0 | US$ 0.46 | claude-opus-5-5 | 2026-12-01 |
| omeprazol | 102 | 0 (0%) | 1/1 | 0 | 0 | US$ 0.68 | claude-opus-5-5 | 2026-12-01 |
| paracetamol | 25 | 0 (0%) | 3/3 | 0 | 0 | US$ 0.16 | claude-opus-5-5 | 2026-12-01 |

Five drugs, 370 model-written sentences, US$ 2.34 in total (writer + judge). Since 01/12/2026 the tissue
section is written by code, so it is left out of the sentence counts, the rejection rate and the cost, but it is
still checked for tissue problems. The sentences the judge had rejected in these runs were all in the old
model-written tissue section, so none is left. All five cite every ChEMBL mechanism; no sentence says the drug
"acts" in a tissue or names a tissue where its target is not detected, and no dose reached the text.

**Judge agreement with the author's review** (blind review of a fixed sample: `eval/samples/ibuprofeno-judge-v1.json`,
labels in `eval/gold/`, criterion "does the cited fact say it?"):

| Sample | Sentences reviewed | Unsupported sentences caught (95% CI) | Supported sentences removed | Agreement (95% CI) | Agreement if it approved everything |
|-|-|-|-|-|-|
| ibuprofeno v1 | 30 | 2 of 4 (15%–85%) | 0 of 26 | 93% (79%–98%) | 87% |

What the judge missed: one sentence that added an unsourced explanation ("prostaglandins take part in kidney
function"), and one that was faithful to its fact but misleading alone: it said short studies showed no effect
of ibuprofen on clotting in people taking warfarin, without the caution that follows in the label. The judge
checks whether the fact supports the sentence; it does not check what a sentence leaves out.

The sample comes from an earlier ibuprofen run, reviewed before the 2026-12-01 texts above. Thirty sentences from one
drug are a first reading, not an estimate. The sample also includes every sentence the judge rejected but only part
of those it approved, so the real catch rate may be lower than the one in the table.

## Known limitations
- v1 covers a curated set of 20 drugs. Drugs on demand would need a review step first.
- ChEMBL can lag behind the literature. Dipirona, for example, only has COX recorded. Mechanisms
  discussed in papers but absent from ChEMBL are planned as a separate "under discussion" block.
- Interactions show the label text only. The mechanism of pharmacokinetic interactions (shared CYP
  enzymes) is planned from the FDA substrate and inhibitor tables.
- Adverse-event reports (FAERS) and literature (Europe PMC) are not connected yet.
- Portuguese names for tissues and mechanisms are hand-written and still under review. Disease and
  pathway names are not translated from a sourced vocabulary yet.
- Pages without generated text fall back to the FDA label in English.
- The judge checks whether a fact supports a sentence, not what the sentence leaves out (the warfarin case
  above), so every page still needs a pharmacist's review before it is published.

## Roadmap
- [x] Data layer: 6 source clients, Fact model, offline tests, live source check
- [x] Writing step with fact citations, code validation and a judge
- [x] Automatic evaluation and page prototype
- [x] Five drugs generated and evaluated; results published
- [x] Judge measured against the author's review (first sample: ibuprofen)
- [ ] The other 15 drugs
- [ ] Interactions through CYP enzymes and transporters
- [ ] Sourced Portuguese vocabulary (DeCS) and glossary
- [x] Live link (GitHub Pages)
- [ ] Final site design
- [ ] MCP server exposing the same data layer (TypeScript, open source)

## How I built this
I build this with Claude Code in cloud sessions. Every change arrives as a pull request that I review and
merge on GitHub. The scope, the pharmacology rules and every decision above are mine, and they come
from reading real output. The working rules for the AI are in [`CLAUDE.md`](CLAUDE.md).

**Disclaimer:** educational and scientific content only. Not medical advice. No doses or personal
recommendations. Talk to a doctor or pharmacist about any medicine.
