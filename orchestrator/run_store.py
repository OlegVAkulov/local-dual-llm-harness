"""Persist reviewed plans, exact artifacts, evidence and delivery receipts."""

from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile


_SHA256 = re.compile(r"[0-9a-f]{64}")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    turn_id TEXT NOT NULL,
    inputs_json TEXT NOT NULL,
    inputs_sha TEXT NOT NULL,
    plan_revision INTEGER,
    acceptance_id INTEGER,
    UNIQUE (session_id, turn_id)
);
CREATE TABLE IF NOT EXISTS plan_revisions (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    revision INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    plan_json TEXT NOT NULL,
    PRIMARY KEY (run_id, revision)
);
CREATE TABLE IF NOT EXISTS plan_approvals (
    run_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    reviewer TEXT NOT NULL,
    PRIMARY KEY (run_id, revision, reviewer),
    FOREIGN KEY (run_id, revision) REFERENCES plan_revisions(run_id, revision)
);
CREATE TABLE IF NOT EXISTS candidates (
    ordinal INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    path TEXT NOT NULL,
    UNIQUE (run_id, revision, sha256),
    FOREIGN KEY (run_id, revision) REFERENCES plan_revisions(run_id, revision)
);
CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY,
    candidate_id INTEGER NOT NULL REFERENCES candidates(ordinal),
    check_id TEXT NOT NULL,
    passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
    details_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS evidence_candidate_check ON evidence(candidate_id, check_id, id);
