# Reading the evidence

## A correct answer with a misleading explanation

The synthetic weaving request `telar-telar-6` asked for doubled fringes,
two fewer trial passes and ninety metres of thread per ball. One required
file, `lib/Strands2.cpp`, contained this code.

```cpp
namespace Strands2 {
    int strands(int amount) {
        return amount*90;
    }
}
```

The archived trace cited the digit 2 on line one. The numeric vocabulary
recognized the first two cues and missed the word for ninety. All three
chosen files had the same clause evidence vector (0.35, 0.35, 0). The set
matched the labels and provided the only three-file win over turns. The
cited evidence did not explain the third operation. The corresponding loss
was `azulejos-azulejos-7`. Both outcomes can be inspected in the
[coverage records](../data/coverage.jsonl). The code excerpt and trace
description are historical context. The replay does not recompute the trace.

## Threats to validity

The following diagnostics come from the original studies and a subsequent
audit. They are outside the executable holdout replay.

- File stems were sometimes derived from function names and carried artificial
  numeric suffixes. Classes or namespaces could repeat those digits in the
  code. Among 336 chosen positive slots, 41 had at least one matched number
  occurring only inside an identifier. Six of those slots were required.
  This measures exposure, without identifying which choices depended on it.
- A paired exploratory control permuted generator digits consistently across
  names, kept arithmetic literals intact and mapped results back to original
  paths. On 98 positive design and development requests, greedy changed 20
  final sets and B5 changed three. Greedy gained one complete scope and lost
  one. A prefix change retaining digits changed two sets per method. Renaming
  can also alter lexical similarity and tie order. The holdout was untouched.
- In development, files whose source text lacked an underscore identified
  33 of the 50 paths ever required by a positive request in their project.
  All 33 belonged to that union. Prioritizing those files and breaking ties
  by path completed 20 of 70 requests without using the question. This
  exploratory rule was never applied to the confirmatory holdout. Identifying
  a useful project file is easier than identifying the files for one task.

The projects share small arithmetic templates, naming conventions and language
patterns. Questions within a project are related. Family grouping helps but
does not make the generator representative of real software. Avoid comparing
absolute scores on different holdouts as progress over time. These results
do not establish review quality, productivity, safety or user preference.

## Four-minute terminal walkthrough

From the repository root, use the commands in the [quick start](../README.md).

1. **0:00–0:40** Run verification. Explain the three-file budget and why
   missing one stage of a conversion may matter. Each file holds a separate
   synthetic test population.
2. **0:40–1:25** Show retrieval. Hold TF-IDF fixed and compare paths with
   changed content. Then compare B5 with the supervised ranker.
3. **1:25–2:10** Show selective prediction. Start at 72 complete B5 rankings
   and follow C0 to 38 deliveries. Compare C2 and K, including negatives.
4. **2:10–3:20** Show coverage. Point to the secondary recall gain, then the
   primary tie. Of 48 three-file targets, half were impossible after candidate
   generation. Only two of the other half survived selection.
5. **3:20–4:00** Read the namespace above. Ask which number actually
   establishes the conversion. Close with the limits of synthetic evidence.

The reproducible claim concerns measuring precomputed outputs. The experiment
adds no automatic scope selection to the review product.
