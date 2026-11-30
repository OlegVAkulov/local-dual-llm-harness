import importlib.util
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from threading import Barrier

from orchestrator.execution_graph import PhaseUnavailable, run_phase


try:
    HAS_SQLITE_SAVER = importlib.util.find_spec("langgraph.checkpoint.sqlite") is not None
except ModuleNotFoundError:
    HAS_SQLITE_SAVER = False


@unittest.skipUnless(HAS_SQLITE_SAVER, "optional LangGraph SQLite support")
class ExecutionGraphTests(unittest.TestCase):
    def test_model_calls_overlap_in_the_same_phase(self):
        both_called = Barrier(2, timeout=3)

        def invoke(model):
            both_called.wait()
            return {"text": model}

        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "graph.sqlite"
            self.assertEqual(
                run_phase(db, "concurrent", ("inkling", "bonsai"), invoke),
                {"inkling": {"text": "inkling"}, "bonsai": {"text": "bonsai"}},
            )

    def test_successful_phase_is_reused_and_assignment_is_immutable(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "graph.sqlite"
            models = ("inkling", "bonsai")

            def invoke(model):
                return {"status": "pass", "text": model, "usage": {"completion_tokens": 4}}

            def unexpected(model):
                self.fail(f"{model} should come from the checkpoint")

            expected = {model: invoke(model) for model in models}
            self.assertEqual(run_phase(db, "first", models, invoke), expected)
            self.assertEqual(run_phase(db, "first", models, unexpected), expected)
            with self.assertRaisesRegex(ValueError, "different model assignment"):
                run_phase(db, "first", tuple(reversed(models)), unexpected)
            self.assertEqual(run_phase(db, "second", ("bonsai",), invoke), {"bonsai": expected["bonsai"]})

    def test_new_process_resumes_only_the_failed_model(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "graph.sqlite"
            script = textwrap.dedent(r"""
                import sqlite3
                import sys
                import time
                from contextlib import closing
                from pathlib import Path
                from orchestrator.execution_graph import PhaseUnavailable, run_phase

                db = Path(sys.argv[1])

                def invoke(model):
                    with db.with_name(model).open('a', encoding='utf-8') as log:
                        log.write('call\n')
                    if model == 'bonsai':
                        deadline = time.monotonic() + 3
                        while time.monotonic() < deadline:
                            with closing(sqlite3.connect(db, timeout=1)) as conn:
                                saved = conn.execute(
                                    'SELECT 1 FROM writes WHERE channel=? LIMIT 1', ('first',)
                                ).fetchone()
                            if saved:
                                return {'status': 'degraded'}
                            time.sleep(0.02)
                        raise AssertionError('the other branch was never checkpointed')
                    return {'status': 'pass', 'text': model}

                try:
                    run_phase(db, 'joint', ('inkling', 'bonsai'), invoke)
                except PhaseUnavailable:
                    sys.exit(23)
                raise AssertionError('a degraded reply should keep the branch pending')
            """)
            process = subprocess.run(
                [sys.executable, "-B", "-c", script, str(db)],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(process.returncode, 23, process.stderr)

            def retry(model):
                self.assertEqual(model, "bonsai")
                with db.with_name(model).open("a", encoding="utf-8") as log:
                    log.write("call\n")
                return {"status": "pass", "text": model}

            answer = run_phase(db, "joint", ("inkling", "bonsai"), retry)
            self.assertEqual(answer["inkling"], {"status": "pass", "text": "inkling"})
            self.assertEqual(answer["bonsai"], {"status": "pass", "text": "bonsai"})
            self.assertEqual(db.with_name("inkling").read_text(encoding="utf-8").splitlines(), ["call"])
            self.assertEqual(db.with_name("bonsai").read_text(encoding="utf-8").splitlines(), ["call", "call"])

    def test_invalid_models_fail_before_database_is_created(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "graph.sqlite"
            for models in [(), ("inkling", "inkling"), ("a", "b", "c")]:
                with self.subTest(models=models), self.assertRaisesRegex(ValueError, "distinct model IDs"):
                    run_phase(db, "x", models, self.fail)
            self.assertFalse(db.exists())
