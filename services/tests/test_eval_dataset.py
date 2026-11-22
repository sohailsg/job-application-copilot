"""The matching evaluation set must be internally consistent (the metrics are only as good as its labels)."""
import json
from pathlib import Path

import pytest

DATASET = Path(__file__).resolve().parents[2] / "eval" / "matching" / "dataset.json"
pytestmark = pytest.mark.skipif(not DATASET.exists(), reason="eval/ is not mounted")


def load():
    return json.loads(DATASET.read_text(encoding="utf-8"))


def test_labels_and_evidence_are_consistent():
    data = load()
    lines = data["profile"]
    texts = set()
    for posting in data["postings"]:
        for r in posting["requirements"]:
            assert r["label"] in {"matched", "partial", "gap"}
            assert r["level"] in {"must", "nice"}
            assert r["text"] not in texts, "duplicate requirement text"
            texts.add(r["text"])
            if r["label"] == "gap":
                assert r["evidence"] is None
            else:
                assert isinstance(r["evidence"], int) and 0 <= r["evidence"] < len(lines)


def test_all_classes_and_enough_cases():
    labels = [r["label"] for p in load()["postings"] for r in p["requirements"]]
    assert len(labels) >= 40
    assert all(labels.count(c) >= 5 for c in ("matched", "partial", "gap"))
