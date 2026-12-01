# Test fixtures

Real API responses captured on 2026-11-30, so tests run offline and are reproducible.

Edited by hand (documented here so nobody mistakes them for raw responses):
- `chembl_target_CHEMBL227.json`: synonyms and cross-references trimmed to the ones the code reads.
- `alphafold_P30556.json`, `reactome_P30556.json`: sequence and some metadata fields removed.
- `chembl_mechanism_dipyrone.json`: `mechanism_comment` shortened, references trimmed to 2.
- `chembl_mechanism_paracetamol.json`: references trimmed and the Wikipedia reference moved
  first on purpose, to test that PubMed references are sorted ahead of it.
- `openfda_label_losartan.json`: 3 most recent labels for "losartan", only the sections we use.
  Includes a losartan + hydrochlorothiazide label on purpose (the combination filter must skip it).
- `opentargets_AGTR1.json`: first page (500 rows) of AGTR1 associated diseases, recorded on 2026-11-30,
  trimmed to 6 rows: 4 losartan indications (hypertension, proteinuria, kidney disorder, chronic
  kidney disease) and 2 diseases that are *not* losartan indications (renal tubular dysgenesis,
  heart failure), to test that the filter leaves them out. `count` set to 6 so the client stops paging.
- `hpa_AGTR1.json`: unedited. Re-recorded on 2026-12-01 with the 51 consensus tissue columns (`t_RNA_*`, incl. skin_1, stomach_1 and endometrium_1).
- `chembl_mechanism_clopidogrel.json`: unedited. Recorded on 2026-12-01: 4 records of the same mechanism, one per salt.
- `openfda_label_ibuprofen_oral.json`: oral prescription labels for "ibuprofen" recorded on 2026-12-01, trimmed to 2 labels (a combination first, to test the filter, then the first single-ingredient one, older label format) and to the fields the code reads.
- `openfda_label_acetaminophen_otc.json`: oral over-the-counter labels for "acetaminophen" recorded on 2026-12-01, trimmed to 2 labels (a combination first, then the first single-ingredient one) and to the fields the code reads, plus `dosage_and_administration` on purpose (tests check it is never read).
