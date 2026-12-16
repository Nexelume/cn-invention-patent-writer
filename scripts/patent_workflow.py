"""专利项目的决策、版本核对、回归检查与专项审查记录。默认只读扫描。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_form
import patent_checks as checks
import patent_delta as delta
import patent_gate as gate
import patent_ledger as ledger

SCOPES = ("claims", "specification", "abstract", "all")
MODES = {"review": "现稿审查", "initial": "首次起草", "revision": "修订",
         "wording": "仅改表达", "formula": "精简公式"}
LIMIT = "仅核验输入材料、回归规则及审查记录的完整性。未验证审查意见真实性、法律结论或未提供的文件。"


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("输入 JSON 含重复字段")
    return result


def read_json(path):
    text = sys.stdin.read() if str(path) == "-" else Path(path).read_text("utf-8-sig")
    data = json.loads(text, object_pairs_hook=unique)
    if not isinstance(data, dict):
        raise ValueError("输入应为一个 JSON 对象")
    return data


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf8")).hexdigest()


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def inventory(path):
    if path.is_file():
        return {path.name: sha(path)}
    if not path.is_dir():
        raise ValueError(f"材料不存在 {path}")
    # 分件只读直属文件。拒绝将项目根目录误作分件目录。
    if (path / ".patent-review").exists():
        raise ValueError("请指定稿件文件或专用分件目录，不能用项目根目录作为分件目录")
    files = sorted(path.iterdir())
    if any(f.is_symlink() or not f.is_file() for f in files):
        raise ValueError(f"分件目录只应包含直接存放的普通文件，请核实 {path}")
    return {f.name: sha(f) for f in files}


def bindings(args):
    selected = {"draft": args.draft, "base": args.base, "terms": args.terms}
    selected.update({f"evidence_{i}": f for i, f in enumerate(args.evidence, 1)})
    return {k: inventory(p) for k, p in selected.items() if p is not None}


def program_version():
    paths = [HERE.parent/"SKILL.md", *sorted((HERE.parent/"references").glob("*.md")),
             *sorted(HERE.glob("patent_*.py")), HERE/"check_form.py"]
    return digest({p.name: sha(p) for p in paths})


def project_view(state):
    return {key: state[key] for key in ("title", "project_id", "head")} | {
        "event_count": len(state["events"]), "active": ledger.active(state)}


def form_findings(docs, terms):
    """对实际提取到的文字做基础检查。版式等检查仍单独对原件运行。"""
    findings = []
    for scope, text in docs.items():
        if not text.strip():
            continue
        report = check_form.Report()
        if scope == "all" and len(docs) == 1 and re.search(
                r"(?m)^\s*1[.、．)）]\s*一种[^\n]+其特征", text):
            check_form.check_all(text, {"kind": "text"}, terms, None, report, "claims")
        elif scope == "all":
            # all 也可能只是标题、图注或未分区文字。
            check_form.check_terms({"其他文字": text}, terms, report)
        else:
            check_form.check_all(text, {"kind": "text"}, terms, None, report, scope)
        for status, name, detail, _ in report.rows:
            if status in ("FAIL", "WARN") or (status == "SKIP" and name.startswith(("C10", "T4"))):
                findings.append({"scope": scope, "status": status, "item": name, "detail": detail})
    return findings


def clear_reversal(change):
    """仅在句子其他部分相同、限定或方向直接对换时自动阻断纯编辑。"""
    before, after = (re.sub(r"\s+", "", change[k]) for k in ("before", "after"))
    if before == after:
        return None
    # 两边的相同前后文必须匹配，包括数字与单位。其他改写仍须逐条审查。
    for label, opposites in (
        ("可选与必要条件互换", (r"还可|可选地|可以|可", r"必须|应当|须|必需")),
        ("比较方向反转", (r"高于|高|增加|增大|升高|上升|提高|提升|多于|大于|[+＋]",
                       r"低于|低|减少|减小|下降|降低|少于|小于|[-−－]")),
    ):
        for old, new in (opposites, opposites[::-1]):
            for m in re.finditer(old, before):
                if label.startswith("比较") and not re.match(
                        r"(?:了|约|为|达|至|到|于|至少|近|大约|出){0,3}\d", before[m.end():]):
                    continue
                end = m.end() + len(after) - len(before)
                if (end > m.start() and after.startswith(before[:m.start()]) and
                        after[end:] == before[m.end():] and re.fullmatch(new, after[m.start():end])):
                    return label
    return None


def added_commitment(change):
    """只在原文其余字句未动、单独插入了完整断言时判为越出润色范围。"""
    old, new = (re.sub(r"\s+", "", change[k]) for k in ("before", "after"))
    if len(new) <= len(old):
        return None
    left = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), len(old))
    right = left + len(new) - len(old)
    if old[left:] != new[right:]:
        return None
    sep = "，。；！？,;!?"
    if left and new[left-1] not in sep and new[left] not in sep:
        return None
    if right < len(new) and new[right-1] not in sep and new[right] not in sep:
        return None
    added = new[left:right]
    if re.search(r"必须|必需|强制|不得|一律|均须|只能|禁止|唯一允许", added):
        return "新增强制性限定"
    if re.search(r"证明|证实|实测|协同|归因于|(?:实验|试验|仿真|结果|数据)表明", added):
        return "新增验证或归因表述"
    return None


def scan(args):
    if args.mode in {"revision", "wording", "formula"} and not args.base:
        raise ValueError("修订必须提供 --base。没有原稿只能按 review 查现稿")
    if args.base and args.base.samefile(args.draft):
        raise ValueError("基准稿与新稿指向同一文件或目录，请使用修改前保存的版本")
    if args.mode == "initial" and args.base:
        raise ValueError("已提供基准稿，不能标为首次起草")
    blockers = []
    if not args.project.is_dir():
        raise ValueError("项目目录不存在")
    if (args.project / ".patent-review").exists():
        project = project_view(ledger.load(args.project))
    else:
        project = {"active": [], "head": None, "project_id": None}
        blockers.append("未找到本发明决策记录。可做只读检查，无法证明历史决定已经核对")
    initial = bindings(args)
    draft, warnings = checks.read_documents(args.draft)
    changes = []
    if args.base:
        before, old_warnings = checks.read_documents(args.base)
        warnings += ["基准稿：" + m for m in old_warnings]
        changes = delta.compare(before, draft)
        if args.mode in ("wording", "formula"):
            for i, change in enumerate(changes, 1):
                why = clear_reversal(change)
                if not why and args.mode == "wording":
                    why = added_commitment(change)
                if why:
                    blockers.append(f"第{i}处 {change['location']} {why}，超出纯编辑范围")
        if args.allow_section:
            locked = [s for s in SCOPES if s not in args.allow_section and
                      before.get(s, "") != draft.get(s, "")]
            if locked:
                blockers.append("授权之外的区段发生变化：" + "、".join(locked))
        if initial["base"] != initial["draft"] and not changes:
            warnings.append("原件或文件名有差异，未发现可提取文字差异。请检查图、版式与对象")
    elif args.allow_section:
        raise ValueError("--allow-section 需要基准稿")
    rules = checks.regress(draft, project["active"])
    for r in rules:
        if r["status"] == "fail":
            blockers.append(f"{r['decision_id']} {r['detail']}")
        elif r["status"] == "manual" and r["kind"] != "manual":
            warnings.append(f"{r['decision_id']} {r['detail']}")
    form = form_findings(draft, args.terms)
    for f in form:
        if f["status"] == "FAIL":
            blockers.append(f"{f['scope']} {f['item']} {f['detail']}")
    if initial != bindings(args) or (project["head"] is not None and
                                     ledger.load(args.project)["head"] != project["head"]):
        raise ValueError("扫描期间输入或项目决定发生变化，请重新运行")
    items = gate.checklist(draft, project["active"], changes)
    blockers.extend(x["blocker"] for x in items if x.get("blocker"))
    mandate = {"mode": args.mode, "instruction": args.mandate,
               "allow_section": sorted(set(args.allow_section))}
    items.append({"id": "scope-check", "allow_na": False, "prompt":
                  f"核对本次{MODES[args.mode]}的授权与实际覆盖范围。注明基准、有效来源和未核内容，"
                  "逐项排查未经允许的实质改动。指示：" + (args.mandate or "见本轮委托")})
    if not project["active"]:
        items.append({"id": "history-check", "allow_na": False,
                      "prompt": "未记录有效决定。说明查过的发明人指示和项目记录，若已有决定应先补录再验收。"})
    for n, warning in enumerate(warnings, 1):
        items.append({"id": f"input-check-{n}", "allow_na": False,
                      "prompt": "请核对原件并给出定位，未能核实时保留未决状态。" + warning})
    if any(f["status"] != "FAIL" for f in form):
        items.append({"id": "form-check", "allow_na": False, "prompt":
                      "核对 form 中各警告和未查项，交代实际检查范围、处理依据及限制。"})
    for n, file in enumerate(args.evidence, 1):
        items.append({"id": f"evidence-file.{n}", "allow_na": False, "prompt":
                      f"证据 {n}「{file.name}」支持或限制哪些具体表述？对照来源位置、方案版本、数值及方向。"})
    ids = [x["id"] for x in items]
    if len(ids) != len(set(ids)):
        raise ValueError("专项审查编号冲突，不能验收")
    payload = dict(project=project, mandate=mandate, materials=initial,
                   version=program_version(), changes=changes, regressions=rules,
                   warnings=warnings, form=form, items=items, blockers=blockers)
    return {**payload, "fingerprint": digest(payload), "status": "blocked" if blockers else "pending",
            "limits": LIMIT}


def verify(report, submitted):
    errors = list(report["blockers"])
    if submitted.get("fingerprint") != report["fingerprint"]:
        errors.append("旧答卷失效。项目、决定、稿件、证据、规则或授权与本轮不一致")
    else:
        answers = submitted.get("answers")
        if not isinstance(answers, list) or not all(isinstance(a, dict) for a in answers):
            errors.append("缺少逐项 answers 数组或格式不符")
        else:
            errors.extend(gate.validate(report["items"], answers))
    return {"status": "blocked" if errors else "reviewed", "fingerprint": report["fingerprint"],
            "item_count": len(report["items"]), "blockers": list(dict.fromkeys(errors)), "limits": LIMIT}


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    cmds = p.add_subparsers(dest="action", required=True)
    for name, label in (("init","创建新发明的记录"), ("status","核对既有决定"),
                        ("record","追加明确决定及回归规则"), ("scan","只读扫描，生成待审问题"),
                        ("verify","重新读取材料并核对专项答卷")):
        sub = cmds.add_parser(name, help=label)
        sub.add_argument("--project", type=Path, required=True, help="单件发明的项目目录")
        if name == "init":
            sub.add_argument("--title", required=True)
        if name == "record":
            sub.add_argument("--event", required=True, help="UTF-8 JSON 文件，- 表示标准输入")
        if name == "status":
            sub.add_argument("--history", action="store_true")
        if name in ("scan","verify"):
            sub.add_argument("--mode", required=True, choices=tuple(MODES))
            sub.add_argument("--draft", type=Path, required=True)
            sub.add_argument("--base", type=Path)
            sub.add_argument("--terms", type=Path, help="术语表 TSV 或 CSV")
            sub.add_argument("--evidence", type=Path, action="append", default=[], help="绑定证据文件，可重复")
            sub.add_argument("--allow-section", choices=SCOPES, action="append", default=[])
            sub.add_argument("--mandate", default="", help="本轮范围、需保留内容及依据")
            sub.add_argument("--out", type=Path, help="新建 JSON 文件，不覆盖已有文件")
            if name == "verify":
                sub.add_argument("--answers", required=True, help="审查答卷文件或 -")
    return p


def self_test():
    """Exercise the actual intake, compare, history and answer checks on disposable text."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        old, new, proof = (root / n for n in ("v1.md", "v2.md", "证据.txt"))
        proof.write_text("样件甲与乙，比较条件相同。", "utf8")
        original = "导轨支承滑块。\n还可采用防尘罩。\n平均温度低3℃。"
        old.write_text(original, "utf8")
        new.write_text(original.replace("支承", "支撑"), "utf8")
        args = parser().parse_args(["scan", "--project", tmp, "--mode", "wording",
                                    "--base", str(old), "--draft", str(new), "--evidence", str(proof)])
        assert scan(args)["status"] == "blocked" and not (root / ".patent-review").exists()
        ledger.create(root, "滑台")
        ledger.append(root, dict(id="D1", decision="不用油槽", source="第2条批注",
                                 rules=[dict(kind="forbid", terms=["油槽"])]))
        ready = scan(args)
        assert ready["status"] == "pending" and len(ready["changes"]) == 1
        assert ready["regressions"][0]["status"] == "pass"
        assert {i["id"] for i in ready["items"]} >= {
            "decision.D1", "change.1", "mechanism", "coverage", "evidence", "prose", "evidence-file.1"}
        empty = {"fingerprint": ready["fingerprint"], "answers": []}
        assert verify(ready, empty)["status"] == "blocked"
        proof.write_text("另批样件，负载改变。", "utf8")
        assert "失效" in verify(scan(args), empty)["blockers"][0]
        for changed, reason in [("必须采用防尘罩。", "可选与必要"), ("平均温度高3℃。", "方向反转"),
                                ("设有油槽。", "D1")]:
            lines = original.splitlines()
            lines[2 if "温度" in changed else 1] = changed
            new.write_text("\n".join(lines), "utf8")
            failed = scan(args)
            assert any(reason in msg for msg in failed["blockers"]), failed
        args.allow_section = ["claims"]
        assert any("授权之外" in msg for msg in scan(args)["blockers"])
        assert old.read_text("utf8") == original
        for added, cause in [("所有装置必须使用双导轨。", "强制性"),
                             ("试验表明该材料更加耐磨。", "验证或归因")]:
            new.write_text(original + added, "utf8")
            args.allow_section = []
            assert any(cause in msg for msg in scan(args)["blockers"])
            args.mode = "revision"
            assert not scan(args)["blockers"]
            args.mode = "wording"
        assert not added_commitment({"before": "须检测。", "after": "必须检测。"})
        assert not added_commitment({"before": "必须测量。", "after": "必须测量温度。"})
    print("patent_workflow self-test OK")


