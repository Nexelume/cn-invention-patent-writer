"""Hermetic regressions for version discovery. Never write real manuscripts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from patent_baseline import check_baseline


class BaselineTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.current = self.write("manuscript.md", "working")

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(text, encoding="utf-8")
        return p

    def package(self, version, text):
        return self.write(f"装置_申请材料_{version}/02_修订源稿/manuscript.md", text)

    def scan(self, **kwargs):
        def snapshot():
            return {str(p): (p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.rglob("*")
                    if p.is_file() and not p.is_symlink()}
        before = snapshot()
        result = check_baseline(self.root, **kwargs)
        self.assertEqual(before, snapshot())
        return result

    def test_numeric_order_ignores_backups_and_drafts(self):
        newest = self.package("V3.10", "current revision")
        self.package("V3.9", "old copy with newer timestamp")
        for v in ["V4.0_草稿", "V5.0_归档", "V6.0-draft", "V7.0_备份", "V8.0_原始记录"]:
            self.package(v, "do not use")
        r = self.scan()
        self.assertEqual([i["version"] for i in r["candidates"]], ["V3.10", "V3.9"])
        self.assertEqual(r["source"], str(newest))
        self.assertEqual(r["basis"], "discovered")
        self.assertFalse(r["same_content"])
        self.assertEqual(r["status"], "review")
        self.assertEqual(len(r["ignored"]), 5)

    def test_explicit_old_version_wins_for_one_call(self):
        old = self.package("V2.0", "old")
        self.package("V2.1", "working")
        r = self.scan(registered="V2.1", requested="2.0")
        self.assertEqual((r["source"], r["basis"], r["latest"]), (str(old), "requested", "V2.1"))
        self.assertTrue(r["warnings"])
        self.assertEqual(self.scan(registered="V2.1")["status"], "ok")

    def test_registered_is_not_superseded_by_newer_candidate(self):
        old = self.package("V1.1", "working")
        self.package("V1.2", "different")
        r = self.scan(registered="V1.1")
        self.assertEqual((r["source"], r["status"], r["same_content"]), (str(old), "review", True))

    def test_no_fallback_when_requested_or_registered_missing(self):
        self.package("V3.0", "working")
        for kw in [dict(registered="V1.1"), dict(requested="V3.1", registered="V3.0")]:
            r = self.scan(**kw)
            self.assertEqual(r["status"], "unresolved")
            self.assertIsNone(r["source"])

    def test_missing_source_word_only_remains_visible(self):
        self.package("V1.0", "old")
        doc = self.write("V1.1/发明专利申请稿_V1.1.docx", "placeholder")
        part = self.write("V1.1/01_Word申请分件/01_权利要求书.docx", "placeholder")
        self.write("V1.1/技术交底书_V1.1.docx", "other")
        self.write("V1.1/02_修订源稿/申请稿_V1.0.md", "wrong version")
        r = self.scan()
        self.assertEqual(r["status"], "unresolved")
        self.assertEqual(r["candidates"][0]["applications"], [str(doc)])
        self.assertEqual(r["candidates"][0]["parts"], [str(part)])
        self.assertIsNone(r["source"])

    def test_conflicting_copies_and_identical_duplicates(self):
        self.package("V3.7", "one")
        self.write("V3.7/source/manuscript.md", "two")
        self.assertIsNone(self.scan(registered="V3.7")["source"])
        self.write("V3.7/source/manuscript.md", "one")
        self.assertIsNotNone(self.scan(registered="V3.7")["source"])
        self.write("V3.7/申请稿.docx", "a")
        self.write("V3.7/申请合稿.docx", "b")
        self.assertEqual(self.scan()["status"], "unresolved")

    def test_current_only_and_direct_versioned_source(self):
        self.assertEqual(self.scan()["source"], str(self.current))
        v = self.write("manuscript_V4.1.3.md", "working")
        self.assertEqual(self.scan(registered="v4.1.3")["source"], str(v))
        self.assertIsNone(self.scan(current="nonexistent.md")["same_content"])

    def test_invalid_scope_and_empty_manuscript(self):
        with self.assertRaises(ValueError):
            self.scan(current="../other.md")
        with self.assertRaises(ValueError):
            self.scan(registered="V1.2 or V3.0")
        self.package("V5.0", "")
        self.assertEqual(self.scan()["status"], "unresolved")

    def test_reader_does_not_follow_directory_links(self):
        self.write("other/manuscript.md", "do not read")
        try:
            (self.root / "V9.0").symlink_to(self.root / "other", target_is_directory=True)
        except OSError:
            # Windows without symlink privileges. Model a junction's lstat bit
            # so the read barrier is still tested on unprivileged hosts.
            self.write("V9.0/manuscript.md", "do not read")
            lstat = Path.lstat
            def simulated(p):
                s = lstat(p)
                return (SimpleNamespace(st_mode=s.st_mode, st_file_attributes=0x400)
                        if p.name == "V9.0" else s)
            with patch.object(Path, "lstat", simulated):
                self.assertEqual(self.scan()["basis"], "current")
            return
        self.assertEqual(self.scan()["basis"], "current")

    def test_cli_reports_unknown_version_with_exit_code(self):
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPTS / "patent_baseline.py"),
               "--project", str(self.root), "--requested", "V8.5"]
        p = subprocess.run(cmd, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertEqual(json.loads(p.stdout)["status"], "unresolved")


if __name__ == "__main__":
    unittest.main()
