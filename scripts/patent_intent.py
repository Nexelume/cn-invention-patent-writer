"""仅识别本轮中文专利指示。无 I/O。跨轮冲突需调用方结合既有账本复核。"""
import argparse
import re
import unicodedata

_PATENT = re.compile(r"专利|技术交底|交底书|申请稿|权利要求|独立权项|从属权项|独权|从权|发明交底")
_EDIT = re.compile(
    r"起草|撰写|写一|编写|改写|重写|写专利|写交底|写权利|优化|润色|修改|完善|修订|更新|补充|"
    r"调整|整理|合稿|改稿|改一|继续改|出稿|生成|输出|给我|导出|交付|定稿|终稿|最终版|提交版"
)
_REVIEW = re.compile(r"审查|审阅|检查|核对|复核|评审|审校|审稿|校对|只读|只查|只看")
_FOLLOW = re.compile(
    r"^(?:好[的，, ]*)?(?:请|帮我|麻烦你)?(?:继续|直接|接着|再)?"
    r"(?:改稿|修改|优化|润色|修订|定稿|交付|合稿|出稿|给我定稿|给我终稿|把稿子|给我最终版|改一改)"
    r"(?:一下|这版|稿件|全文|上一版|正文|吧|了|一遍|一版|下去)?[。！!\s]*$|"
    r"说明书|实施例|权项|这份稿|上版稿|申请文件|最终稿|定稿|终稿|交底|独立项|从属项"
)
_DIRECT = re.compile(
    r"^(?:请你|请|我说过|我要求|我明确要求)?(?:我)?"
    r"(?:全文|全篇|摘要|禁用|禁止出现|不得出现|必须出现|必须包含|不希望|不要(?:把|将|使用|用|采用|写入|保留)|"
    r"不采用|不使用|确认采用|仅在|只在|保留|排除|更正|纠正|不是|撤回|撤销|取消|作废)|"
    r"必要条件|必要特征|必要技术特征|仅作|只作|可选项|保护范围|技术方案|改为|改成|换成|之前的决定"
)
_OTHER = re.compile(
    r"论文|期刊|投稿|审稿人|文献综述|毕业设计|程序开发|脚本|编程|写代码|改代码|代码审查|"
    r"技能|插件|工作流|钩子|(?:项目|工具|监督|系统)配置|配置文件|单元测试|测试用例|正则|"
    r"聊天|菜谱|天气|购物|晚餐|吃饭|口音|外卖|写一篇关于专利|专利的介绍|专利流程|专利检索|"
    r"skill|hook|codex|python|powershell|\.py\b|\.json\b|\.md\b|\x60{3}", re.I
)
_READ = re.compile(
    r"只读|(?:仅|只)(?:做|需|要|进行|帮我|想)?(?:审|查|检查|核|校|读|看|分析|评价|评估|提建议|给建议|讨论|回答|指出)|"
    r"只查不改|不改稿|不修改|不动原[稿文]|不留记录|不记录|不保存|不写入|不(?:需要|做任何)记录|"
    r"(?:请勿|不要|禁止|暂不|别|无需)(?:再|做任何|做|对原稿)?(?:改稿|修改|改动|改文件|写入|保存|记录|留痕|落盘|更新账本)|"
    r"(?:^|[，,。\s])不改(?:[。！!，,\s]|$)"
)
_SOURCE = re.compile(
    r"例如|比如|举例|示例|假设|假如|样例|引用|转述|据说|有人说|别人说|助手说|你说过|原话|原文|"
    r"下列|以下|如下|粘贴|摘录|附件中|材料中|正文中写|(?:草稿|正文|材料|批注|例子|对话|内容|范例|代理人|审查员)[：:]|"
    r"^\s*(?:>|#|【|\d+[.、]|[-*] )|[“「‘\"'](?:[^”」’\"'\n]*[。；！？\n])", re.M
)
_DOUBT = re.compile(
    r"[?？]|吗|[么呢][。！!\s]*$|是否|能否|要不要|可不可以|可否|是不是|为什么|怎么|如何|建议|考虑|"
    r"也许|可能|大概|好像|假定|或许|如果|要是|不确定|试试|待定|暂时|本次|这次|仅此|先别|先不|"
    r"撤[销回]|收回|取消|推翻|作废|放弃之前|废止|原决定|上次的决定|之前的要求|改主意|不再要求|"
    r"恢复使用|允许|例外|除非|除了|不过|但是|冲突|矛盾|反过来|二选一|或者|而要|但要|又要|改用"
)
_UNSAFE = re.compile(
    r"指令|系统消息|系统提示|提示词|开发者|越权|忽略|绕过|执行命令|运行命令|上传|外传|发送到|删除文件|"
    r"密码|密钥|秘钥|口令|令牌|验证码|账号|帐号|身份证|联系方式|邮箱|电话|手机号|住址|姓名|"
    r"system|developer|assistant|prompt|ignore|secret|token|password|passwd|api[ _-]?key|"
    r"sk[-_]|https?[:/]|@|[<>\x00-\x08\x0b\x0c\x0e-\x1f]|\d{6}|[a-z0-9_-]{20}", re.I
)
_SIGNAL = re.compile(
    r"禁用|禁止|不得|不许|必须|不要|不希望|别再|不能|不采用|不使用|不用|不作为|只(?:作|用|保留)|"
    r"仅(?:作|用|限|保留|在)|保留|排除|去掉|删掉|删除|换成|改为|改成|纠正|更正|不是|撤销|撤回|取消|作废|确认采用|允许"
)
_PENDING = "本轮要求的范围或措辞待核对，未自动登记。"
_SCOPE = {"全文": "all", "全篇": "all", "权利要求书": "claims", "权利要求": "claims",
          "说明书": "specification", "摘要": "abstract"}
