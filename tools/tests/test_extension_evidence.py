"""Small negative controls for the local extension inventory and archived evidence."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.audit_extension_reports import check_report, digest
from tools.reconcile_extension_inventory import checked_profiles, emit


class ExtensionEvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.report = self.root / "fixture.json"
        self.report.write_text('{"passed": 1}')
        profile = dict(id="mock", source="fixture", source_commit="1" * 40, quality="exact",
                       runtime="native", device="cpu", license="MIT")
        self.key = ("example", "mock")
        self.entry = dict(profile, validated=True, extension_csv_ids=[1],
                          validation_reports=[self.report.name])
        self.registry = dict(problem_count=1, validated_backend_count=1,
                             problems=[dict(id="example", backends=[self.entry])])
        self.unified = dict(problems=[dict(id="example", backends=[profile])])

    def validate(self):
        return checked_profiles(self.registry, self.unified, [(1, self.key)], {1}, self.root)

    def test_missing_or_empty_evidence_is_rejected(self):
        self.assertEqual(self.validate()["report_files"], 1)
        for value in ([], ["missing.json"]):
            self.entry["validation_reports"] = value
            with self.assertRaisesRegex(ValueError, "Missing validation"):
                self.validate()

    def test_wrong_pin_and_wrong_row_are_rejected(self):
        self.entry["source_commit"] = "2" * 40
        with self.assertRaisesRegex(ValueError, "Inconsistent source_commit"):
            self.validate()
        self.entry["extension_csv_ids"] = [2]
        with self.assertRaisesRegex(ValueError, "uncovered row"):
            self.validate()

    def test_supplementary_profiles_must_have_evidence(self):
        second = dict(self.entry, id="second", validation_reports=[])
        self.registry["problems"][0]["backends"].append(second)
        self.registry["validated_backend_count"] += 1
        self.unified["problems"][0]["backends"].append(dict(second))
        with self.assertRaisesRegex(ValueError, "Missing validation reports.*second"):
            self.validate()

    def test_related_only_profiles_require_evidence_without_credit(self):
        other = dict(self.entry, id="related", extension_csv_ids=[], related_csv_ids=[2])
        self.registry["problems"][0]["backends"].append(other)
        self.registry["validated_backend_count"] += 1
        self.unified["problems"][0]["backends"].append(dict(other))
        counts = self.validate()
        self.assertEqual(counts["validated_profiles"], 1)
        self.assertEqual(counts["validated_related_profiles_without_row_credit"], 1)
        other["validation_reports"] = []
        with self.assertRaisesRegex(ValueError, "Missing validation reports.*related"):
            self.validate()
        other["extension_csv_ids"] = [1]
        with self.assertRaisesRegex(ValueError, "cannot credit"):
            self.validate()

    def test_inventory_check_is_read_only(self):
        ledger = self.root / "ledger.csv"
        ledger.write_text("original")
        with self.assertRaisesRegex(SystemExit, "Stale"):
            emit(ledger, "different", check=True)
        self.assertEqual(ledger.read_text(), "original")

    def test_rejects_changed_or_failed_archive(self):
        metadata = self.root / "metadata.json"
        metadata.write_text(json.dumps(dict(
            sources_unchanged_during_run=True, build_unchanged_during_run=True,
            native_library_sha256="lib", implementation_sha256="impl",
            device="cpu", cuda_visible_devices="")))
        build = dict(implementation_sha256="impl", binary_sha256="lib")
        suite = dict(implementation_sha256="impl", failed=0, passed_requests=1)
        self.report.write_text(json.dumps([suite]))
        report = dict(report=self.report.name, metadata=metadata.name, device="cpu",
                      format="native_suites", passed=1,
                      artifacts={f.name: digest(f) for f in (self.report, metadata)})
        check_report(self.root, report, build)
        suite["failed"] = 1
        self.report.write_text(json.dumps([suite]))
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            check_report(self.root, report, build)
        report["artifacts"][self.report.name] = digest(self.report)
        with self.assertRaisesRegex(ValueError, "unsuccessful suite"):
            check_report(self.root, report, build)


if __name__ == "__main__":
    unittest.main()