def main(argv=None):
    if (sys.argv[1:] if argv is None else argv) == ["--self-test"]:
        self_test()
        return 0
    args = parser().parse_args(argv)
    if args.action == "init":
        result = project_view(ledger.create(args.project, args.title))
    elif args.action == "record":
        result = project_view(ledger.append(args.project, read_json(args.event)))
    elif args.action == "status":
        state = ledger.load(args.project)
        result = project_view(state)
        if args.history:
            result["events"] = state["events"]
    else:
        out = args.out
        if out:
            for folder in [args.project / ".patent-review", args.base, args.draft, *args.evidence]:
                if folder and (folder.is_dir() or folder.name == ".patent-review") and (
                        out.resolve().is_relative_to(folder.resolve())):
                    raise ValueError("审查输出应放在账本及输入分件目录之外")
        result = scan(args)
        if args.action == "verify":
            result = verify(result, read_json(args.answers))
        else:
            result["answers"] = [dict(id=x["id"], verdict="", evidence="", finding="") for x in result["items"]]
        if out:
            with out.open("x", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            print(json.dumps({"file": str(out), "status": result["status"],
                              "blocked_count": len(result["blockers"])}, ensure_ascii=False))
            return int(bool(result["blockers"]))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result.get("blockers")))


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (ValueError, TypeError, OSError, zipfile.BadZipFile) as exc:
        print(f"未完成检查：{exc}", file=sys.stderr)
        sys.exit(2)
