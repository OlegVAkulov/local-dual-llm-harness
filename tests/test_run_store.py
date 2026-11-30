from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from orchestrator.run_store import RunStore, stable_sha


class RunStoreTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db_path = self.root / "runs.sqlite3"
        self.store = RunStore(self.db_path)
        self.inputs = {"brief": "Проверяем артефакт", "attachment_hashes": []}
        self.inputs_sha = self.store.start("run-a", "session-a", "turn-1", self.inputs)
        self.plan = {"path": "result.html", "required_checks": ["desktop", "mobile"]}

    def approve(self, run="run-a"):
        digest = self.store.register_plan(run, self.plan)
        self.store.approve_plan(run, digest, "independent-peer")
        return digest

    def prepare_candidate(self, content="new draft"):
        plan_sha = self.approve()
        return plan_sha, self.store.save_candidate("run-a", plan_sha, content, self.plan["path"])

    def record(self, plan_sha, candidate, check, passed=True, *, inputs_sha=None):
        self.store.record_check(
            "run-a", plan_sha, candidate, inputs_sha or self.inputs_sha, check, passed, {"result": passed}
        )

    def accept(self, plan_sha, candidate):
        for check in self.plan["required_checks"]:
            self.record(plan_sha, candidate, check)
        self.store.accept_candidate("run-a", plan_sha, candidate, self.plan["required_checks"])

    def test_restarts_same_input_and_prevents_identity_rebinding(self):
        restarted = RunStore(self.db_path)
        self.assertEqual(restarted.start("run-a", "session-a", "turn-1", dict(reversed(tuple(self.inputs.items())))),
                         self.inputs_sha)
        self.assertEqual(stable_sha(self.inputs), self.inputs_sha)
        failures = [
            ("run-b", "session-a", "turn-1", self.inputs),
            ("run-a", "session-a", "turn-2", self.inputs),
            ("run-a", "session-b", "turn-1", self.inputs),
            ("run-a", "session-a", "turn-1", {"brief": "different brief"}),
        ]
        for case in failures:
            with self.subTest(case=case), self.assertRaises(ValueError):
                restarted.start(*case)
        self.assertEqual(restarted.start("run-b", "session-a", "turn-2", self.inputs), self.inputs_sha)
        self.assertEqual(restarted.start("run-c", "session-b", "turn-1", self.inputs), self.inputs_sha)

    def test_plan_changes_and_return_to_old_digest_require_new_approval(self):
        plan_sha, draft = self.prepare_candidate("old revision")
        self.accept(plan_sha, draft)
        self.assertEqual(self.store.require_plan("run-a", plan_sha), self.plan)
        self.store.register_plan("run-a", {"path": "different.html"})
        with self.assertRaisesRegex(ValueError, "stale"):
            self.store.approve_plan("run-a", plan_sha, "late reviewer")
        self.assertEqual(self.store.draft("run-a", draft), b"old revision")
        self.assertEqual(self.store.register_plan("run-a", self.plan), plan_sha)
        with self.assertRaisesRegex(ValueError, "approval"):
            self.store.require_plan("run-a", plan_sha)
        self.store.approve_plan("run-a", plan_sha, "independent-peer")
        self.assertEqual(self.store.save_candidate("run-a", plan_sha, "old revision", self.plan["path"]), draft)
        self.assertEqual([item["plan_revision"] for item in self.store.drafts("run-a")], [1, 3])
        with self.assertRaisesRegex(ValueError, "has not passed"):
            self.store.accept_candidate("run-a", plan_sha, draft, self.plan["required_checks"])

    def test_approval_and_evidence_fail_closed_across_runs_and_revisions(self):
        plan_sha = self.store.register_plan("run-a", self.plan)
        with self.assertRaisesRegex(ValueError, "approval"):
            self.store.save_candidate("run-a", plan_sha, "unapproved", self.plan["path"])
        self.store.approve_plan("run-a", plan_sha, "independent-peer")
        draft = self.store.save_candidate("run-a", plan_sha, "candidate", self.plan["path"])
        self.store.start("run-b", "session-b", "turn-1", self.inputs)
        self.approve("run-b")
        with self.assertRaisesRegex(ValueError, "belong"):
            self.store.record_check("run-b", plan_sha, draft, self.inputs_sha, "desktop", True, {})
        with self.assertRaisesRegex(ValueError, "belong"):
            self.store.draft("run-b", draft)
        with self.assertRaisesRegex(ValueError, "input digest"):
            self.record(plan_sha, draft, "desktop", inputs_sha=stable_sha({"brief": "earlier input"}))
        self.record(plan_sha, draft, "desktop")
        with self.assertRaisesRegex(ValueError, "omitted"):
            self.store.accept_candidate("run-a", plan_sha, draft, ["desktop"])
        with self.assertRaisesRegex(ValueError, "mobile"):
            self.store.accept_candidate("run-a", plan_sha, draft, ["desktop", "mobile"])
        self.accept(plan_sha, draft)
        self.record(plan_sha, draft, "mobile", False)
        self.record(plan_sha, draft, "mobile", True)
        with self.assertRaisesRegex(ValueError, "accepted"):
            self.store.begin_delivery("run-a", draft, self.plan["path"])
        self.accept(plan_sha, draft)
        self.assertRegex(self.store.begin_delivery("run-a", draft, self.plan["path"]), r"^[0-9a-f]{64}$")

    def test_retains_distinct_exact_candidates_and_verifies_archived_bytes(self):
        plan_sha, first = self.prepare_candidate("строка\r\n")
        self.assertEqual(len(first), 64)
        second = self.store.save_candidate("run-a", plan_sha, "строка\n", self.plan["path"])
        self.assertNotEqual(first, second)
        self.assertEqual(self.store.save_candidate("run-a", plan_sha, "строка\n", self.plan["path"]), second)
        self.assertEqual([row["sha256"] for row in self.store.drafts("run-a")], [first, second])
        self.assertEqual(self.store.draft("run-a", first), "строка\r\n".encode("utf-8"))
        with self.assertRaisesRegex(ValueError, "approved plan output"):
            self.store.save_candidate("run-a", plan_sha, "строка\n", "other.html")
        with self.assertRaisesRegex(ValueError, "relative"):
            self.store.save_candidate("run-a", plan_sha, "path escape", "../other.html")
        (self.store.blob_root / second).write_bytes(b"wrong digest")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.store.draft("run-a", second)

    def test_reconciles_lost_receipt_across_process_lifetime_without_second_write(self):
        plan_sha, draft = self.prepare_candidate()
        self.accept(plan_sha, draft)
        actions = self.store.begin_delivery("run-a", draft, self.plan["path"])
        self.assertEqual(self.store.reconcile_delivery(actions, None), "retry")
        target = self.root / self.plan["path"]
        self.assertFalse(target.exists())
        target.write_bytes(self.store.draft("run-a", draft))
        restarted = RunStore(self.db_path)
        self.assertEqual(restarted.begin_delivery("run-a", draft, self.plan["path"]), actions)
        self.assertEqual(restarted.reconcile_delivery(actions, sha256(target.read_bytes()).hexdigest()), "delivered")
        self.assertEqual(restarted.reconcile_delivery(actions, None), "conflict")
        self.assertEqual(restarted.reconcile_delivery(actions, None, observable=False), "unknown")
        self.assertEqual(restarted.reconcile_delivery(actions, sha256(target.read_bytes()).hexdigest()), "delivered")
        self.assertEqual(target.read_bytes(), b"new draft")

    def test_previous_digest_is_immutable_and_stale_intent_cannot_retry(self):
        plan_sha, draft = self.prepare_candidate()
        self.accept(plan_sha, draft)
        previous = sha256(b"approved previous contents").hexdigest()
        foreign = sha256(b"outside change").hexdigest()
        action = self.store.begin_delivery("run-a", draft, self.plan["path"], previous)
        self.assertEqual(self.store.reconcile_delivery(action, foreign), "conflict")
        self.assertEqual(self.store.reconcile_delivery(action, previous), "retry")
        with self.assertRaisesRegex(ValueError, "different previous digest"):
            self.store.begin_delivery("run-a", draft, self.plan["path"], foreign)
        self.store.register_plan("run-a", {"path": "different.html"})
        self.assertEqual(self.store.reconcile_delivery(action, previous), "conflict")
        self.assertEqual(self.store.reconcile_delivery(action, draft), "delivered")

    def test_parallel_retries_deduplicate_candidates_and_delivery_intent(self):
        plan_sha = self.approve()
        with ThreadPoolExecutor(max_workers=4) as pool:
            saved = list(pool.map(lambda _: self.store.save_candidate("run-a", plan_sha, "same", "result.html"),
                                  range(8)))
            self.assertEqual(len(set(saved)), 1)
            self.assertEqual(len(self.store.drafts("run-a")), 1)
            self.accept(plan_sha, saved[0])
            actions = list(pool.map(lambda _: self.store.begin_delivery("run-a", saved[0], "result.html"), range(8)))
        self.assertEqual(len(set(actions)), 1)


if __name__ == "__main__":
    unittest.main()
