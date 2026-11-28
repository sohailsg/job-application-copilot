from copilot.rules import merge as rm


def bullet(text, vector=None):
    return {"kind": "bullet", "text": text, "vector": vector}


def skill(text):
    return {"kind": "skill", "text": text}


def test_a_reworded_point_is_a_repeat():
    old = "Built Power BI dashboards for weekly sales used by 12 store managers"
    assert rm.repeats("Developed weekly sales dashboards in Power BI for 12 store managers", old)
    assert rm.repeats("Used Power BI for sales reporting to store managers", old, similarity=0.95)


def test_a_point_with_a_new_fact_is_never_dropped():
    old = "Built Power BI dashboards for weekly sales"
    assert not rm.repeats("Built Power BI dashboards for weekly sales used by 12 store managers", old, similarity=0.99)
    assert not rm.repeats("Built Power BI and Tableau dashboards for weekly sales", old, similarity=0.99)


def test_different_points_stay():
    assert not rm.repeats("Wrote SQL queries to build the weekly inventory report",
                          "Wrote SQL queries to reconcile payment records", similarity=0.79)


def test_plan_merges_skills_by_name_and_repeats_inside_the_new_files():
    existing = [skill("Power BI"), skill("C"), bullet("Led the coding club of 40 members")]
    incoming = [skill("PowerBI"), skill("C++"), bullet("Led the coding club of 40 members."),
                bullet("Organised a hackathon with 200 participants"),
                bullet("Organised a hackathon with 200 participants")]
    assert rm.plan(existing, incoming) == [(0, 0), (1, None), (2, 2), (3, None), (4, 4)]


def test_a_rewrite_that_loses_a_figure_keeps_the_original_line():
    from copilot.resume.workers import ground_draft

    line = {"item_id": "a", "title": "Churn model", "text": "Trained a churn model on 40,000 customer records"}
    result = {"lines": [{"id": 1, "text": "[Churn model] Trained a churn model on customer records"}],
              "summary": {"text": "", "sources": []}}
    drafted, _, _ = ground_draft(result, {1: line}, {"skills_text": "", "years_experience": 0})
    assert drafted["a"] == {"text": line["text"], "status": "original"}
