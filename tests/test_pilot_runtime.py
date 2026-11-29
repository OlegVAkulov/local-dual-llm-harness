import copy
from pathlib import Path
import tempfile
import unittest

from orchestrator.pilot_runtime import (
    PilotRuntime, SESSION_HEADER, TURN_HEADER, observed_digest, plan_verifier, required_evidence,
    valid_pilot_layout,
)


class PilotRuntimeTests(unittest.TestCase):
    def test_request_replay_survives_restart_and_keeps_turns_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = PilotRuntime(Path(directory), "http://localhost:8000")
            first = runtime.identity({SESSION_HEADER: "session-a", TURN_HEADER: "turn-1"})
            next_turn = runtime.identity({SESSION_HEADER: "session-a", TURN_HEADER: "turn-2"})
            messages = [{"role": "user", "content": "the same request"}]
            request = runtime.request_id(first, messages, [])
            runtime.save_reply(request, ["recorded", [], "run", "check"])
            restarted = PilotRuntime(Path(directory), "http://localhost:8000")
            self.assertEqual(restarted.cached_reply(request), ["recorded", [], "run", "check"])
            self.assertNotEqual(request, restarted.request_id(next_turn, messages, []))
            self.assertNotEqual(runtime.run_id(first), runtime.run_id(next_turn))
            with self.assertRaises(ValueError):
                restarted.identity({SESSION_HEADER: "session-a"})

    def test_canvas_pass_requires_mobile_resize_and_actual_probe_measurements(self):
        verifier = {"name": "mcp__qa__check_car", "arguments": {"timeline_seconds": [0, 2],
                    "structure_probes": [{"label": "verge", "min_edge_ratio": 0.02}]}}
        row = {"failures": [], "timeline": {"0": "first.png", "2": "last.png"},
               "measurements": {key: [{"label": "verge", "pass": True, "ratio": 0.04}] for key in ("0", "2")}}
        report = {"status": "pass", "checks": [dict(row, stage="desktop"), dict(row, stage="mobile"),
                                               {"stage": "desktop-to-mobile", "failures": []}]}
        policy = {"required_stages": ("desktop", "mobile", "desktop-to-mobile"),
                  "temporal_stages": ("desktop", "mobile"), "default_times": (0, 4, 10)}
        self.assertTrue(required_evidence(verifier, report, **policy))
        for defect in ("missing mobile", "missing resize", "missing late frame", "below threshold"):
            with self.subTest(defect=defect):
                broken = copy.deepcopy(report)
                if defect == "missing mobile":
                    del broken["checks"][1]
                elif defect == "missing resize":
                    del broken["checks"][2]
                elif defect == "missing late frame":
                    del broken["checks"][1]["timeline"]["2"]
                else:
                    broken["checks"][1]["measurements"]["2"][0]["ratio"] = 0.005
                self.assertFalse(required_evidence(verifier, broken, **policy))

    def test_non_temporal_verifier_needs_no_canvas_fields(self):
        verifier = {"name": "mcp__ledger__verify_totals", "arguments": {"currency": "EUR"}}
        self.assertTrue(required_evidence(verifier, {"status": "pass"}))
        self.assertFalse(required_evidence(verifier, {"status": "fail"}))

    def test_plan_binds_only_an_exact_unambiguous_verifier(self):
        staged = {"parameters": {"properties": {key: {} for key in (
            "staged_content", "expected_sha256", "timeline_seconds")}}}
        defaults = {"verify": {"timeline_seconds": [0, 2]}}
        tools = {"verify": staged, "run_existing_file": {"parameters": {"properties": {"path": {}}}}}
        expected = {"name": "verify", "arguments": {"timeline_seconds": [0, 2]}}
        self.assertEqual(plan_verifier(None, tools, defaults), expected)
        self.assertEqual(plan_verifier({"name": "verify", "arguments": {"expected_sha256": "placeholder"}},
                                       tools, defaults), expected)
        self.assertIsNone(plan_verifier({"name": "verify", "arguments": {"typo": True}}, tools, defaults))
        self.assertIsNone(plan_verifier({"name": "unavailable"}, tools, defaults))
        self.assertIsNone(plan_verifier(None, {**tools, "other": staged}, defaults))

    def test_hybrid_plan_and_slots_inside_comments_are_rejected_before_implementation(self):
        slots = ("[[PART_1]]", "[[PART_2]]")
        hybrid = {"template": "<script>/* [[PART_1]] */ /* [[PART_2]] */</script>"}
        self.assertFalse(valid_pilot_layout(hybrid, slots))
        self.assertFalse(valid_pilot_layout(dict(hybrid, mode="solver-verifier"), slots))
        commented = "<script>\n/*\n[[PART_1]]\n*/\n[[PART_2]]\n</script>"
        self.assertFalse(valid_pilot_layout({"mode": "parallel", "template": commented}, slots))
        self.assertTrue(valid_pilot_layout({"mode": "solver-verifier", "writer": 0}, slots))
        executable = "<script>\n[[PART_1]]\n[[PART_2]]\n</script>"
        self.assertTrue(valid_pilot_layout({"mode": "parallel", "template": executable}, slots))

    def test_missing_or_foreign_receipt_does_not_prove_a_free_path(self):
        self.assertEqual(observed_digest({"status": "ok", "path": "final.txt", "sha256": None},
                                        "final.txt"), (True, None))
        for receipt in (None, {"status": "ok", "path": "other.txt", "sha256": None},
                        {"status": "ok", "path": "final.txt"}, {"status": "error", "path": "final.txt"}):
            self.assertEqual(observed_digest(receipt, "final.txt"), (False, None))
