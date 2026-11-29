import hashlib
import json
import pathlib
import unittest


EXPERIMENT = pathlib.Path(__file__).resolve().parents[1] / "experiments" / "01-canvas-car"


class ArchivedEvidenceTests(unittest.TestCase):
    def test_objective_replay_distinguishes_winner_and_regression(self):
        for report_name, source, expected in (
            ("foreground-winner", "car.html", True),
            ("foreground-regression", "variants/peer-review-roadside-regression.html", False),
        ):
            with self.subTest(report=report_name):
                report = json.loads((EXPERIMENT / "evidence" / f"{report_name}.json").read_bytes())
                self.assertEqual(report["sha256"], hashlib.sha256((EXPERIMENT / source).read_bytes()).hexdigest())
                self.assertEqual(report["status"], "pass" if expected else "fail")
                views = {check["stage"]:check for check in report["checks"]}
                for view in ("desktop", "mobile"):
                    measurements = views[view]["measurements"]
                    self.assertTrue(all(probe["pass"] for probe in measurements["0"]))
                    for seconds in ("4", "10"):
                        self.assertEqual([probe["pass"] for probe in measurements[seconds]], [expected])

    def test_visual_replay_records_the_false_approval(self):
        report = json.loads((EXPERIMENT / "evidence" / "visual-gate-replay.json").read_bytes())
        self.assertEqual(report["edge"], "pass")
        self.assertTrue(report["final_write_offered"])
        self.assertEqual(len(report["reviews"]), 2)
        self.assertTrue(all(decision["fix"] is False for decision in report["reviews"].values()))
