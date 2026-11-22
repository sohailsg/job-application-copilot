# Matching evaluation

Measures how well the copilot matches job requirements to a user's profile lines (the "fit check").

## Files

| File | What it is |
| --- | --- |
| `dataset.json` | 48 hand-labelled requirements from 8 synthetic postings, against a 14-line synthetic profile |
| `run_eval.py` | Runs the evaluation; standard library only |
| `results.md` | Latest report (tables) |
| `results.json` | Same results plus the threshold sweep and every error |

## Run

Needs Ollama with `nomic-embed-text` (the stack's Ollama is on port 11435).

```sh
python eval/matching/run_eval.py
# another host or model:
OLLAMA_URL=http://127.0.0.1:11434 EMBED_MODEL=nomic-embed-text python eval/matching/run_eval.py
```

Exit code 2 means the embedding model could not be reached. Consistency of the dataset is checked by
`services/tests/test_eval_dataset.py`.

## Labels

- **matched**: the profile line states the same skill or experience (naming a tool the requirement lists counts).
- **partial**: related but not identical (a sibling tool, a smaller amount, basic level).
- **gap**: nothing supports it. A shared word is not support (SQL does not cover MongoDB).

## What it measures

Same embedding model, text prefixes, thresholds and fit-band rules as the product. It reports 3-class accuracy,
per-class precision and recall, covered-vs-gap, whether the top line is the right evidence, and whether the fit
band agrees with the gold band, next to a keyword-overlap baseline.

## Limits

- Similarity stage only. The LLM re-rank, which can raise a gray-zone result by one level, is not included.
- Labels were written by the project authors on a synthetic persona, and the set is small: a few points of
  difference is noise.
- Do not tune the thresholds on this set. Add a separate held-out set first.

## Adding cases

Add a posting to `dataset.json` with `text`, `level` (`must` or `nice`), `label` and `evidence` (index into
`profile`, or `null` for a gap). Requirement texts must be unique. Run the tests, then the evaluation.
