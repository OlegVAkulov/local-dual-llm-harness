import unittest

from orchestrator.review_evidence import (
    confirmed_claims, has_instrument_failure, normalize_quality_criteria, quality_verdict, review_claims,
)


class ReviewEvidenceTests(unittest.TestCase):
    def test_quality_requires_coverage_of_each_approved_item_and_late_frames(self):
        criteria = [{"requirement":"The main object fits", "evidence":"point"},
                    {"requirement":"Small foreground details persist", "evidence":"series"}]
        self.assertEqual(normalize_quality_criteria(criteria), criteria)
        self.assertIsNone(normalize_quality_criteria(criteria + [criteria[0]]))
        self.assertFalse(quality_verdict("PASS", criteria, 2, 1))
        self.assertFalse(quality_verdict("Q1 PASS F1: inside frame", criteria, 2, 1))
        self.assertFalse(quality_verdict("Q1 PASS F1: inside frame\nQ2 PASS F1: detail visible", criteria, 2, 1))
        self.assertFalse(quality_verdict("Q1 PASS F1: inside frame\nQ2 PASS F1,F2,F3: visible", criteria, 2, 1))
        result = quality_verdict("Q1 PASS F1: inside frame\nQ2 FIX F2: late detail disappears", criteria, 2, 1)
        self.assertTrue(result["fix"])
        self.assertEqual(result["frames"], [2])
        self.assertIn("Small foreground details persist", result["evidence"])

    def test_report_evidence_and_explicit_unproven_outcome(self):
        criteria = [{"requirement":"Group values sum to the total", "evidence":"point"}]
        result = quality_verdict("Q1 PASS E1: 7 plus 5 equals 12", criteria, 0, 1)
        self.assertIs(result["fix"], False)
        result = quality_verdict("Q1 UNPROVEN: need a matching input record", criteria, 0, 1)
        self.assertIsNone(result["fix"])
        self.assertEqual(result["checks"][0]["outcome"], "UNPROVEN")

    def test_boolean_observation_scope_is_separate_from_descriptive_evidence(self):
        row = {"requirement":"Movement stays smooth", "across_observations":True,
               "verification_note":"Compare early and late frames"}
        self.assertEqual(normalize_quality_criteria([row]), [{"requirement":"Movement stays smooth",
                         "evidence":"series", "verification_note":"Compare early and late frames"}])
        self.assertIsNone(normalize_quality_criteria([{"requirement":"Movement stays smooth",
                           "evidence":"frames at 0/4/10s show changing motion"}]))

    def test_conflicting_unproven_reviews_do_not_authorize_a_repair(self):
        models = ("first", "second")
        claims = review_claims({
            "first": {"fix": True, "evidence": "Frame 6: the subject is too large", "observation": 6},
            "second": {"fix": True, "evidence": "Frame 6: the subject is too small", "observation": 6},
        })
        self.assertEqual(confirmed_claims(claims, {
            model: {"finish": "stop", "text": "UNPROVEN"} for model in models
        }, models), [])
        self.assertEqual(claims["first"]["observation"], 6)

    def test_only_a_complete_peer_confirmation_authorizes_the_matching_claim(self):
        models = ("implementer", "reviewer")
        claims = review_claims({"reviewer": {"fix": True, "evidence": "A group total omits row 7"}})
        self.assertEqual(confirmed_claims(claims, {
            "reviewer": {"finish": "stop", "text": "CONFIRMED"},
            "implementer": {"finish": "length", "text": "CONFIRMED"},
        }, models), [])
        self.assertEqual(confirmed_claims(claims, {
            "implementer": {"finish": "stop", "text": "CONFIRMED"},
        }, models), ["A group total omits row 7"])

    def test_instrument_failure_requires_diagnostic_and_current_version(self):
        report = {"status": "fail", "sha256": "current", "checks": [
            {"stage": "totals", "failures": ["Expected 12, observed 10"]},
        ]}
        self.assertTrue(has_instrument_failure(report, "current"))
        self.assertFalse(has_instrument_failure(report, "old"))
        self.assertFalse(has_instrument_failure(dict(report, status="check_error"), "current"))
        self.assertFalse(has_instrument_failure(dict(report, checks=[]), "current"))
