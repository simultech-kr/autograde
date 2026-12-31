"""One current teacher comment per formal submission. Withdrawal forgets the text."""

SCHEMA = """
CREATE TABLE submission_guidance (
    submission_id TEXT PRIMARY KEY NOT NULL REFERENCES bundle_submission_receipts(submission_id),
    course_key TEXT NOT NULL REFERENCES admin_courses(course_key),
    assignment_id TEXT NOT NULL REFERENCES bundle_assignment_releases(assignment_id),
    student_id INTEGER NOT NULL REFERENCES platform_students(id),
    actor TEXT NOT NULL CHECK(length(actor) BETWEEN 1 AND 128),
    revision INTEGER NOT NULL CHECK(revision > 0),
    message TEXT NOT NULL CHECK(length(message) <= 1000),
    updated_at TEXT NOT NULL,
    acknowledged_at TEXT,
    CHECK(message <> '' OR acknowledged_at IS NULL)
);
CREATE INDEX idx_guidance_owner ON submission_guidance(course_key,student_id,assignment_id);
CREATE TRIGGER trg_submission_guidance_receipt
BEFORE INSERT ON submission_guidance
WHEN NOT EXISTS (
    SELECT 1 FROM bundle_submission_receipts c
    WHERE c.submission_id=NEW.submission_id AND c.course_key=NEW.course_key
      AND c.student_id=NEW.student_id AND c.assignment_id=NEW.assignment_id)
BEGIN SELECT RAISE(ABORT, 'guidance_receipt_mismatch'); END;
CREATE TRIGGER trg_submission_guidance_identity
BEFORE UPDATE OF submission_id,course_key,assignment_id,student_id ON submission_guidance
BEGIN SELECT RAISE(ABORT, 'guidance_identity_is_immutable'); END;
"""
