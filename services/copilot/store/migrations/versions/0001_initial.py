"""Initial schema: the tables of FRD 6.6, plus accounts, inbox and processed jobs.

This file is the source of truth for the schema. Tables that later milestones fill in detail keep the
key columns from FRD 6.6 and a jsonb column for the document defined in FRD 6.5.

Row-level security: every table in USER_TABLES gets the own_rows policy. The platform tables in the
second group have no policy because they are read before a user is known (accounts, tokens) or by a
process that serves all users (outbox dispatcher, dead letters, job dedup). They hold IDs and
references only, never document text.
"""
from alembic import op

revision = "0001"
down_revision = None

EMB = "vector(768)"

USER_TABLES = {
    "source_document": """
        doc_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        sha256 text NOT NULL,
        filename text NOT NULL,
        mime text NOT NULL,
        size_bytes bigint NOT NULL,
        storage_path text NOT NULL,
        parse_status text NOT NULL DEFAULT 'received',
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (user_id, sha256)""",
    "candidate_profile": """
        user_id uuid NOT NULL,
        profile_version integer NOT NULL,
        status text NOT NULL DEFAULT 'draft',
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, profile_version)""",
    "profile_item": """
        item_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        profile_version integer NOT NULL,
        item_type text NOT NULL,
        confirmed boolean NOT NULL DEFAULT false,
        source_doc_id uuid REFERENCES source_document(doc_id) ON DELETE SET NULL,
        data jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "profile_item_embedding": f"""
        item_id uuid PRIMARY KEY REFERENCES profile_item(item_id) ON DELETE CASCADE,
        user_id uuid NOT NULL,
        embedding {EMB} NOT NULL,
        embedding_model_id text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "job_description": """
        job_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        canonical_url text,
        text_sha256 text NOT NULL,
        source text,
        status text NOT NULL DEFAULT 'received',
        raw_text text NOT NULL,
        extraction jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (user_id, text_sha256)""",
    "jd_requirement_embedding": f"""
        requirement_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        job_id uuid NOT NULL REFERENCES job_description(job_id) ON DELETE CASCADE,
        user_id uuid NOT NULL,
        requirement_text text NOT NULL,
        level text NOT NULL,
        embedding {EMB} NOT NULL,
        embedding_model_id text NOT NULL""",
    "fit_report": """
        fit_report_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        job_id uuid NOT NULL REFERENCES job_description(job_id) ON DELETE CASCADE,
        profile_version integer NOT NULL,
        band text NOT NULL,
        skill_score integer NOT NULL,
        eligible boolean NOT NULL,
        report jsonb NOT NULL,
        user_decision text,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (job_id, profile_version)""",
    "resume_version": """
        resume_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        job_id uuid NOT NULL REFERENCES job_description(job_id) ON DELETE CASCADE,
        cycle_no integer NOT NULL,
        ats_score integer,
        status text NOT NULL DEFAULT 'draft',
        blocks jsonb NOT NULL,
        file_refs jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (job_id, cycle_no)""",
    "edit_record": """
        edit_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        resume_id uuid NOT NULL REFERENCES resume_version(resume_id) ON DELETE CASCADE,
        before jsonb NOT NULL,
        after jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "form_field_mapping": """
        mapping_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        portal_domain text NOT NULL,
        field_label text NOT NULL,
        profile_path text NOT NULL,
        confidence real,
        updated_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (user_id, portal_domain, field_label)""",
    "approved_answer": f"""
        answer_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        question text NOT NULL,
        answer text NOT NULL,
        question_embedding {EMB},
        embedding_model_id text,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "application_record": """
        application_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        job_id uuid REFERENCES job_description(job_id) ON DELETE SET NULL,
        resume_id uuid REFERENCES resume_version(resume_id) ON DELETE SET NULL,
        application_draft_id uuid NOT NULL,
        source text,
        portal_url text,
        status text NOT NULL DEFAULT 'applied',
        applied_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (user_id, application_draft_id)""",
    "status_history": """
        id bigserial PRIMARY KEY,
        user_id uuid NOT NULL,
        application_id uuid NOT NULL REFERENCES application_record(application_id) ON DELETE CASCADE,
        from_status text,
        to_status text NOT NULL,
        reason text,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "follow_up": """
        follow_up_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        application_id uuid NOT NULL REFERENCES application_record(application_id) ON DELETE CASCADE,
        draft jsonb,
        due_at timestamptz,
        sent_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "outcome_event": """
        outcome_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        application_id uuid NOT NULL REFERENCES application_record(application_id) ON DELETE CASCADE,
        outcome_type text NOT NULL,
        source text,
        detail jsonb,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "timer": """
        timer_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        application_id uuid NOT NULL REFERENCES application_record(application_id) ON DELETE CASCADE,
        timer_type text NOT NULL,
        due_at timestamptz NOT NULL,
        fired_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "learning_signal": """
        signal_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        type text NOT NULL,
        weight real NOT NULL DEFAULT 1,
        ref jsonb,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "user_preference": """
        user_id uuid PRIMARY KEY,
        preferences jsonb NOT NULL DEFAULT '{}'::jsonb,
        updated_at timestamptz NOT NULL DEFAULT now()""",
    "consent_record": """
        consent_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        consent_type text NOT NULL CHECK (consent_type IN ('data_processing', 'cloud_models', 'learning', 'email_access')),
        granted_at timestamptz NOT NULL DEFAULT now(),
        revoked_at timestamptz""",
    "idempotency_key": """
        user_id uuid NOT NULL,
        key text NOT NULL,
        request_sha256 text NOT NULL,
        status_code integer,
        response jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, key)""",
    "inbox": """
        seq bigserial PRIMARY KEY,
        user_id uuid NOT NULL,
        kind text NOT NULL,
        ref jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        delivered_at timestamptz""",
    "audit_log": """
        audit_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        task_id text NOT NULL,
        model_id text,
        input_refs jsonb,
        output_ref jsonb,
        created_at timestamptz NOT NULL DEFAULT now()""",
}

PLATFORM_TABLES = {
    "app_user": """
        user_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        email text NOT NULL UNIQUE,
        password_hash text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "session_token": """
        token_sha256 text PRIMARY KEY,
        user_id uuid NOT NULL REFERENCES app_user(user_id) ON DELETE CASCADE,
        created_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL""",
    "outbox": """
        outbox_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL,
        kind text NOT NULL,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        published_at timestamptz,
        attempts integer NOT NULL DEFAULT 0,
        last_error text""",
    "processed_job": """
        job_key text PRIMARY KEY,
        job_type text NOT NULL,
        result jsonb,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "dead_letter": """
        dead_letter_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid,
        source text NOT NULL,
        task_ref text NOT NULL,
        error_code text,
        error_message text,
        created_at timestamptz NOT NULL DEFAULT now()""",
    "prompt_registry": """
        name text NOT NULL,
        version integer NOT NULL,
        sha256 text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (name, version)""",
    "llm_call_metric": """
        id bigserial PRIMARY KEY,
        ts timestamptz NOT NULL DEFAULT now(),
        trace_id text NOT NULL,
        user_hash text NOT NULL,
        task_id text NOT NULL,
        route text NOT NULL,
        model_id text,
        prompt_name text,
        prompt_version integer,
        tokens_in integer NOT NULL DEFAULT 0,
        tokens_out integer NOT NULL DEFAULT 0,
        latency_ms integer NOT NULL,
        cache_hit boolean NOT NULL DEFAULT false,
        validation text NOT NULL,
        error_code text""",
}

INDEXES = [
    "CREATE INDEX profile_item_embedding_hnsw ON profile_item_embedding USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)",
    "CREATE INDEX approved_answer_hnsw ON approved_answer USING hnsw (question_embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)",
    "CREATE UNIQUE INDEX job_description_url ON job_description (user_id, canonical_url) WHERE canonical_url IS NOT NULL",
    "CREATE INDEX profile_item_version ON profile_item (user_id, profile_version)",
    "CREATE INDEX timer_due ON timer (fired_at, due_at)",
    "CREATE INDEX outbox_pending ON outbox (created_at) WHERE published_at IS NULL",
    "CREATE INDEX inbox_user_seq ON inbox (user_id, seq)",
    "CREATE INDEX llm_call_metric_ts ON llm_call_metric (ts)",
]

POLICY = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    for name, columns in {**PLATFORM_TABLES, **USER_TABLES}.items():
        op.execute(f"CREATE TABLE {name} ({columns})")
    for statement in INDEXES:
        op.execute(statement)
    for name in USER_TABLES:
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY own_rows ON {name} USING ({POLICY}) WITH CHECK ({POLICY})")


def downgrade() -> None:
    for name in reversed(list({**PLATFORM_TABLES, **USER_TABLES})):
        op.execute(f"DROP TABLE IF EXISTS {name} CASCADE")
