# Evaluation

A reproducible benchmark for retrieval quality and the table query engine.
Every number in the project README comes from here.

## What it measures

The workspace is synthetic and seeded (`dataset.py`): a 2,000-row employee
directory (CSV) and a 12-page policy handbook (PDF), one policy section per
page. Questions are labelled with the row (by Employee ID) or page that
answers them.

| question type    | example                                    |
|------------------|--------------------------------------------|
| `id_lookup`      | "What is the phone number of E1452?"       |
| `name_lookup`    | "Which city does Kavya Menon work in?"     |
| `reverse_lookup` | "Whose phone number is 93456 11223?"       |
| `typo_name`      | "Show details of Tanvi Signh" (two letters swapped) |
| `policy`         | "Can I roll over holidays I didn't use?" (handbook says "carried forward") |
| `unanswerable`   | "What is the capital of Australia?"        |
| aggregates       | "Average salary in Legal", "Which city has the fewest employees?" - checked against pandas |

Three retrieval strategies are scored on the same questions:

- **v1_original**: the algorithm this project started with: `ILIKE '%<whole question>%'` plus
  unfiltered top-8 vector hits.
- **vector_only**: Chroma cosine similarity, top 8.
- **hybrid**: the current `app/services/retrieval.py`.

## Tuning vs held-out

The hybrid retriever has a few constants (similarity floor, margin gate,
fuzzy threshold). They were chosen by looking at failures on the **tuning**
questions (`RESULTS.md`), using `similarity_profile.py` and
`check_negatives.py`.

The **held-out** questions (`RESULTS_holdout.md`) use different employees,
different templates, newly written policy paraphrases and new off-topic
questions, and were not used to choose anything. The held-out numbers are
the ones to quote.

The table engine went through this twice. The first held-out aggregate set
scored 75% and exposed three bugs ("combined" not recognised, "at least N"
read as MIN, "cities" not matching `City`). After the fixes, those questions
were moved into the tuning set and a second held-out set was written. It
scores 71.4%. All 6 misses are questions with no aggregate word at all
("How big is the Legal team?", "Headcount in Pune?"). The keyword planner
doesn't detect those. They're left in on purpose as a known limit.

## Running it

Needs PostgreSQL (for full-text search and `pg_trgm`) and an **empty** database:

```bash
cd backend
createdb intellidoc_eval
DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/intellidoc_eval \
EVAL_WORK_DIR=/tmp/intellidoc-eval \
python -m eval.benchmark            # builds the workspace, writes RESULTS.md

python -m eval.benchmark --reuse --holdout   # same workspace, held-out questions
```

Latency is wall-clock time per retrieval call on a 4-thread laptop CPU
(after warm-up), so expect different absolute values on other hardware.