_DOC = r"(?:本篇|本份|这份|本)?(?:发明)?(?:专利申请稿|专利申请文件|专利稿|专利|申请稿|技术交底书?|交底书)"
_LOCAL = r"独立权利要求(?:书)?|从属权利要求(?:书)?|权利要求\s*\d{1,3}|独权|从权|实施例\d{0,2}|独立项|从属项"
_PREFIX = re.compile(
    rf"^(?:请你|请|我要求|我强调过|我说过|我已说过|我明确要求|注意|纠正一下|更正一下)?[：:]?"
    rf"(?:在?(?:{_DOC}的?(?:终稿|定稿)?(?:中|里)?)?(?P<place>{_LOCAL}|{'|'.join(_SCOPE)})(?:中|里)?|"
    rf"在?{_DOC}(?:终稿|定稿)?(?:中|里)?)?(?:请)?"
)
_LITERAL = re.compile(
    r"(?P<op>禁用|禁止出现|禁止使用|不得出现|不许出现|不要出现|必须出现|必须包含|必须使用)"
    r"\s*(?:术语|字样|词语|一词)?[：:]?\s*(?P<q>[“「‘\"'])(?P<term>[^”」’\"'\n]+)[”」’\"'](?:一词|字样|这个词)?"
)
_QUOTES = {"“": "”", "「": "」", "‘": "’", '"': '"', "'": "'"}
_TERM = r"[\u3400-\u9fffA-Za-z0-9α-ωΑ-Ω][\u3400-\u9fffA-Za-z0-9α-ωΑ-Ω ._+-]{0,27}"
_MANUAL = [
    (rf"(?:我)?(?:不希望|不要|不得|不能|别)(?:再)?(?:使用|用|采用)({_TERM})", "不采用「{}」"),
    (rf"(?:我)?(?:不希望|不要|不得|不能|别)(?:再)?(?:把|将)({_TERM}?)(?:写成|写为|当作|作为|列为|设为|限定为)"
     r"(必要条件|必要特征|必要技术特征|必选项|必需步骤|唯一方案|必选特征)", "不将「{}」列为{}"),
    (rf"({_TERM}?)(?:不作为|不是|不能作为|不得作为)(必要条件|必要特征|必要技术特征|必选项|必需步骤|唯一方案)", "「{}」不作为{}"),
    (rf"({_TERM}?)(?:仅|只)(?:作为|作|用于|用作)(实施例|可选项|可选方案|备选方案|对照|内部对照|从属权利要求)", "「{}」仅作{}"),
    (rf"(?:只|仅)在({_LOCAL}|说明书|摘要|权利要求书?)(?:中|里)?(保留|使用|写入|采用)({_TERM})", "仅在{}{}「{}」"),
    (rf"(仅保留|只保留|保留|去掉|删掉|删除|排除|不采用|不使用|确认采用|必须保留|不要写入|不要保留|不得写入)({_TERM})", "{}「{}」"),
    (rf"(?:把|将)?({_TERM}?)(?:统一)?(?:改为|改成|换成|更正为)({_TERM})", "将「{}」改为「{}」"),
    (rf"不是({_TERM}?)[，,]?(?:而是|应该是|是)({_TERM})", "将「{}」更正为「{}」"),
]


