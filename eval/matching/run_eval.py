"""Evaluate requirement-to-profile matching against eval/matching/dataset.json.

Uses the same embedding model, text prefixes and thresholds as the product (services/copilot/match/workers.py,
services/copilot/rules/__init__.py). It measures the similarity stage only: the LLM re-rank that can raise a
gray-zone result by one level is not included, and the script says so in its report.

    python eval/matching/run_eval.py                       # needs Ollama with nomic-embed-text
    OLLAMA_URL=http://127.0.0.1:11435 python eval/matching/run_eval.py

Standard library only. Writes results.json and results.md next to the dataset.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "services"))
from copilot import rules  # noqa: E402  pure functions, no I/O

URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11435").rstrip("/")
MODEL = os.environ.get("EMBED_MODEL", "nomic-embed-text")
CLASSES = ["matched", "partial", "gap"]


def embed(texts: list[str], prefix: str) -> list[list[float]]:
    body = json.dumps({"model": MODEL, "input": [prefix + t for t in texts]}).encode()
    request = urllib.request.Request(URL + "/api/embed", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)["embeddings"]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


STOP = set("a an and or of in on for with to the such as at least experience knowledge skills strong advanced "
           "ability using use work working years year professional".split())


def tokens(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9+#]+", text.lower()) if w not in STOP and len(w) > 1}


def keyword_baseline(requirement: str, lines: list[str]) -> tuple[str, int]:
    """What a plain keyword matcher would say: share of the requirement's words found in the best line."""
    need = tokens(requirement)
    best, best_i = 0.0, 0
    for i, line in enumerate(lines):
        share = len(need & tokens(line)) / len(need) if need else 0.0
        if share > best:
            best, best_i = share, i
    return ("matched" if best >= 0.6 else "partial" if best >= 0.3 else "gap"), best_i


def prf(rows: list[tuple[str, str]], label: str) -> dict:
    tp = sum(1 for g, p in rows if g == label and p == label)
    fp = sum(1 for g, p in rows if g != label and p == label)
    fn = sum(1 for g, p in rows if g == label and p != label)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3), "support": tp + fn}


def summarise(rows: list[tuple[str, str]]) -> dict:
    per = {c: prf(rows, c) for c in CLASSES}
    covered = [("covered" if g != "gap" else "gap", "covered" if p != "gap" else "gap") for g, p in rows]
    return {
        "accuracy": round(sum(g == p for g, p in rows) / len(rows), 3),
        "macro_f1": round(sum(per[c]["f1"] for c in CLASSES) / 3, 3),
        "per_class": per,
        "covered_vs_gap": prf(covered, "covered") | {"note": "does the profile support the requirement at all"},
        "confusion": {g: {p: sum(1 for a, b in rows if a == g and b == p) for p in CLASSES} for g in CLASSES},
    }


def band(items: list[dict], results: list[str], years: float, min_years: float) -> str:
    reqs = [{"level": r["level"], "result": res} for r, res in zip(items, results)]
    return rules.score_fit(reqs, years, min_years)[2]


