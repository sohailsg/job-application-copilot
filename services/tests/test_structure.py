from datetime import date

from copilot.profile import structure as st

LIST_STYLE = """Asha Verma
SUMMARY
Data analyst with 2 years of experience in reporting.
EXPERIENCE
Data Analyst, Northwind Retail, Pune, 2024-07 to present
- Built Power BI dashboards for weekly sales used by 12 store managers
- Wrote SQL queries on PostgreSQL to reconcile
inventory data
PROJECTS
Churn model (2024)
- Trained a logistic regression churn model on 40,000 customer records
EDUCATION
B.Tech Computer Engineering, Pune University, 2020-08 to 2024-05
SKILLS
Languages: Python, SQL
Power BI, Excel
"""

TABLE_STYLE = """Ravi Kumar
PROFILE SUMMARY
Management student interested in operations.
EDUCATION
Course
Year
Institute
Score
PGDM
2024 - 2026
Some Business School
8.45 CGPA
B.Com
2020 - 2023
Some College
71.2 %
SUMMER INTERNSHIP
Acme Logistics Limited
(Operations Intern)
Apr'25-Jun'25
Mapped a warehouse dispatch process and listed its delays for the manager
■
Built a daily tracker that the team used for 40 shipments
■
CERTIFICATIONS
Some Firm
(Live project on marketing)
Jan'25-Feb'25
Surveyed 120 customers and summarised what made them switch brands last year
■
Prepared a report for the sales head with three recommendations for the quarter
■
"""


def test_list_style_resume():
    r = st.parse_resume(LIST_STYLE, date(2026, 11, 1))
    got = [(i["section"], i["title"], i["text"]) for i in r["items"]]
    assert got == [
        ("experience", "Data Analyst, Northwind Retail", "Built Power BI dashboards for weekly sales used by 12 store managers"),
        ("experience", "Data Analyst, Northwind Retail", "Wrote SQL queries on PostgreSQL to reconcile inventory data"),
        ("project", "Churn model (2024)", "Trained a logistic regression churn model on 40,000 customer records"),
        ("education", "Education", "B.Tech Computer Engineering, Pune University, 2020-08 to 2024-05")]
    assert r["skills"] == ["Python", "SQL", "Power BI", "Excel"]
    assert r["years_experience"] == 2 and st.enough(r)


def test_table_style_resume_with_marks_after_the_text():
    r = st.parse_resume(TABLE_STYLE, date(2026, 11, 1))
    education = [i["text"] for i in r["items"] if i["section"] == "education"]
    assert education == ["PGDM, 2024 - 2026, Some Business School, 8.45 CGPA", "B.Com, 2020 - 2023, Some College, 71.2 %"]
    work = [i for i in r["items"] if i["section"] == "experience"]
    assert [i["title"] for i in work] == ["Operations Intern, Acme Logistics Limited"] * 2
    assert work[1]["text"] == "Built a daily tracker that the team used for 40 shipments"
    assert [i["section"] for i in r["items"] if i["title"].startswith("Live project")] == ["project", "project"]
    assert r["years_experience"] == 0  # an internship is not counted as work experience


def test_text_without_headings_is_left_to_the_model():
    assert not st.enough(st.parse_resume("I have worked on many things over the years and know Python well."))


def test_selected_projects_wrapped_education_and_dotted_certificates():
    r = st.parse_resume("""SELECTED PROJECTS
- Built a bill splitting app used by 14 people
EDUCATION
PGDM (Analytics) - Some School of
Management
2025 - 2027 | 8.45 CGPA
B.Tech (CSE) - Some Institute
2020 - 2024 | 90.4%
CERTIFICATIONS
Green Belt (Firm, 2026) \u2022 Practicum (Some
Consulting, 2026) \u2022 Power BI (Camp, 2026)
""", date(2026, 11, 1))
    got = [(i["section"], i["text"]) for i in r["items"]]
    assert got == [
        ("project", "Built a bill splitting app used by 14 people"),
        ("education", "PGDM (Analytics) - Some School of Management, 2025 - 2027 | 8.45 CGPA"),
        ("education", "B.Tech (CSE) - Some Institute, 2020 - 2024 | 90.4%"),
        ("certification", "Green Belt (Firm, 2026)"),
        ("certification", "Practicum (Some Consulting, 2026)"),
        ("certification", "Power BI (Camp, 2026)")]
