"""source_document.batch_id: ties uploaded files to the extraction run that handles them (FRD 5.4: AI_Docs key)."""
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("ALTER TABLE source_document ADD COLUMN batch_id uuid")
    op.execute("CREATE INDEX source_document_batch ON source_document (batch_id)")


def downgrade() -> None:
    op.execute("ALTER TABLE source_document DROP COLUMN batch_id")
