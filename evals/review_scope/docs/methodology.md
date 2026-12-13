# Replay contract and methodology

## Data boundary

Version 1 uses one UTF-8 JSON object per line. Both the manifest and the
records reject non-finite numbers, including floating-point overflow, even
in unused metadata. Each data file corresponds to the
study of the same name in the [manifest](../data/manifest.json). Its split
applies to every row. The three source commit IDs are provenance identifiers.
The evaluator never resolves them. Counts, method sets, budgets and SHA-256
digests are checked for the requested studies. A matching digest establishes
byte identity relative to a trusted manifest. It cannot authenticate the
manifest itself, establish blinding, validate an annotation or prove that a
ranker produced an output.

Each observation is keyed by study and synthetic `id`. Project names are
local to a study. `family` groups related projects. `kind` determines the
population. Retrieval uses clear and paraphrase positives, selective uses
positive, and coverage uses yes. All other kinds are negative. Retrieval's
broad and coverage's overflow requests retain targets longer than three.
Selective's over_budget negatives have empty targets under that study's
original labeling convention. Two incompatible selective requests have no
eligible files. Never infer answerability from the length of the target alone.

- `paths` lists eligible relative paths in sorted order. Path references are
  zero-based indices into this list, local to the observation. Names and spaces
  are literal. The number of required files is the length of `required`.
- `rankings` stores ordered candidate prefixes, up to three for retrieval and
  selective prediction and eight for coverage. A shorter eligible inventory
  yields a shorter prefix. The natural baseline takes the first eight paths
  or the entire inventory if shorter, in literal lexicographic path order.
  No tail scores are needed.
- Retrieval and selective use those first three as the ranking selection.
  `emitted` is a separate ordered subset of B5 for each policy. An empty list
  means abstention. C0 and the earlier B5 gate can skip an intermediate file.
- Coverage stores `selected` explicitly. Greedy and exact share the turns pool.
  MMR shares B5's pool. Other selectors take the first three of their own pool.
  The coverage study has no emission field or answer policy.
- Coverage labels partition paths into required, complementary (`extra`) and
  the remaining irrelevant paths. Earlier studies only distinguish required
  from other paths. Each list inside `parts` gives all paths needed for one
  responsibility. Two responsibilities may share a path. Empty parts for
  absent behavior receive no credit and never enter positive metrics.
- `feasible` records whether the target set was physically feasible in the
  coverage study. Negative targets are marked false. `invalid` lists archived
  incompatible outputs and must be empty. A nonempty list invalidates replay.
  Membership and budgets are checked locally. Blob sizes, combined preview
  materials and eligibility are historical checks, not recomputed from source.
  In the first two studies the physical check applies to emissions.

The reduced export omits request text, code, scores, model parameters, timing,
development searches and historical controls. It preserves all holdout rows
for the methods listed. No method is rerun. Neither the 613 selective policy
configurations nor the 90 coverage configurations are re-evaluated.

## What produced the frozen outputs

Historical method descriptions below explain provenance. Only the recorded
decisions enter the current calculations.

- B3-path uses cosine TF-IDF on path terms. B3 adds changed content. B4
  (BM25) weights relatively rare terms, saturates term frequency and accounts
  for document length. B5 combines lexical similarities with changed
  identifiers, declarations, comments, character overlap and test cues.
  The pairwise model learned preferences from labeled paths. Path, content
  and learned references were selected separately on development completeness,
  then recall and reciprocal rank. Twelve of 60 retrieval positives rephrase
  another question in their project.
- C0 applies the original B5 gate and filter. C1 returns the available three
  even on negatives. C2 keeps C0's answer decision but removes its trim.
  K combines score, term coverage and a limit on competing files. L uses
  logistic estimates of answerability and prefix sufficiency. Selection on
  development minimized a sum of threshold violations. The goals included
  at least 70% positive response, less than 15% negative response and a
  ten-point gain in complete deliveries over C0, with extra cost and risk
  limits. Development could select a least-violating policy even if none
  met all the goals.
- Coverage compares literal path order, BM25, B5 and round-robin fusion of
  global and clause rankings with duplicate removal. The chosen fusion
  is called turns. Its prefix was the strongest development reference under
  three-file completeness, then overall recall, one-file completeness and
  overall completeness. The active maximal marginal relevance control (MMR)
  used a relevance weight of 0.45 and code Jaccard similarity. The unrestricted
  MMR search chose weight 1, equivalent to B5, so only the active variant is
  included separately. Greedy maximized incremental utility with saturating
  clause evidence, uniform weights, coverage coefficient 0.7 and zero
  redundancy penalty. Exact search optimized the same utility over feasible
  subsets. Neither selector had access to required paths.

## Denominators

Let G be the required set, K the actual candidates, S the ranking selection
and E the delivered set. Within one holdout, let P and N count positive and
negative questions. Set size is written |S|. All ranking metrics below use
positives. An observation counts once even when several methods evaluated it.

