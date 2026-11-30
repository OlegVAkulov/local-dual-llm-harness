"""Durable boundaries for the opt-in Harness gateway pilot."""

import json
from pathlib import Path
import re
import tempfile
from uuid import uuid4

if __package__:
    from .execution_graph import run_phase
    from .run_store import RunStore, stable_sha
else:
    from execution_graph import run_phase
    from run_store import RunStore, stable_sha


SESSION_HEADER = "X-Harness-Pilot-Session"
TURN_HEADER = "X-Harness-Pilot-Turn"
STATUS_TOOL = "mcp__pilot_artifact__artifact_status"
PUBLISH_TOOL = "mcp__pilot_artifact__artifact_publish"
SHA = re.compile(r"[0-9a-f]{64}")
IDENTITY = re.compile(r"[A-Za-z0-9_.:-]{1,96}")


class PilotRuntime:
    def __init__(self, directory, preview_origin):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.preview_origin = preview_origin.rstrip("/")
        self.store = RunStore(self.directory / "runs.sqlite")
        self.checkpoints = self.directory / "phases.sqlite"
        self.replies = self.directory / "replies"
        self.replies.mkdir(exist_ok=True)

    @staticmethod
    def identity(headers):
        session = headers.get(SESSION_HEADER, "")
        turn = headers.get(TURN_HEADER, "")
        if not IDENTITY.fullmatch(session) or not IDENTITY.fullmatch(turn):
            raise ValueError("Профиль пилота должен передать идентификаторы сеанса и хода.")
        return session, turn

    @staticmethod
    def run_id(identity):
        return stable_sha(list(identity))[:32]

    @staticmethod
    def request_id(identity, messages, tools):
        return stable_sha([list(identity), messages, tools])

    def cached_reply(self, request_id):
        file = self.replies / f"{request_id}.json"
        return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None

    def save_reply(self, request_id, reply):
        existing = self.cached_reply(request_id)
        normalized = json.loads(json.dumps(reply, ensure_ascii=False))
        if existing is not None:
            if existing != normalized:
                raise ValueError("Для запроса уже сохранён другой ответ.")
            return
        with tempfile.NamedTemporaryFile(dir=self.replies, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(normalized, ensure_ascii=False).encode("utf-8"))
        try:
            temporary.replace(self.replies / f"{request_id}.json")
        finally:
            temporary.unlink(missing_ok=True)

    def phase(self, role, material, run_directory, phase, max_tokens, ask):
        key = stable_sha([str(run_directory), phase, role, material, max_tokens])

        def execute(model):
            attempt = run_directory / "attempts" / f"{phase}-{model}-{uuid4().hex[:12]}"
            attempt.mkdir(parents=True)
            return ask(model, role, material[model], attempt, phase, max_tokens)

        return run_phase(self.checkpoints, key, tuple(material), execute)

    def single_ask(self, model, role, content, directory, phase, max_tokens, ask):
        return self.phase(role, {model: content}, directory, phase, max_tokens, ask)[model]

    def preview(self, run_id, digest=None):
        path = f"/drafts/{run_id}"
        return self.preview_origin + path + (f"/{digest}" if digest else "")

    def archive_message(self, run_id, digest, *, delivered=False):
        label = "Открыть записанную версию" if delivered else "Открыть черновик"
        return f"[{label}]({self.preview(run_id, digest)}) · [Все версии]({self.preview(run_id)})"


def plan_verifier(proposed, tools, defaults):
    """Bind a concrete staged verifier and its options before independent approval."""
    bound_fields = {"staged_content", "expected_sha256"}

    def select(name, options):
        schema = tools.get(name, {}).get("parameters", {})
        properties = schema.get("properties", {})
        if not bound_fields <= properties.keys() or not isinstance(options, dict):
            return None
        arguments = {**defaults.get(name, {}), **options}
        for excluded in bound_fields | {"rollback_sha256"}:
            arguments.pop(excluded, None)
        if arguments.keys() - properties.keys() or set(schema.get("required", [])) - arguments.keys() - bound_fields:
            return None
        return {"name": name, "arguments": arguments}

    if proposed is None:
        choices = [selection for name in tools if (selection := select(name, {}))]
        return choices[0] if len(choices) == 1 else None
    if not isinstance(proposed, dict) or not isinstance(proposed.get("name"), str):
        return None
    return select(proposed["name"], proposed.get("arguments", {}))


def valid_pilot_layout(plan, slots):
    """Disallow ambiguous mode and inert insertion points before pursuing the plan."""
    if plan.get("format") == "files":
        return False
    if plan.get("mode") == "solver-verifier":
        return "template" not in plan
    template = plan.get("template")
    if plan.get("mode") != "parallel" or not isinstance(template, str):
        return False
    executable = re.sub(r"/\*.*?\*/|<!--.*?-->", "", template, flags=re.S)
    return all(re.search(rf"(?m)^[ \t]*{re.escape(slot)}[ \t]*\r?$", executable) for slot in slots)


def required_evidence(verifier, report, *, required_stages=(), temporal_stages=(), default_times=()):
    """Verify that an exact report includes every explicitly requested temporal observation."""
    if report.get("status") != "pass":
        return False
    options = verifier["arguments"]
    timeline = options.get("timeline_seconds")
    probes = options.get("structure_probes") or []
    if timeline is None and not probes and not required_stages:
        return True
    keys = set(map(str, timeline if timeline is not None else default_times))
    checks = report.get("checks")
    if not isinstance(checks, list):
        return False
    if required_stages:
        viewports = {row.get("stage"): row for row in checks if isinstance(row, dict)}
        if not set(required_stages) <= viewports.keys() or len(viewports) != len(checks):
            return False
        if any(viewports[stage].get("failures") != [] for stage in required_stages):
            return False
        if not keys and not probes:
            return True
    else:
        viewports = {}
    temporal = ([viewports.get(stage) for stage in temporal_stages] if temporal_stages else
                [row for row in checks if isinstance(row, dict) and "timeline" in row])
    if not temporal or not keys:
        return False
    for row in temporal:
        if row is None:
            return False
        frames = row.get("timeline")
        if not isinstance(frames, dict) or not keys <= set(frames):
            return False
        if any(not isinstance(frames[key], str) or not frames[key] for key in keys):
            return False
        if probes:
            measurements = row.get("measurements")
            if not isinstance(measurements, dict):
                return False
            for key in keys:
                readings = measurements.get(key)
                if not isinstance(readings, list):
                    return False
                for probe in probes:
                    if not any(isinstance(reading, dict) and reading.get("label") == probe["label"]
                               and reading.get("pass") is True and type(reading.get("ratio")) in {int, float}
                               and probe["min_edge_ratio"] <= reading["ratio"] <= 1 for reading in readings):
                        return False
    return True


def observed_digest(receipt, path):
    if not isinstance(receipt, dict) or receipt.get("status") != "ok" or receipt.get("path") != path:
        return False, None
    if "sha256" not in receipt:
        return False, None
    digest = receipt["sha256"]
    return (True, digest) if digest is None or isinstance(digest, str) and SHA.fullmatch(digest) else (False, None)
