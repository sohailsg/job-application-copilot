from copilot import rules


def reqs(*pairs):
    return [{"level": level, "result": result} for level, result in pairs]


def test_all_matched_is_strong():
    assert rules.score_fit(reqs(("must", "matched"), ("nice", "matched")), 3, 1) == (100, True, "strong")


def test_weights_and_partial_credit():
    # must=3 matched, must=3 partial (1.5), nice=1 gap -> 4.5 / 7 = 64 -> partial band
    score, eligible, band = rules.score_fit(reqs(("must", "matched"), ("must", "partial"), ("nice", "gap")), 2, None)
    assert (score, eligible, band) == (64, True, "partial")


def test_eligibility_failure_overrides_score():
    assert rules.score_fit(reqs(("must", "matched")), 2, 8) == (100, False, "poor")


def test_thresholds_are_inclusive():
    assert rules.score_fit(reqs(("must", "matched"), ("must", "partial"), ("must", "partial"), ("must", "partial")),
                           1, None)[2] == "partial"  # (3 + 1.5*3)/12 = 62
    assert rules.score_fit(reqs(("nice", "matched"), ("nice", "gap")), 1, None) == (50, True, "partial")
    assert rules.score_fit(reqs(("nice", "matched"), ("nice", "matched"), ("nice", "matched"), ("nice", "gap")),
                           1, None) == (75, True, "strong")


def test_no_requirements_scores_zero_poor():
    assert rules.score_fit([], 5, None) == (0, True, "poor")


def test_rerank_can_raise_one_level_never_lower():
    assert rules.apply_verdict("partial", "gap") == "partial"
    assert rules.apply_verdict("gap", "matched") == "partial"
    assert rules.apply_verdict("partial", "matched") == "matched"
    assert rules.apply_verdict("matched", "gap") == "matched"
    assert rules.apply_verdict("gap", "gap") == "gap"


def test_similarity_to_result():
    assert [rules.result_from_similarity(s) for s in (0.9, 0.75, 0.6, 0.55, 0.5)] == [
        "matched", "matched", "partial", "partial", "gap"]
