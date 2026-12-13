# Evaluating review scope selection

**Can a system find every file needed to review a change when it can propose at
most three?** A request may mention one action that depends on three files, or
three actions implemented together. A reviewer who sees only the final rounding
step might miss a unit conversion earlier in the calculation.

This offline study replays metrics from frozen predictions and labels on three
synthetic holdouts. It runs separately from the stable product. It never picks
files for a live review, trains a model, executes candidate code or contacts a
service. Human evaluation is pending.

## Quick start

From the repository root with Python 3.12 and its standard library, run

```bash
python3 -B -m evals.review_scope
```

No installation, credentials, Git history or network connection are required.
Every run checks the relevant data hashes and validates the records before
calculating metrics. To inspect one holdout, just verify the files, or get
machine-readable results, use

```bash
python3 -B -m evals.review_scope --help
python3 -B -m evals.review_scope --verify
python3 -B -m evals.review_scope --study retrieval
python3 -B -m evals.review_scope --study selective
python3 -B -m evals.review_scope --study coverage
python3 -B -m evals.review_scope --format json
```

Run the focused checks with

```bash
python3 -B -m unittest discover -s tests -p test_review_scope_evaluation.py -v
```

## Experimental design

Each record contains one synthetic request ID, its project and family, reference
paths and predictions for every included method on that request. The three
files contain all 390 holdout questions, including negatives. Query text, source
blobs, training data and fitted models are unnecessary for these calculations.
Methods were chosen on development data before their respective holdouts were
scored. The second study reused earlier training and development data. Only its
new holdout appears here. Compare methods **within each table**.

A positive request has a reviewable target. Complete retrieval requires **all**
its required paths to appear in the selection. Extras are allowed. An exact
match permits no extras. Recall@3 gives partial credit. If two of three required
paths appear, recall is two thirds and the complete indicator is zero. Negative
requests stay out of both denominators.

## Main findings

### 1. Retrieval before the decision to answer

Six families, 12 projects, 60 positives and 24 negatives.

| Ranking | Complete top three | Mean Recall@3 |
|---|---:|---:|
| Path TF-IDF (B3-path) | 21/60 | 52.22% |
| Change TF-IDF (B3) | 29/60 | 61.94% |
| Change BM25 (B4) | 29/60 | 61.94% |
| Fixed lexical score (B5) | 39/60 | 77.22% |
| Supervised pairwise ranking | 39/60 | 77.22% |

Using change content helped on this holdout. The pairwise ranker tied B5 on
all 60 binary outcomes. There is no evidence here of a gain from learning.
The separate B5 gate withheld 12 complete rankings and removed a required
path from eight more. Only 19/60 complete scopes reached the output.

### 2. Selective prediction on a new holdout

Ten families, 22 projects, 100 positives and 62 negatives. The common B5 top
three contained the full target in 72/100 positives. The policies could keep,
trim or withhold that list.

| Policy | Positive answers | Complete deliveries | Answers on negatives |
|---|---:|---:|---:|
| Original gate and filter (C0) | 62/100 | 38/100 | 21/62 |
| Always send available prefix (C1) | 100/100 | 72/100 | 60/62 |
| Original gate, whole prefix (C2) | 62/100 | 46/100 | 21/62 |
| Selected deterministic policy (K) | 23/100 | 18/100 | 9/62 |
| Selected learned policy (L) | 0/100 | 0/100 | 0/62 |

Sending all three after the original gate recovered eight complete deliveries
but increased extra paths on positives from 30 to 89. K reduced unwanted
answers at the cost of 20 fewer complete deliveries than C0. Withholding
everything left L with undefined precision among answers. Neither selected
policy met the joint goals.

### 3. Functional coverage and the negative primary result

Eight families, 16 projects, 112 positives and 32 negatives. Each method
retrieved up to eight candidates and selected up to three. No abstention
policy was tested here.

| Method | Complete selection | Complete with three required | Mean Recall@3 |
|---|---:|---:|---:|
| Natural path order | 13/112 | 2/48 | 25.15% |
| BM25 | 29/112 | 2/48 | 44.35% |
| B5 | 33/112 | 2/48 | 49.70% |
| Active MMR | 29/112 | 0/48 | 46.88% |
| Round-robin fusion (turns) | 38/112 | 2/48 | 56.10% |
| Greedy coverage | 45/112 | 2/48 | 60.57% |
| Exact optimization | 45/112 | 2/48 | 60.57% |

The primary comparison was greedy coverage against the development-selected
fused prefix on requests requiring **three files**, irrespective of how many
clauses they contained. The target was a ten percentage point improvement.
Here is the end of the coverage output before the limitations notice.

```text
Greedy complete by required files: 1 -> 28/32, 2 -> 15/32, 3 -> 2/48
Positive slots: 128 required, 45 complementary, 163 irrelevant
Primary (3 required): greedy 2/48, turns 2/48
Losses: physical 0, retrieval 24, selection 22. Ceiling 24/48
Paired | Wins 1 | Ties 46 | Losses 1
Delta +0.00 pp, family 95% interval [-6.25, +6.25] pp, p=1
Primary +10 pp target: missed
Secondary Recall@3, greedy vs B5: +10.86 pp
```

The higher mean recall uses **B5 and all 112 positives**. Greedy coverage
completed six more one-file requests and six more two-file requests than B5.
Its three-file success count stayed at two. Partial matches also contribute to
recall. The secondary result cannot establish the primary claim.

## Error analysis and threats to validity

Of the 48 requests requiring three files, 24 lacked at least one required
file in the candidate pool. The other 24 had all three files available,
so a perfect selector restricted to those candidates could complete at most
24/48 requests. The greedy selector completed two and missed the remaining 22.

Greedy and exact optimization chose identical sets on every positive.
Better optimization of this score alone would not have fixed these errors.

Synthetic templates can make file names, punctuation and numerical suffixes
predictive for accidental reasons. A correct selection even cited the digit in
`Strands2.cpp` rather than its multiplication by 90. Questions share projects,
families and templates. The small number of families limits inference, and
generalization to real repositories has not been established.

Read the [evidence and limitations](docs/findings.md) for the numerical example,
renaming and underscore controls, and a four-minute terminal walkthrough.

## Reproducibility limits

The [manifest](data/manifest.json) identifies the synthetic sources and data
files. The [methodology and format](docs/methodology.md) describe all methods,
metrics, paired comparisons, JSON and exit codes. The replay verifies what
follows from the recorded predictions. It cannot regenerate the corpora or
check how the original models produced those predictions. The stable review
workflow and its commands are unchanged.