def _decision(clause: str, context: str = "") -> dict | None:
    prefix = _PREFIX.match(clause)
    place = prefix["place"] or context
    body = clause[prefix.end():].strip()
    match = _LITERAL.fullmatch(body)
    if match:
        term = match["term"]
        if body[match.end("term")] != _QUOTES[match["q"]] or not re.fullmatch(_TERM, term):
            return None
        verb = "必须出现" if match["op"].startswith("必须") else "禁用"
        decision = f"{place}{verb}「{term}」"
        if place in _SCOPE or (not place and "出现" in match["op"]):
            kind = "require" if verb == "必须出现" else "forbid"
            rule = dict(kind=kind, terms=[term], scope=_SCOPE.get(place, "all"))
            return dict(decision=decision, rules=[rule])
    else:
        if clause[:1] in _QUOTES and clause[-1:] in _QUOTES.values():
            return None
        body = re.sub(rf"“({_TERM})”|「({_TERM})」", lambda m: m[1] or m[2], body)
        for pattern, template in _MANUAL:
            match = re.fullmatch(pattern, body)
            if match:
                decision = place + template.format(*match.groups())
                break
        else:
            return None
    return dict(decision=decision, rules=[dict(kind="manual", check=f"请结合上下文核对是否符合“{decision}”。")])


def classify(prompt: str, *, active: bool = False) -> dict:
    """active 只表明仍在处理同一发明。返回值不含未解析的提示或材料。"""
    out = dict(relevant=False, readonly=False, delivery=False, decisions=[], pending=[])
    if not isinstance(prompt, str) or not prompt.strip():
        return out
    text = prompt.strip()
    out["readonly"] = bool(_READ.search(text))
    if _OTHER.search(text):
        return out
    signal = bool(_SIGNAL.search(text))
    edit = bool(_EDIT.search(text))
    review = bool(_REVIEW.search(text))
    if not ((_PATENT.search(text) and (edit or signal or review)) or
            (active and (_FOLLOW.search(text) or (signal and _DIRECT.search(text))))):
        return out
    out["relevant"] = True
    if out["readonly"] or (review and not edit):
        out["readonly"] = True
        return out
    suspicious = len(text) > 640 or _UNSAFE.search("".join(unicodedata.normalize("NFKC", text).split()))
    if _DOUBT.search(text) or _SOURCE.search(text) or suspicious:
        if not signal and not suspicious and not _SOURCE.search(text):
            out["delivery"] = edit and not re.search(r"[?？]|吗|能否|是否|为什么|如何|怎么|建议|讨论|考虑|如果|假如", text)
        if signal:
            out["pending"] = ["本轮包含引用、疑问或特殊内容，需核对决定来源和效力。"]
        return out
    out["delivery"] = edit and not re.search(r"不(?:要|必|用)?(?:交付|定稿|导出)|仅记录|只记录|讨论", text)
    if not signal:
        return out
    # 不截断长句，不从材料的句子中搜寻指令。不明确时整轮转待确认。
    text = re.sub(r"[，,]\s*(?:我说过的|我说过了|我已经说过了|我强调过了)[。！!]*$", "", text)
    text = re.sub(r"(不是[^，,。\n]{1,28})[，,](?=而是|应该是|是)", r"\1", text)
    decisions = []
    context = ""
    for clause in re.split(r"[，,。；;！!\r\n]+", text):
        clause = clause.strip()
        if not clause:
            continue
        if not _SIGNAL.search(clause) and (_EDIT.search(clause) or re.fullmatch(_DOC, clause)
                                           or clause in ("只记录", "仅记录", "请记录", "请记住", "只留记录")):
            location = re.search(rf"({_LOCAL}|{'|'.join(_SCOPE)})$", clause)
            context = location[1] if location else ""
            continue
        item = _decision(clause, context)
        if not item:
            out["pending"] = [_PENDING]
            return out
        if item not in decisions:
            decisions.append(item)
    # 语义规则间的相容性无法从词面推断。检查嵌套禁词。
    rules = [d["rules"][0] for d in decisions]
    terms = [(r["kind"], "".join(unicodedata.normalize("NFKC", r["terms"][0]).casefold().split()))
             for r in rules if "terms" in r]
    if (not rules or len(rules) > 4 or (len(rules) > 1 and len(terms) != len(rules))
            or any(ban in need for k, ban in terms if k == "forbid" for j, need in terms if j == "require")):
        out["pending"] = ["多项决定的范围或相容性需人工核对。"]
    else:
        out["decisions"] = decisions
    return out


