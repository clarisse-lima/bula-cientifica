# bula-cientifica

An interactive scientific drug leaflet. For each medicine: how it works, from the molecule to the
body, in text and visuals, with every claim linked to its source.

> Status: **data layer done (steps 1–2), page prototype ready**. Collects sourced facts about a drug from
> open databases and renders a prototype page (`prototype/`). Text generation and evals come next.
> Educational project: not medical advice.

## How it works

```
fetch  ->  normalize into facts  ->  write text from facts only  ->  validate citations  ->  render
(done)          (done)                    (next)                       (next)            (prototype)
```

Every piece of information becomes a **fact** with a stable ID (`chembl:mechanism:CHEMBL191:CHEMBL227:ANTAGONIST`) and a link.
The writing step may only use facts, and every sentence must cite them.

| What | Source |
|-|-|
| Mechanism of action, targets, indications | ChEMBL (single source of truth for mechanism in v1) |
| 3D structure of the target, with confidence | AlphaFold DB; drug-bound structures from PDBe |
| Pathways | Reactome |
| Tissue expression | Human Protein Atlas |
| Label: every leaflet section except dosing | openFDA |
| Body map drawing | EBI Expression Atlas anatomogram (CC BY 4.0) |
| Target–disease evidence | Open Targets |

## Evaluation results (01/12/2026)

Only ibuprofen has generated text so far (the other 19 drugs wait for budget). Numbers from
`python -m bula.evaluation`:

| Measure | Ibuprofen |
|-|-|
| Sentences written / rejected | 86 / 2 (2%, both by the judge) |
| ChEMBL mechanisms cited | 1 of 1 |
| Tissue sentences saying the drug "acts" somewhere, or naming a tissue where the target is not detected | 0 |
| Doses left in the text | 0 |
| Cost per page (writer + judge, Claude Opus 5.5) | US$ 0.64 |
| **Judge vs pharmacist review** (30-sentence blind sample) | **93% agreement** (28/30) |
| Judge let through a sentence the fact does not support | 2 of 4 unsupported sentences |
| Judge removed a sentence the fact supports | 0 |

What the judge missed: one sentence that added an unsourced explanation ("prostaglandins take part in kidney
function"), and one that was faithful to its fact but misleading alone: it said short studies showed no effect
of ibuprofen on clotting in people taking warfarin, without the caution that follows in the label. The judge
checks whether the fact supports the sentence; it does not check what a sentence leaves out. With 30
sentences from one drug, these numbers are a first reading, not an estimate.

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
python -m http.server --directory out/pages/losartana 8000   # open http://localhost:8000
```

## Technical decisions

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
  code cannot make: that is the next check, with a judge model.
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
  two separate facts: the classification ("tissue enhanced") and the measured RNA level in all 48 tissues
  (consensus nTPM), which feeds the body map. A sentence about the kidney cites the measured profile,
  never the classification. For the body map I use HPA's own cutoff, nTPM ≥ 1 = "detected", and no
  low / medium / high bands of my own: the adrenal gland (34) and the kidney (17) are far below the liver
  (90), yet that is where losartan acts, so bands would suggest a ranking that means nothing clinically.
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
