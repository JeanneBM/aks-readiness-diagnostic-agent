"""Provider accounting tests; these mock summaries are NOT study cases or results."""
import copy
import unittest
from unittest.mock import patch

from experiments.phase4_irreplaceability import audit


def report(errors, verdict="PRACTICALLY_IRREPLACEABLE"):
    return {
        "verdict": verdict,
        "policy": {"max_provider_errors": 6},
        "totals": {"C1": {"cases": 60, "provider_errors": errors}, "H": {"provider_errors": 0}},
        "checks": {"provider_available": True, "unchanged_other_check": False},
    }


class ProviderAuditTests(unittest.TestCase):
    def test_errors_on_script_handled_cases_still_invalidate_the_run(self):
        original = report(7)
        before = copy.deepcopy(original)
        checked = audit.audit_report(original)
        self.assertEqual(checked["verdict"], "INCONCLUSIVE")
        self.assertFalse(checked["checks"]["provider_available"])
        self.assertEqual(checked["provider_audit"]["all_request_provider_errors"], 7)
        self.assertEqual(original, before)
        self.assertFalse(checked["checks"]["unchanged_other_check"])

    def test_six_errors_are_allowed_without_changing_other_verdicts(self):
        for verdict in ("PRACTICALLY_IRREPLACEABLE", "REPLACEABLE_WITH_MAINTENANCE",
                        "NO_PRACTICAL_ADVANTAGE", "INCONCLUSIVE"):
            with self.subTest(verdict=verdict):
                checked = audit.audit_report(report(6, verdict))
                self.assertEqual(checked["verdict"], verdict)
                self.assertTrue(checked["checks"]["provider_available"])

    def test_development_stays_development_even_if_provider_limit_fails(self):
        checked = audit.audit_report(report(7, "DEVELOPMENT_ONLY"))
        self.assertEqual(checked["verdict"], "DEVELOPMENT_ONLY")
        self.assertFalse(checked["checks"]["provider_available"])

    def test_missing_audit_freeze_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing frozen"):
            audit.verify_review_artifacts({"catch_up_record": {}})

    def test_changed_audit_code_is_rejected(self):
        freeze = {"catch_up_record": {"review_artifacts": {p: "old" for p in audit.AUDIT_FILES}}}
        with patch.object(audit.study, "text_hash", return_value="changed"):
            with self.assertRaisesRegex(ValueError, "changed after v2"):
                audit.verify_review_artifacts(freeze)


if __name__ == "__main__":
    unittest.main()