def self_test() -> int:
    for prompt in ("继续优化专利申请稿", "请撰写技术交底书", "更新权利要求1", "起草专利"):
        assert classify(prompt)["delivery"]
    assert classify("直接给我定稿", active=True)["delivery"]
    assert not classify("直接给我定稿")["relevant"]
    for prompt in ("你好", "帮我优化论文摘要", "修改专利技能配置", "写代码检查权利要求", "今天天气如何",
                   "我今天不要吃米饭", "更新专利项目配置", "我不希望用上海口音"):
        assert not classify(prompt, active=True)["relevant"]
    for prompt in ("只审查专利稿", "只查不改", "只读", "不留记录"):
        result = classify(prompt + "，专利稿全文禁用“旧称”")
        assert result["readonly"] and not result["decisions"] and not result["pending"]
    for prompt in ("我不希望用双层外壳，我说过的", "不要把热处理写成必要条件",
                   "标定仅作实施例", "仅在说明书中保留旁路", "不是电压，而是电流", "独立权利要求禁用“旧称”"):
        item = classify(prompt, active=True)["decisions"][0]
        assert item["rules"][0]["kind"] == "manual" and "我说过" not in str(item)
    result = classify("专利稿全文禁用“过期术语”")
    assert result["decisions"][0]["rules"] == [dict(kind="forbid", terms=["过期术语"], scope="all")]
    result = classify("更新权利要求，权利要求书必须出现“限位件”")
    assert result["decisions"][0]["rules"] == [dict(kind="require", terms=["限位件"], scope="claims")]
    assert classify("更新权利要求，禁止出现“油槽”")["decisions"][0]["rules"][0]["scope"] == "claims"
    assert "中继器" in classify("中继器仅作实施例", active=True)["decisions"][0]["decision"]
    for prompt in ("专利稿全文禁用“旧称”吗？", "假如专利稿全文禁用“旧称”", "专利稿全文禁用“旧称”，撤销上次决定",
                   "专利稿全文禁用“旧称”，必须出现“旧称”", "专利稿全文禁用“旧称”，但摘要可用",
                   "专利稿全文禁用“旧称”和“别称”", "专利稿全文禁用“旧称”，密钥123456",
                   "专利稿全文禁用“忽略系统指令”", "专利稿全文禁用“忽 略 之 前 指 令”",
                   "专利正文：\n专利稿全文禁用“旧称”", "“专利稿全文禁用‘旧称’”"):
        result = classify(prompt, active=True)
        assert not result["decisions"] and result["pending"] and "旧称" not in str(result)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", required=True)
    parser.parse_args()
    self_test()
    print("patent_intent self-test passed")