def main() -> int:
    data = json.loads((HERE / "dataset.json").read_text(encoding="utf-8"))
    lines = data["profile"]
    flat = [(p["id"], r) for p in data["postings"] for r in p["requirements"]]
    try:
        line_vecs = embed(lines, "search_document: ")
        req_vecs = embed([r["text"] for _, r in flat], "search_query: ")
    except Exception as error:  # noqa: BLE001
        print(f"cannot reach the embedding model at {URL} ({error}). Start Ollama and pull {MODEL}.", file=sys.stderr)
        return 2

    records = []
    for (pid, req), vec in zip(flat, req_vecs):
        sims = [cosine(vec, lv) for lv in line_vecs]
        top = max(range(len(sims)), key=sims.__getitem__)
        base, base_top = keyword_baseline(req["text"], lines)
        records.append({"posting": pid, "text": req["text"], "level": req["level"], "gold": req["label"],
                        "gold_evidence": req["evidence"], "sim": round(sims[top], 3), "top": top,
                        "pred": rules.result_from_similarity(sims[top]), "baseline": base, "baseline_top": base_top})

    model_rows = [(r["gold"], r["pred"]) for r in records]
    base_rows = [(r["gold"], r["baseline"]) for r in records]
    with_ev = [r for r in records if r["gold_evidence"] is not None]
    evidence = {"model": round(sum(r["top"] == r["gold_evidence"] for r in with_ev) / len(with_ev), 3),
                "keyword_baseline": round(sum(r["baseline_top"] == r["gold_evidence"] for r in with_ev) / len(with_ev), 3),
                "n": len(with_ev)}

    bands = []
    for p in data["postings"]:
        mine = [r for r in records if r["posting"] == p["id"]]
        gold = band(p["requirements"], [r["gold"] for r in mine], data["years_experience"], p["min_years"])
        pred = band(p["requirements"], [r["pred"] for r in mine], data["years_experience"], p["min_years"])
        bands.append({"posting": p["id"], "title": p["title"], "gold": gold, "pred": pred})
    band_acc = round(sum(b["gold"] == b["pred"] for b in bands) / len(bands), 3)

    sweep = []  # in-sample only: shows sensitivity, not a recommendation to retune
    for match in (0.65, 0.70, 0.75, 0.80, 0.85):
        for partial in (0.45, 0.50, 0.55, 0.60, 0.65):
            if partial < match:
                rows = [(r["gold"], "matched" if r["sim"] >= match else "partial" if r["sim"] >= partial else "gap")
                        for r in records]
                sweep.append({"match": match, "partial": partial, "accuracy": round(sum(g == p for g, p in rows) / len(rows), 3)})

    result = {"model": MODEL, "n_requirements": len(records), "n_profile_lines": len(lines),
              "thresholds": {"match": rules.MATCH, "partial": rules.PARTIAL},
              "similarity_stage": summarise(model_rows), "keyword_baseline": summarise(base_rows),
              "evidence_top1": evidence, "band_agreement": {"accuracy": band_acc, "postings": bands},
              "sweep_in_sample": sweep, "errors": [r for r in records if r["gold"] != r["pred"]]}
    (HERE / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (HERE / "results.md").write_text(render(result), encoding="utf-8")
    print(render(result))
    return 0


def render(r: dict) -> str:
    s, b = r["similarity_stage"], r["keyword_baseline"]
    out = [f"# Matching evaluation\n",
           f"Embedding model `{r['model']}`, {r['n_requirements']} labelled requirements over {r['n_profile_lines']} profile lines, "
           f"thresholds matched >= {r['thresholds']['match']}, partial >= {r['thresholds']['partial']}.\n",
           "Scope: similarity stage only. The LLM re-rank (can raise a gray-zone result one level) is not measured here. "
           "Labels are author-written on a synthetic persona; the set is small, so treat differences of a few points as noise.\n",
           "| Metric | Embeddings (shipped) | Keyword baseline |", "| --- | --- | --- |",
           f"| 3-class accuracy | {s['accuracy']} | {b['accuracy']} |",
           f"| Macro F1 | {s['macro_f1']} | {b['macro_f1']} |",
           f"| Covered vs gap, precision | {s['covered_vs_gap']['precision']} | {b['covered_vs_gap']['precision']} |",
           f"| Covered vs gap, recall | {s['covered_vs_gap']['recall']} | {b['covered_vs_gap']['recall']} |",
           f"| Evidence line is the right one (top 1, n={r['evidence_top1']['n']}) | {r['evidence_top1']['model']} | {r['evidence_top1']['keyword_baseline']} |",
           f"| Fit band agrees with gold (n={len(r['band_agreement']['postings'])} postings) | {r['band_agreement']['accuracy']} | n/a |\n",
           "## Per class (embeddings)\n", "| Class | Precision | Recall | F1 | Support |", "| --- | --- | --- | --- | --- |"]
    out += [f"| {c} | {v['precision']} | {v['recall']} | {v['f1']} | {v['support']} |" for c, v in s["per_class"].items()]
    out += ["\n## Confusion (rows gold, columns predicted)\n", "| gold \\ pred | matched | partial | gap |", "| --- | --- | --- | --- |"]
    out += [f"| {g} | " + " | ".join(str(s["confusion"][g][p]) for p in CLASSES) + " |" for g in CLASSES]
    out += ["\n## Fit band per posting\n", "| Posting | Gold | Predicted |", "| --- | --- | --- |"]
    out += [f"| {x['posting']} {x['title']} | {x['gold']} | {x['pred']} |" for x in r["band_agreement"]["postings"]]
    out += ["\n## Errors (similarity stage)\n", "| Requirement | Gold | Predicted | Similarity |", "| --- | --- | --- | --- |"]
    out += [f"| {e['text']} | {e['gold']} | {e['pred']} | {e['sim']} |" for e in r["errors"]] or ["| none | | | |"]
    best = max(r["sweep_in_sample"], key=lambda x: x["accuracy"])
    out += [f"\nThreshold sweep (in-sample, not a recommendation): best accuracy {best['accuracy']} at matched >= {best['match']}, "
            f"partial >= {best['partial']}; shipped setting scores {s['accuracy']}. Full grid in results.json.\n"]
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main())