CREATE TABLE IF NOT EXISTS acceptances (
    id INTEGER PRIMARY KEY,
    candidate_id INTEGER NOT NULL REFERENCES candidates(ordinal),
    required_checks_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deliveries (
    action_id TEXT PRIMARY KEY,
    candidate_id INTEGER NOT NULL UNIQUE REFERENCES candidates(ordinal),
    previous_sha TEXT,
    delivered INTEGER NOT NULL DEFAULT 0 CHECK (delivered IN (0, 1))
);
CREATE TABLE IF NOT EXISTS delivery_receipts (
    id INTEGER PRIMARY KEY,
    action_id TEXT NOT NULL REFERENCES deliveries(action_id),
    observed_sha TEXT,
    outcome TEXT NOT NULL CHECK (outcome IN ('delivered', 'retry', 'conflict', 'unknown'))
);
"""


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def stable_sha(value):
    """Hash a JSON value independently of object-key order."""
    return _sha(_canonical(value).encode("utf-8"))


def _identifier(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a nonempty string")


def _optional_sha(value):
    if value is not None and (not isinstance(value, str) or not _SHA256.fullmatch(value)):
        raise ValueError("expected a lowercase SHA-256 digest")


def _relative_path(path):
    _identifier(path, "candidate path")
    if any(part in {"", ".", ".."} for part in path.split("/")) or re.search(r"[\\:\x00-\x1f]", path):
        raise ValueError("candidate path must be relative and normalized")


def _check_ids(checks):
    if isinstance(checks, (str, bytes)):
        raise ValueError("required checks must be a collection of check IDs")
    items = tuple(checks)
    if not items:
        raise ValueError("acceptance requires at least one check")
    for check in items:
        _identifier(check, "check ID")
    return sorted(set(items))


class RunStore:
    """A local SQLite journal with content-addressed UTF-8 draft files."""

    def __init__(self, db_path, blob_root=None):
        self.db_path = Path(db_path)
        self.blob_root = Path(blob_root) if blob_root is not None else self.db_path.with_suffix(".blobs")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.blob_root.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @contextmanager
    def _transaction(self, write=True):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def start(self, run_id, session_id, turn_id, inputs):
        for label, value in (("run ID", run_id), ("session ID", session_id), ("turn ID", turn_id)):
            _identifier(value, label)
        inputs_json = _canonical(inputs)
        inputs_sha = _sha(inputs_json.encode("utf-8"))
        with self._transaction() as db:
            rows = db.execute(
                """SELECT run_id, session_id, turn_id, inputs_json, inputs_sha FROM runs
                   WHERE run_id = ? OR (session_id = ? AND turn_id = ?)""",
                (run_id, session_id, turn_id),
            ).fetchall()
            identity = (run_id, session_id, turn_id, inputs_json, inputs_sha)
            if rows:
                if len(rows) != 1 or tuple(rows[0]) != identity:
                    raise ValueError("run identity or inputs already belong to a different execution")
            else:
                db.execute(
                    "INSERT INTO runs(run_id, session_id, turn_id, inputs_json, inputs_sha) VALUES (?, ?, ?, ?, ?)",
                    identity,
                )
        return inputs_sha

    def inputs(self, run_id):
        with self._transaction(write=False) as db:
            return json.loads(self._run(db, run_id)["inputs_json"])

    @staticmethod
    def _run(db, run_id):
        row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise ValueError("unknown run")
        return row

    def register_plan(self, run_id, plan):
        if not isinstance(plan, dict):
            raise ValueError("plan must be a JSON object")
        if "path" in plan:
            _relative_path(plan["path"])
        if "required_checks" in plan:
            if not isinstance(plan["required_checks"], list):
                raise ValueError("plan required_checks must be a JSON array")
            _check_ids(plan["required_checks"])
        payload = _canonical(plan)
        plan_sha = _sha(payload.encode("utf-8"))
        with self._transaction() as db:
            run = self._run(db, run_id)
            revision = run["plan_revision"]
            previous = db.execute(
                "SELECT sha256 FROM plan_revisions WHERE run_id = ? AND revision = ?",
                (run_id, revision),
            ).fetchone()
            if previous is not None and previous["sha256"] == plan_sha:
                return plan_sha
            revision = (revision or 0) + 1
            db.execute("INSERT INTO plan_revisions VALUES (?, ?, ?, ?)", (run_id, revision, plan_sha, payload))
            db.execute(
                "UPDATE runs SET plan_revision = ?, acceptance_id = NULL WHERE run_id = ?", (revision, run_id)
            )
        return plan_sha

    def _current_plan(self, db, run_id, plan_sha):
        run = self._run(db, run_id)
        plan = db.execute(
            "SELECT * FROM plan_revisions WHERE run_id = ? AND revision = ?", (run_id, run["plan_revision"])
        ).fetchone()
        if plan is None or plan["sha256"] != plan_sha:
            raise ValueError("stale or unknown plan")
        return run, plan

    def approve_plan(self, run_id, plan_sha, reviewer):
        _identifier(reviewer, "reviewer")
        with self._transaction() as db:
            _, plan = self._current_plan(db, run_id, plan_sha)
            db.execute(
                "INSERT OR IGNORE INTO plan_approvals VALUES (?, ?, ?)", (run_id, plan["revision"], reviewer)
            )

    def _approved_plan(self, db, run_id, plan_sha):
        run, plan = self._current_plan(db, run_id, plan_sha)
        if db.execute(
            "SELECT 1 FROM plan_approvals WHERE run_id = ? AND revision = ?", (run_id, plan["revision"])
        ).fetchone() is None:
            raise ValueError("current plan has no recorded approval")
        return run, plan

    def require_plan(self, run_id, plan_sha):
        with self._transaction(write=False) as db:
            _, plan = self._approved_plan(db, run_id, plan_sha)
            return json.loads(plan["plan_json"])

    def _write_blob(self, digest, content):
        path = self.blob_root / digest
        if path.exists():
            if path.read_bytes() != content:
                raise ValueError("existing artifact blob does not match its digest")
            return
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.blob_root, delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    @staticmethod
    def _candidate(db, run_id, revision, candidate_sha):
        candidate = db.execute(
            "SELECT * FROM candidates WHERE run_id = ? AND revision = ? AND sha256 = ?",
            (run_id, revision, candidate_sha),
        ).fetchone()
        if candidate is None:
            raise ValueError("candidate does not belong to this plan revision")
        return candidate

    def save_candidate(self, run_id, plan_sha, content, path):
        _relative_path(path)
        if not isinstance(content, str):
            raise ValueError("candidate must be UTF-8 text")
        data = content.encode("utf-8")
        digest = _sha(data)
        with self._transaction() as db:
            _, plan = self._approved_plan(db, run_id, plan_sha)
            planned_path = json.loads(plan["plan_json"]).get("path")
            if planned_path is not None and planned_path != path:
                raise ValueError("candidate path differs from the approved plan output")
            db.execute(
                "INSERT OR IGNORE INTO candidates(run_id, revision, sha256, path) VALUES (?, ?, ?, ?)",
                (run_id, plan["revision"], digest, path),
            )
            candidate = self._candidate(db, run_id, plan["revision"], digest)
            if candidate["path"] != path:
                raise ValueError("candidate already belongs to a different output path")
            self._write_blob(digest, data)
        return digest

    def draft(self, run_id, digest):
        _optional_sha(digest)
        with self._transaction(write=False) as db:
            if db.execute(
                "SELECT 1 FROM candidates WHERE run_id = ? AND sha256 = ?", (run_id, digest)
            ).fetchone() is None:
                raise ValueError("draft does not belong to this run")
        data = (self.blob_root / digest).read_bytes()
        if _sha(data) != digest:
            raise ValueError("artifact blob no longer matches its digest")
        return data

    def drafts(self, run_id):
        with self._transaction(write=False) as db:
            self._run(db, run_id)
            rows = db.execute(
                """SELECT c.ordinal, c.path, c.sha256, c.revision AS plan_revision, p.sha256 AS plan_sha
                   FROM candidates c JOIN plan_revisions p ON p.run_id = c.run_id AND p.revision = c.revision
                   WHERE c.run_id = ? ORDER BY c.ordinal""",
                (run_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def record_check(self, run_id, plan_sha, candidate_sha, inputs_sha, check_id, passed, details):
        _identifier(check_id, "check ID")
        if type(passed) is not bool:
            raise ValueError("check result must be a boolean")
        with self._transaction() as db:
            run, plan = self._approved_plan(db, run_id, plan_sha)
            if run["inputs_sha"] != inputs_sha:
                raise ValueError("check input digest does not match the run")
            candidate = self._candidate(db, run_id, plan["revision"], candidate_sha)
            db.execute(
                "INSERT INTO evidence(candidate_id, check_id, passed, details_json) VALUES (?, ?, ?, ?)",
                (candidate["ordinal"], check_id, int(passed), _canonical(details)),
            )
            if not passed:
                accepted = db.execute(
                    "SELECT * FROM acceptances WHERE id = ? AND candidate_id = ?",
                    (run["acceptance_id"], candidate["ordinal"]),
                ).fetchone()
                if accepted is not None and check_id in json.loads(accepted["required_checks_json"]):
                    db.execute("UPDATE runs SET acceptance_id = NULL WHERE run_id = ?", (run_id,))

    def accept_candidate(self, run_id, plan_sha, candidate_sha, required_checks):
        check_ids = _check_ids(required_checks)
        required_json = _canonical(check_ids)
        with self._transaction() as db:
            run, plan = self._approved_plan(db, run_id, plan_sha)
            planned_checks = set(json.loads(plan["plan_json"]).get("required_checks", ()))
            if not planned_checks.issubset(check_ids):
                raise ValueError("acceptance omitted required checks from the approved plan")
            candidate = self._candidate(db, run_id, plan["revision"], candidate_sha)
            for check in check_ids:
                observed = db.execute(
                    "SELECT passed FROM evidence WHERE candidate_id = ? AND check_id = ? ORDER BY id DESC LIMIT 1",
                    (candidate["ordinal"], check),
                ).fetchone()
                if observed is None or not observed["passed"]:
                    raise ValueError(f"required check has not passed: {check}")
            current = db.execute(
                "SELECT id FROM acceptances WHERE id = ? AND candidate_id = ? AND required_checks_json = ?",
                (run["acceptance_id"], candidate["ordinal"], required_json),
            ).fetchone()
            if current is None:
                acceptance = db.execute(
                    "INSERT INTO acceptances(candidate_id, required_checks_json) VALUES (?, ?)",
                    (candidate["ordinal"], required_json),
                ).lastrowid
                db.execute("UPDATE runs SET acceptance_id = ? WHERE run_id = ?", (acceptance, run_id))

    def begin_delivery(self, run_id, candidate_sha, path, previous_sha=None):
        _relative_path(path)
        _optional_sha(previous_sha)
        with self._transaction() as db:
            run = self._run(db, run_id)
            candidate = self._candidate(db, run_id, run["plan_revision"], candidate_sha)
            if candidate["path"] != path:
                raise ValueError("delivery path does not match the accepted candidate")
            accepted = db.execute(
                "SELECT 1 FROM acceptances WHERE id = ? AND candidate_id = ?",
                (run["acceptance_id"], candidate["ordinal"]),
            ).fetchone()
            if accepted is None:
                raise ValueError("candidate is not currently accepted")
            action_id = stable_sha([run_id, run["plan_revision"], candidate_sha, path, previous_sha])
            existing = db.execute(
                "SELECT action_id FROM deliveries WHERE candidate_id = ?", (candidate["ordinal"],)
            ).fetchone()
            if existing is None:
                db.execute(
                    "INSERT INTO deliveries(action_id, candidate_id, previous_sha) VALUES (?, ?, ?)",
                    (action_id, candidate["ordinal"], previous_sha),
                )
            elif existing["action_id"] != action_id:
                raise ValueError("delivery already started with a different previous digest")
            return action_id

    def reconcile_delivery(self, action_id, observed_sha, *, observable=True):
        _optional_sha(observed_sha)
        with self._transaction() as db:
            action = db.execute(
                """SELECT d.*, c.sha256 AS candidate_sha, c.revision, r.plan_revision, a.candidate_id AS accepted_id
                   FROM deliveries d JOIN candidates c ON c.ordinal = d.candidate_id
                   JOIN runs r ON r.run_id = c.run_id LEFT JOIN acceptances a ON a.id = r.acceptance_id
                   WHERE d.action_id = ?""",
                (action_id,),
            ).fetchone()
            if action is None:
                raise ValueError("unknown delivery action")
            if not observable:
                outcome = "unknown"
            elif observed_sha == action["candidate_sha"]:
                outcome = "delivered"
                db.execute("UPDATE deliveries SET delivered = 1 WHERE action_id = ?", (action_id,))
            elif (not action["delivered"] and action["plan_revision"] == action["revision"]
                  and action["accepted_id"] == action["candidate_id"] and observed_sha == action["previous_sha"]):
                outcome = "retry"
            else:
                outcome = "conflict"
            db.execute(
                "INSERT INTO delivery_receipts(action_id, observed_sha, outcome) VALUES (?, ?, ?)",
                (action_id, observed_sha if observable else None, outcome),
            )
        return outcome
