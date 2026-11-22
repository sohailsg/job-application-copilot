"""M3 to M5: resume cycles, application forms, application tracking.

resume_version.meta holds the cycle's working state (feedback, mapping, layout changes, score breakdown, removed
statements); `blocks` and `ats_score` always hold the best-scoring draft of the cycle (FR-RESUME-007).
application_form is one form the browser extension read (FR-FORM-002): labels and types only, never values.
"""
from alembic import op

revision = "0003"
down_revision = "0002"

POLICY = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("ALTER TABLE resume_version ADD COLUMN meta jsonb NOT NULL DEFAULT '{}'::jsonb")
    op.execute("ALTER TABLE resume_version ADD COLUMN profile_version integer")
    op.execute("ALTER TABLE application_record ADD COLUMN company text")
    op.execute("ALTER TABLE application_record ADD COLUMN role text")
    op.execute("ALTER TABLE application_record ADD COLUMN meta jsonb NOT NULL DEFAULT '{}'::jsonb")
    op.execute("ALTER TABLE approved_answer ADD COLUMN job_id uuid")
    op.execute("ALTER TABLE edit_record ADD COLUMN section text")
    op.execute("""CREATE TABLE application_form (
        form_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        job_id uuid REFERENCES job_description(job_id) ON DELETE SET NULL,
        resume_id uuid REFERENCES resume_version(resume_id) ON DELETE SET NULL,
        portal_domain text NOT NULL,
        page_url text NOT NULL,
        page_title text,
        fields jsonb NOT NULL,
        proposals jsonb,
        status text NOT NULL DEFAULT 'received',
        application_id uuid REFERENCES application_record(application_id) ON DELETE SET NULL,
        created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("ALTER TABLE application_form ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY own_rows ON application_form USING ({POLICY}) WITH CHECK ({POLICY})")
    op.execute("CREATE INDEX application_record_status ON application_record (user_id, status)")
    op.execute("CREATE INDEX status_history_app ON status_history (application_id, id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS application_form")
    op.execute("ALTER TABLE edit_record DROP COLUMN section")
    op.execute("ALTER TABLE approved_answer DROP COLUMN job_id")
    for column in ("meta", "role", "company"):
        op.execute(f"ALTER TABLE application_record DROP COLUMN {column}")
    op.execute("ALTER TABLE resume_version DROP COLUMN profile_version")
    op.execute("ALTER TABLE resume_version DROP COLUMN meta")
