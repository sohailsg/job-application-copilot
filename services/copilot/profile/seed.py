"""Development command: python -m copilot.profile.seed <email>
Saves the proof slice's SYNTHETIC candidate (not a real person) as a confirmed profile for an existing account,
so the fit-check path can be tried before the resume upload pipeline exists."""
import asyncio
import sys
import uuid

from sqlalchemy import text

from ..store import system_tx, user_tx
from .save import save_profile

LINES = [
    ("Data Analyst, Northwind Retail", "Built Power BI dashboards for weekly sales used by 12 store managers"),
    ("Data Analyst, Northwind Retail", "Wrote SQL queries on PostgreSQL to reconcile inventory data"),
    ("Data Analyst, Northwind Retail", "Automated a monthly report in Python (pandas), cutting preparation from 6 hours to 1 hour"),
    ("Clickstream pipeline", "Built a Kafka to PostgreSQL pipeline in Python that loads website click events"),
    ("Churn model", "Trained a logistic regression churn model in scikit-learn on 40,000 customer records"),
    ("Education", "B.Tech Computer Engineering, Pune University, 2020-08 to 2024-05"),
]
SKILLS = ["Python", "SQL", "Power BI", "Excel", "pandas", "scikit-learn", "Kafka", "Git"]


async def main(email: str) -> int:
    async with system_tx() as conn:
        row = (await conn.execute(text("SELECT user_id FROM app_user WHERE email = :e"), {"e": email.lower()})).first()
    if row is None:
        print(f"no account for {email}")
        return 1
    lines = [{"kind": "bullet", "title": t, "text": b} for t, b in LINES]
    lines += [{"kind": "skill", "title": "Skills", "text": s} for s in SKILLS]
    async with user_tx(row.user_id) as conn:
        version = await save_profile(conn, row.user_id, lines, 2.0, uuid.uuid4().hex)
    print(f"saved profile version {version} with {len(lines)} lines")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1])))
