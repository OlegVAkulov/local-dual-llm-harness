import unittest

from orchestrator.review_evidence import (
    brief_quality_criteria, challenge_quality_verdict, confirmed_claims, has_instrument_failure, normalize_quality_criteria,
    quality_verdict, review_claims,
)


class ReviewEvidenceTests(unittest.TestCase):
    def test_audit_reopens_only_criteria_with_a_valid_challenge(self):
        criteria = [{"requirement":"Expected output format","evidence":"point"},
                    {"requirement":"Faithful detail in every view","evidence":"series"}]
        original = quality_verdict("Q1 PASS E1: valid output\nQ2 PASS F1,F2: scene renders", criteria, 2, 1)
        audit = "Q1 FIX F9: out of range\nQ2 FIX F2: details visibly differ from the standard\nQ1 SUPPORTED"
        challenged = challenge_quality_verdict(original, audit, criteria, 2, 1)
        self.assertIs(challenged["fix"], True)
        self.assertEqual(challenged["frames"], [2])
        self.assertEqual(challenged["checks"][0], original["checks"][0])
        self.assertIs(challenge_quality_verdict(original, "SUPPORTED", criteria, 2, 1), original)

    def test_brief_criteria_keep_source_wording_and_evidence_across_domains(self):
        for quote, requirement in (
            ("Use a restrained monochrome illustration.", "The illustration uses a restrained monochrome style"),
            ("Reconcile each closing balance to the prior month.", "Each closing balance reconciles"),
        ):
            with self.subTest(quote=quote):
                row = {"quote":quote, "requirement":requirement,
                       "across_observations":False, "verification_note":"Compare the output to the cited brief."}
                self.assertEqual(brief_quality_criteria([row], quote)[0]["brief_quote"], quote)
                self.assertIsNone(brief_quality_criteria([row], "Deliver the file."))
                self.assertIsNone(brief_quality_criteria([dict(row, verification_note="")], quote))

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

    def test_numbered_ranges_and_slashes_preserve_exact_observation_coverage(self):
        criteria = [{"requirement": "Visible throughout", "evidence": "series"},
                    {"requirement": "No errors", "evidence": "point"}]
        report_line = "Q2 PASS E1/E2/E3: no errors"
        result = quality_verdict("Q1 PASS F1-F6: visible in both layouts\n" + report_line, criteria, 6, 3)
        self.assertIs(result["fix"], False)
        self.assertEqual(result["checks"][0]["observations"], [f"F{i}" for i in range(1, 7)])
        self.assertEqual(result["checks"][1]["observations"], ["E1", "E2", "E3"])
        for references in ("F1-F5", "F6-F1", "F1-F7", "F1-E3", "F1-F6,F3"):
            with self.subTest(references=references):
                self.assertFalse(quality_verdict(f"Q1 PASS {references}: visible\n" + report_line, criteria, 6, 3))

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
