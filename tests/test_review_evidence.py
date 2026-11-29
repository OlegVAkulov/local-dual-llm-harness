import unittest

from orchestrator.review_evidence import confirmed_claims, has_instrument_failure, review_claims


class ReviewEvidenceTests(unittest.TestCase):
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
