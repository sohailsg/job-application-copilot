"""JSON schemas the model must answer with (FRD 6.5, reduced to the fields each task uses)."""

JOB_EXTRACTION = {
    "type": "object", "required": ["title", "company", "min_experience_years", "requirements"],
    "additionalProperties": False,
    "properties": {
        "title": {"type": "string"},
        "company": {"type": ["string", "null"]},
        "min_experience_years": {"type": ["number", "null"]},
        "requirements": {"type": "array", "minItems": 1, "maxItems": 30, "items": {
            "type": "object", "required": ["text", "level"], "additionalProperties": False,
            "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 200},
                           "level": {"enum": ["must", "nice"]}}}}}}

RERANK = {
    "type": "object", "required": ["results"], "additionalProperties": False,
    "properties": {"results": {"type": "array", "items": {
        "type": "object", "required": ["requirement", "best", "verdict"], "additionalProperties": False,
        "properties": {"requirement": {"type": "integer", "minimum": 0},
                       "best": {"type": "integer", "minimum": -1},
                       "verdict": {"enum": ["matched", "partial", "gap"]}}}}}}

RESUME_DRAFT = {
    "type": "object", "required": ["summary", "lines"], "additionalProperties": False,
    "properties": {
        "summary": {"type": "object", "required": ["text", "sources"], "additionalProperties": False,
                    "properties": {"text": {"type": "string", "maxLength": 600},
                                   "sources": {"type": "array", "items": {"type": "integer"}}}},
        "lines": {"type": "array", "maxItems": 20, "items": {
            "type": "object", "required": ["id", "text"], "additionalProperties": False,
            "properties": {"id": {"type": "integer"}, "text": {"type": "string", "minLength": 1, "maxLength": 400}}}}}}

FIELD_MAPPING = {
    "type": "object", "required": ["fields"], "additionalProperties": False,
    "properties": {"fields": {"type": "array", "items": {
        "type": "object", "required": ["id", "path", "confidence"], "additionalProperties": False,
        "properties": {"id": {"type": "integer"}, "path": {"type": "string"},
                       "confidence": {"type": "number", "minimum": 0, "maximum": 1}}}}}}

ANSWER_DRAFT = {
    "type": "object", "required": ["answer", "sources"], "additionalProperties": False,
    "properties": {"answer": {"type": "string", "minLength": 1, "maxLength": 1200},
                   "sources": {"type": "array", "items": {"type": "integer"}}}}

FOLLOWUP_DRAFT = {
    "type": "object", "required": ["subject", "body"], "additionalProperties": False,
    "properties": {"subject": {"type": "string", "maxLength": 150}, "body": {"type": "string", "maxLength": 1200}}}

INTERVIEW_PREP = {
    "type": "object", "required": ["steps"], "additionalProperties": False,
    "properties": {"steps": {"type": "array", "maxItems": 5, "items": {
        "type": "object", "required": ["topic", "prepare"], "additionalProperties": False,
        "properties": {"topic": {"type": "string", "maxLength": 120},
                       "prepare": {"type": "string", "maxLength": 400}}}}}}