| Metric | Definition |
|---|---|
| complete, exact | Counts with G contained in S, and G equal to S, respectively |
| hits, omitted | Sums of required paths inside and outside S |
| recall_at_3 | Mean of the number of hits in S divided by the size of G, per question |
| micro_recall | Total hits divided by total required paths |
| precision_at_3 | Total hits divided by 3P, equivalent to the macro mean with fixed denominator three |
| candidate_recall | Mean fraction of each G present in K |
| candidate_ceiling | Count of feasible G contained in K, including actual successes |
| macro_coverage | Mean per-question fraction of responsibilities fully contained in S |
| covered, responsibilities | Counts of fully covered and total responsibilities, whose ratio weights responsibilities individually |

Macro recall weights each question equally. Micro recall weights each
required path equally. Suppose one question retrieves its only required file
and another retrieves one of three. Macro recall is (1 + 1/3) / 2 = 66.67%.
Micro recall is (1 + 1) / (1 + 3) = 50%. For greedy coverage on 112 positives,
the mean per question is 60.57% and the pooled fraction is 128/240 = 53.33%.

The three-file ceiling can be computed without enumerating subsets. Each
positive has a single required set of size at most three. If it is feasible
and contained in K, a perfect selector can return G itself. Otherwise it
cannot complete the scope. Count the first failure only, in order of physical
feasibility, missing candidates, then incomplete selection. These counts plus
successes equal P. The same calculation is repeated within each required
cardinality under `by_required`.

For policies, `answered` counts nonempty E on positives. Response rate divides
by P. Delivered and exact counts replace S with E. Incomplete answers exclude
abstentions. Recoverable abstentions and trims require an initially complete
B5 prefix. Negative response rate divides nonempty negative emissions by N.
Extra slots count nonrequired paths on positives. Every negative emission
adds all its paths to negative slots. Macro precision averages the fraction
of required files among paths sent on each answered positive. Micro precision
pools those hits and sent paths first. Macro recall includes positive
abstentions as zero. Undefined ratios are JSON null. Absent sections or empty
policy maps indicate a metric family that does not apply.

For example, C2 sent 186 paths on positives, including 97 required paths.
That leaves 89 extra slots. It also sent 63 paths on 21 negatives. The
original study counted both categories in its total cost of 152 paths
(`extra_slots` + `negative_slots`).

## Paired inference

Differences always subtract the named reference inside each observation.
Retrieval pairs compare complete selections, selective pairs compare complete
deliveries on positives. Coverage's primary pair compares greedy and turns
on positives requiring three files. The secondary pair compares greedy and
B5 on mean Recall@3 over all positives. Wins, ties and losses are counted
before averaging. No pooled estimate spans studies.

For each coverage contrast, group the paired differences by family and
sort the eight groups by family name. Initialize Python's `Random(1729)`
once per contrast. For each of 5,000 bootstrap replicates, draw eight whole
groups with replacement using eight successive calls to `rng.choice`.
Keep every observation each time its family is drawn, including ties.
Divide the sum of the sampled differences by the sampled observation count.
Sort the replicate means and take positions 125 and 4874 (zero-based,
without interpolation) for the 95% interval. A single `rng.choices` call
uses floating-point sampling instead of integer index draws and can produce
a different sequence from the same seed.

The two-sided sign test is separate from the bootstrap. Enumerate all 256
sign assignments to family sums and count the fraction at least as extreme in
absolute value as the observed sum, allowing 1e-12 for floating-point ties.
This assumes exchangeability under the null. The secondary comparison is
exploratory, without multiplicity adjustment. Eight related template families
provide limited evidence for a wider population. A null result does not
demonstrate equivalence.

## Interface

The module resolves data relative to its own files. The default checks all
studies. `--study` restricts validation and output to one study.
`--verify` stops after integrity and structure checks. No files are written.

`--format json` returns a sorted version 1 object with `verified_only`,
`limitation` and `studies` keyed by study. Verification reports observation
counts only. Evaluation includes split, counts, rankings, policies and paired
contrasts. Rates, deltas and interval bounds are fractions. Text output rounds
at display time and reports differences in percentage points. For example,
`studies.coverage.pairs.primary.delta` is the mean paired difference in
three-file completeness. No clock or machine metadata appears in the output.

| Exit | Meaning |
|---:|---|
| 0 | Evaluation or verification succeeded, including a missed research target |
| 1 | Execution or file access failure |
| 2 | Invalid command-line arguments |
| 3 | Malformed data, schema or consistency error |
| 4 | Dataset digest mismatch |

Errors go to standard error. JSON output contains only the report.

## Provenance of the work

AI-assisted tooling was used to author synthetic scenarios, implement the
experimental harnesses and prepare this replay. The labels encode intended
behavior in those scenarios. They do not represent judgments collected from
human reviewers.
