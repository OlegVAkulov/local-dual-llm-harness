import json
from pathlib import Path
import tempfile
import unittest

from orchestrator.workspace_context import writable_workspace


def reminder(working, allowed, mode="workspace-write"):
    return (f"Current working directory: {json.dumps(str(working))}.\r\n\r\n"
            f"Current DSH file policy: {mode}. Changes may affect the session workspace: "
            f"{json.dumps(str(allowed))}. Some temporary areas may be writable.")


class WorkspaceContextTests(unittest.TestCase):
    def test_scope_follows_each_client_working_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ("Folder one", "Папка два"):
                opened = Path(directory, name)
                opened.mkdir()
                self.assertEqual(writable_workspace(reminder(opened, opened)), opened.resolve())

    def test_ambiguous_or_read_only_context_holds_delivery(self):
        with tempfile.TemporaryDirectory() as directory:
            opened = Path(directory)
            other = opened / "different"
            other.mkdir()
            self.assertIsNone(writable_workspace(reminder(opened, other)))
            self.assertIsNone(writable_workspace(reminder(opened, opened, "read-only")))
            self.assertIsNone(writable_workspace(reminder("relative", "relative")))
            self.assertIsNone(writable_workspace(reminder(opened / "missing", opened / "missing")))
