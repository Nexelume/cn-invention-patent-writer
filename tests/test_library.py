"""Offline regression checks. Run python -I -B -X utf8 test_library.py."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import patent_library as lib


def patent(kind="A", **kwargs):
    code = "CN123456789" + kind
    return dict(dict(category="CN_PATENT", title="滑轮结构", family="共同申请",
                     url=f"https://patents.google.com/patent/{code}/zh",
                     summary="调节轮轴位置", read="LEAD"), **kwargs)


def run(*sources, query="滑轮", status="OK", limits=""):
    return dict(database="公开资料", date="2026-01-02", query=query, status=status,
                limits=limits, sources=list(sources))


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="patent library ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "测试 资料库"
        self.d = lib.folder(self.root, "a-1")
        self.doc = self.root.parent / "原稿.txt"
        self.doc.write_text("挡板朝向入料口。", encoding="utf-8")
        lib.save(self.d, [], "独立方向甲")

    def cli(self, *args, data=None, reject=False):
        ret = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                              str(SCRIPTS / "patent_library.py"), "--root", str(self.root), *args],
                             input=json.dumps(data, ensure_ascii=False), capture_output=True,
                             encoding="utf-8", timeout=25)
        if reject:
            self.assertNotEqual(ret.returncode, 0, ret.stdout)
            return ret.stderr
        self.assertEqual(ret.returncode, 0, ret.stderr)
        return json.loads(ret.stdout)

    def snapshot(self):
        return {p.relative_to(self.root): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
                for p in self.root.rglob("*") if p.is_file()}

    def test_cli_repeat_read_only_and_isolation(self):
        self.cli("init", "b-1", "独立方向乙")
        batch = run(patent(file=str(self.doc)))
        self.assertEqual(self.cli("save", "a-1", "-", data=batch)["added_runs"], 1)
        self.assertEqual(self.cli("save", "a-1", data=batch)["added_runs"], 0)
        self.cli("init", "a-1", "错误方向", reject=True)
        before = self.snapshot()
        self.assertEqual(len(self.cli("list")["directions"]), 2)
        answer = self.cli("find", "a-1", "入料口")
        self.assertEqual(answer["next"], "READ_LOCAL")
        self.assertIn("入料口", answer["sources"][0]["text_hint"])
        self.assertEqual(lib.find(self.d, "summary")["matches"], 0)
        self.assertEqual(self.cli("find", "b-1", "滑轮")["next"], "GAP")
        self.assertEqual(self.cli("find", "a-1", "滑轮", "--current")["next"], "RECHECK_ONLINE")
        self.cli("find", "not-yet", "滑轮", reject=True)
        self.assertEqual(self.cli("check", "a-1")["files"], 1)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.root / "not-yet").exists())

    def test_publication_kind_aliases_and_evidence_history(self):
        lib.save(self.d, run(patent(), patent("B")))
        exact = "CN123456789A"
        v2 = patent(url=patent()["url"] + "?utm_source=test#claims",
                    read="FULL", locator="权利要求 3", summary="螺纹轴")
        lib.save(self.d, run(v2, query="权项定位"))
        lib.save(self.d, run(patent(read="HISTORICAL"), query="旧稿"))
        report = lib.find(self.d, exact.lower(), history=True)["sources"][0]
        self.assertEqual((report["publication_id"], report["read"], report["locator"]),
                         (exact, "FULL", "权利要求 3"))
        self.assertEqual(len(report["history"]), 3)
        self.assertEqual(lib.audit(self.d)["sources"], 2)
        with self.assertRaises(ValueError):
            lib.save(self.d, run(patent(aliases=[patent("B")["url"]])))
        versions = [patent(version=v) for v in ("中文译本", "原始文本")]
        lib.save(self.d, run(*versions))
        self.assertEqual(lib.audit(self.d)["sources"], 4)

    def test_failed_import_rolls_back_attachments(self):
        valid = patent(file=str(self.doc))
        missing = patent("B", file=str(self.root / "不存在.txt"))
        with self.assertRaises(ValueError):
            lib.save(self.d, run(valid, missing))
        self.assertFalse(list((self.d / "原文").glob("*")))
        self.assertEqual(lib.audit(self.d)["files"], 0)

    def test_verified_url_overrides_historical_note(self):
        lib.save(self.d, run(patent(read="HISTORICAL")))
        batch = run(patent(read="PARTIAL", locator="权 1", summary="测量轮轴间距"))
        lib.save(self.d, dict(batch, database="URL"))
        source = lib.find(self.d, "CN123456789A")["sources"][0]
        self.assertEqual(source["read"], "PARTIAL")
        self.assertIn("测量轮轴间距", (self.d / lib.INDEX).read_text("utf8"))

    def test_web_auto_capture(self):
        data = {"query":"机械", "headers":["滑轮结构 (" + patent()["url"] + ")", "unparsed",
                                          "Private (https://example.org/?token=secret)"]}
        r = self.cli("web", "a-1", data=data)
        self.assertEqual((r["captured"],r["skipped"]), (1,[2,3]))
        self.assertEqual(self.cli("web", "a-1", data=data)["added_runs"],0)
        f = lib.find(self.d, "机械")
        self.assertEqual(f["sources"][0]["read"],"LEAD")
        self.assertEqual(f["sources"][0]["category"],"CN_PATENT")

    def test_no_hits_failed_search_and_bad_metadata(self):
        lib.save(self.d, [run(query="缺词", status="NO_HITS", limits="仅标题"),
                          run(query="查库失败", status="ERROR", limits="超时")])
        for query, status in [("缺词", "NO_HITS"), ("查库失败", "ERROR")]:
            result = lib.find(self.d, query)
            self.assertEqual(result["next"], "GAP")
            self.assertEqual(result["query_history"][0]["status"], status)
        invalid = [run(), run(status="UNKNOWN"), run(patent(), status="NO_HITS", limits="题名"),
                   run(patent(read="PARTIAL")), run(patent(read="FULL")),
                   run(patent(category="INVALID")), run(patent(read="AUTO")),
                   run(patent(file=str(self.doc), sha256="f" * 64)),
                   dict(run(patent()), date="2026-02-29")]
        for item in invalid:
            with self.subTest(item=item), self.assertRaises(ValueError):
                lib.save(self.d, item)
        self.assertEqual(lib.audit(self.d)["runs"], 2)

    def test_path_credentials_and_untrusted_html(self):
        for name in ("../x", "a/b", "C:/x", "..", "nul", "lpt1"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                lib.folder(self.root, name)
        for url in ("file:///tmp/x", "javascript:alert(1)", "https://u:p@example.org/",
                    "https://example.org/?access_token=abc", "https://example.org/?%74oken=abc",
                    "https://example.org/#password=secret", "https://example.org/#api_key=secret",
                    "https://example.org/?authorization=secret"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                lib.save(self.d, run(patent(aliases=[url])))
        lib.save(self.d, run(patent(title="<img src=x onerror=attack()>", summary="</script><script>attack()")))
        html = (self.d / lib.INDEX).read_text("utf-8")
        self.assertNotIn("<script>attack()", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;img", html)

    def test_fetch_cache_refresh_and_failure(self):
        url = patent()["url"]
        with patch("library_download.download", return_value=self.doc) as download:
            first = lib.fetch(self.d, url, "公开稿", "CN_PATENT")
            self.assertFalse(first["local"])
            self.assertTrue(lib.fetch(self.d, url + "?utm_source=x#claims")["local"])
            download.assert_called_once()
            self.doc.write_text("修订版加入弹簧。", encoding="utf-8")
            second = lib.fetch(self.d, url, refresh=True)
            self.assertNotEqual(first["file"], second["file"])
            self.assertEqual(lib.fetch(self.d, url)["file"], second["file"])
            download.side_effect = ValueError("HTTP 503")
            with self.assertRaises(ValueError):
                lib.fetch(self.d, url, refresh=True)
            self.assertEqual(lib.fetch(self.d, url)["file"], second["file"])
            self.assertEqual(download.call_count, 3)
        self.assertEqual(lib.audit(self.d)["files"], 2)
        self.assertIn("入料口", Path(first["file"]).read_text("utf-8"))
        source = lib.find(self.d, url, history=True)["sources"][0]
        self.assertEqual(source["history"][-1]["read"], "UNAVAILABLE")
        self.assertIn("HTTP 503", source["history"][-1]["summary"])
        self.assertNotEqual(source["read"], "UNAVAILABLE")

    def test_unavailable_only_is_a_gap(self):
        url = "https://example.org/unavailable"
        with patch("library_download.download", side_effect=ValueError("HTTP 503")):
            with self.assertRaises(ValueError):
                lib.fetch(self.d, url, "未能下载", "PAPER")
        result = lib.find(self.d, "未能下载")
        self.assertEqual(result["next"], "GAP")
        self.assertEqual(result["sources"][0]["read"], "UNAVAILABLE")

    def test_damaged_and_missing_attachments(self):
        lib.save(self.d, run(patent(file=str(self.doc))))
        copy = Path(lib.find(self.d, "入料口")["sources"][0]["files"][0])
        for damage in ("changed", "deleted"):
            if damage == "changed":
                copy.write_bytes(b"changed")
            else:
                copy.unlink()
            with self.assertRaises(ValueError):
                lib.audit(self.d)
            result = lib.find(self.d, "滑轮")
            self.assertEqual(result["next"], "GAP")
            source = result["sources"][0]
            self.assertNotIn("file", source)
            self.assertEqual(source["files"], [])
            self.assertTrue(source["missing_or_changed"])
            self.assertNotIn("text_hint", source)

    def test_assessment_routes_do_not_mix_or_import_attachments(self):
        ref = patent(id="D1", publication_id="CN123456789A", read="FULL", file=str(self.doc))
        cov = {"CN_PATENT": dict(database="专利库", status="REVIEWED",
                                queries=["检索甲", "检索乙"], date="2026-01-02"),
               "PAPER": dict(status="NOT_RUN", queries=["不应记录"])}
        ev = dict(kind="ASSESS", route_id="r1", evidence=dict(references=[ref], coverage=cov,
                  matrix={"D1": {"F1": {"locator": "权项 7", "evidence": "轴线偏转"}}}))
        doc = {"events": [ev, dict(ev, route_id="r2")]}
        self.cli("assessment", "a-1", "-", data=doc, reject=True)
        result = self.cli("assessment", "a-1", "-", "--route", "r1", data=doc)
        self.assertEqual((result["sources"], result["queries"], result["files"]), (1, 2, 0))
        entry = lib.find(self.d, "轴线偏转")["sources"][0]
        self.assertEqual(entry["read"], "HISTORICAL")
        self.assertIn("权项 7", entry["locator"])
        self.assertNotIn("r2", entry["origin"])
        self.assertEqual(lib.find(self.d, "检索甲")["matches"], 0)
        self.assertEqual(lib.find(self.d, "不应记录")["query_history"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
