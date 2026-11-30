from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from orchestrator import pilot_artifact_tool as artifact


def checksum(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


class PilotArtifactToolTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = temporary.name
        self.root = Path(self.workspace) / "isolated"
        self.root.mkdir()

    def test_publish_exact_utf8_and_retry_after_lost_receipt(self):
        path = "drafts/файл.txt"
        (self.root / "drafts").mkdir()
        content = "résumé\r\nбез изменения\n"
        digest = checksum(content)
        self.assertEqual(artifact.artifact_status(self.root, path),
                         {"status":"ok", "path":path, "sha256":None})
        first = artifact.artifact_publish(self.root, path, content, digest)
        self.assertEqual(first, {"status":"ok", "path":path, "sha256":digest, "published":True})
        target = self.root / path
        first_mtime = target.stat().st_mtime_ns
        self.assertEqual(target.read_bytes(), content.encode("utf-8"))
        self.assertEqual(artifact.artifact_status(self.root, path),
                         {"status":"ok", "path":path, "sha256":digest})
        self.assertEqual(artifact.artifact_publish(self.root, path, content, digest),
                         {**first, "published":False})
        self.assertEqual(target.stat().st_mtime_ns, first_mtime)
        self.assertEqual([entry.name for entry in target.parent.iterdir()], [target.name])

    def test_concurrent_writers_publish_only_one_new_file(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(
                lambda value: artifact.artifact_publish(self.root, "output", value, checksum(value)),
                ("a", "b"),
            ))
        self.assertEqual(sorted(item["status"] for item in results), ["conflict", "ok"])
        digest = hashlib.sha256((self.root / "output").read_bytes()).hexdigest()
        self.assertEqual({item["sha256"] for item in results}, {digest})
        self.assertEqual(sum(item.get("published", False) for item in results), 1)

    def test_previous_hash_does_not_overwrite_and_missing_previous_is_conflict(self):
        path = "output"
        target = self.root / path
        target.write_bytes(b"previous")
        replaced = artifact.artifact_publish(self.root, path, "new", checksum("new"), checksum("previous"))
        self.assertEqual((replaced["status"], replaced["sha256"]), ("conflict", checksum("previous")))
        self.assertEqual(target.read_bytes(), b"previous")
        target.unlink()
        recreated = artifact.artifact_publish(self.root, path, "new", checksum("new"), checksum("previous"))
        self.assertEqual((recreated["status"], recreated["sha256"]), ("conflict", None))
        self.assertFalse(target.exists())

    def test_incorrect_payload_hash_leaves_workspace_untouched(self):
        result = artifact.artifact_publish(self.root, "output", "one", checksum("two"))
        self.assertEqual(result["status"], "error")
        self.assertNotIn("sha256", result)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_failure_to_read_receipt_after_creation_is_reconciled(self):
        content = "new"
        digest = checksum(content)
        with patch.object(artifact._Parent, "read_hash", side_effect=[None, OSError("lost receipt")]):
            unknown = artifact.artifact_publish(self.root, "output", content, digest)
        self.assertEqual(unknown["status"], "error")
        self.assertNotIn("sha256", unknown)
        self.assertEqual((self.root / "output").read_bytes(), b"new")
        self.assertEqual(artifact.artifact_status(self.root, "output")["sha256"], digest)
        self.assertFalse(artifact.artifact_publish(self.root, "output", content, digest)["published"])

    def test_missing_parent_and_unreadable_file_are_errors(self):
        result = artifact.artifact_status(self.root, "unknown/output")
        self.assertEqual(result["status"], "error")
        self.assertNotIn("sha256", result)
        (self.root / "output").write_bytes(b"content")
        with patch.object(artifact.hashlib, "file_digest", side_effect=PermissionError("access denied")):
            inaccessible = artifact.artifact_status(self.root, "output")
            publish = artifact.artifact_publish(self.root, "output", "new", checksum("new"))
        self.assertEqual(inaccessible["status"], "error")
        self.assertNotIn("sha256", inaccessible)
        self.assertEqual(publish["status"], "error")
        self.assertEqual((self.root / "output").read_bytes(), b"content")

    def test_path_traversal_reserved_names_and_directory_target_are_rejected(self):
        (self.root / "directory").mkdir()
        for path in ("", ".", "../outside", "directory/../output", "/absolute", "T:/external",
                     "directory//output", "directory\\output", "file:stream", "CON.txt",
                     "LPT¹.txt", "file.", "directory", "directory/nested/"):
            with self.subTest(path=path):
                status = artifact.artifact_status(self.root, path)
                publish = artifact.artifact_publish(self.root, path, "text", checksum("text"))
                self.assertEqual(status["status"], "error")
                self.assertNotIn("sha256", status)
                self.assertEqual(publish["status"], "error")
        self.assertEqual([item.name for item in self.root.iterdir()], ["directory"])

    def test_links_are_rejected_as_target_parent_and_workspace(self):
        outside = Path(self.workspace) / "outside"
        outside.mkdir()
        original = outside / "fixture"
        original.write_bytes(b"safe")
        try:
            os.symlink(outside, self.root / "linked-parent", target_is_directory=True)
            os.symlink(original, self.root / "linked-file")
            os.symlink(outside / "absent", self.root / "dangling")
        except (NotImplementedError, OSError) as error:
            self.skipTest(f"Cannot create a link on this host: {error}")

        for root, path in ((self.root, "linked-parent/fixture"), (self.root, "linked-file"),
                           (self.root, "dangling"), (self.root / "linked-parent", "fixture")):
            with self.subTest(root=root, path=path):
                self.assertEqual(artifact.artifact_status(root, path)["status"], "error")
                self.assertEqual(artifact.artifact_publish(root, path, "altered", checksum("altered"))["status"],
                                 "error")
        self.assertEqual(original.read_bytes(), b"safe")
        self.assertFalse((outside / "absent").exists())

    @unittest.skipUnless(os.name == "nt", "NTFS directory junctions require Windows")
    def test_windows_junction_is_rejected_without_following_it(self):
        outside = Path(self.workspace) / "outside"
        outside.mkdir()
        junction = self.root / "junction"
        result = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/j", str(junction), str(outside)],
                                capture_output=True, check=False)
        if result.returncode:
            self.skipTest("Cannot create a junction on this filesystem")
        self.assertTrue(junction.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        self.addCleanup(junction.rmdir)
        self.assertEqual(artifact.artifact_status(self.root, "junction/output")["status"], "error")
        self.assertEqual(artifact.artifact_publish(self.root, "junction/output", "new", checksum("new"))["status"],
                         "error")
        self.assertEqual(artifact.artifact_publish(junction, "output", "new", checksum("new"))["status"], "error")
        self.assertEqual(list(outside.iterdir()), [])

    @unittest.skipUnless(os.name == "nt", "Windows directory share modes")
    def test_windows_parent_cannot_be_renamed_during_publication(self):
        with artifact._target(self.root, "output"):
            with self.assertRaises(PermissionError):
                self.root.rename(Path(self.workspace) / "renamed")


if __name__ == "__main__":
    unittest.main()
