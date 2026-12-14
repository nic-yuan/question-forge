# -*- coding: utf-8 -*-
"""交付前自检：把「平台交付规格」变成可执行的硬检查。

为什么需要它：
    出题技能 v2 已经写清了铁律（答案唯一可验证、rubric 可执行、参考答案禁 AI 痕迹），
    但每次交付仍靠人肉逐条对照——而平台返修上限只有 2 次。
    这个脚本把"对照规格"变成一条命令。

用法：
    python checks/check_case.py examples/case-bank-credit-001.json
    python checks/check_case.py <case.json> --spec specs/talentsai-wenmai.yaml
    python checks/check_case.py <case.json> --json     # 机器可读输出

退出码：0 全过；1 有 FAIL。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SPEC = ROOT / "specs" / "talentsai-wenmai.yaml"

# rubric 判定条件里不该出现的主观词（除非在否定语境）
SUBJECTIVE = ["较好", "一般", "合理", "适当", "大致", "视情况而定"]
NEGATION = ["不", "无", "禁止", "不得", "避免", "非"]


def load_spec(path: Path) -> dict:
    """读 YAML；没装 pyyaml 时退化为极简解析（够用即可）。"""
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text)
    except ImportError:
        return _mini_yaml(text)


def _mini_yaml(text: str) -> dict:
    """极简 YAML：只支持本规格用到的 key: value / 列表 / 一层嵌套。"""
    root: dict = {}
    stack: list[tuple[int, dict]] = [(-1, root)]
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if line.startswith("- "):
            continue  # 列表项交给后续手工读取
        if ":" in line:
            key, _, value = line.partition(":")
            value = value.strip()
            if value:
                parent[key.strip()] = _cast(value)
            else:
                child: dict = {}
                parent[key.strip()] = child
                stack.append((indent, child))
    # 列表字段单独抽
    for field in ("required", "attachment_types", "banned_phrases", "target_level"):
        items = re.findall(rf"^\s*{field}:\s*\[(.*?)\]", text, re.M)
        if items:
            values = [v.strip().strip('"\'') for v in items[0].split(",") if v.strip()]
            _set_path(root, field, values)
        else:
            block = re.search(rf"^\s*{field}:\s*\n((?:\s*-\s*.+\n)+)", text, re.M)
            if block:
                values = [ln.strip()[2:].strip() for ln in block.group(1).splitlines()]
                _set_path(root, field, values)
    return root


def _cast(value: str):
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value.strip('"\'')


def _set_path(root: dict, field: str, values: list):
    if field in ("required", "attachment_types", "banned_phrases"):
        for holder in ("delivery", "red_lines", None):
            if holder and isinstance(root.get(holder), dict) and field in root[holder]:
                root[holder][field] = values
                return
        root.setdefault(field, values)
    else:
        root[field] = values


def _has_negation(text: str, idx: int, width: int = 6) -> bool:
    window = text[max(0, idx - width): idx]
    return any(neg in window for neg in NEGATION)


class Report:
    def __init__(self):
        self.rows: list[tuple[str, str, str]] = []

    def ok(self, item: str, detail: str = ""):
        self.rows.append(("PASS", item, detail))

    def fail(self, item: str, detail: str):
        self.rows.append(("FAIL", item, detail))

    def warn(self, item: str, detail: str):
        self.rows.append(("WARN", item, detail))

    @property
    def failed(self) -> int:
        return sum(1 for r in self.rows if r[0] == "FAIL")

    def render(self) -> str:
        icon = {"PASS": "✓", "FAIL": "✗", "WARN": "!"}
        out = []
        for status, item, detail in self.rows:
            line = f"  {icon[status]} {item}"
            if detail:
                line += f" — {detail}"
            out.append(line)
        return "\n".join(out)


def check(case: dict, spec: dict) -> Report:
    rep = Report()
    delivery = spec.get("delivery", {})
    rubric_spec = spec.get("rubric", {})
    answer_spec = spec.get("answer", {})
    difficulty = spec.get("difficulty", {})
    banned = spec.get("banned_phrases", [])

    # 1. 四件套
    required = delivery.get("required") or ["attachments", "prompt", "rubric", "reference_answer"]
    mapping = {
        "attachments": "attachments",
        "prompt": "prompt",
        "rubric": "rubric",
        "reference_answer": "reference_answer",
    }
    for key in required:
        field = mapping.get(key, key)
        value = case.get(field)
        if value in (None, "", [], {}):
            rep.fail(f"交付物 · {key}", "缺失，平台四件套缺一即驳回")
        else:
            rep.ok(f"交付物 · {key}")

    # 2. 附件命名与类型
    pattern = delivery.get("attachment_naming")
    allowed = set(delivery.get("attachment_types") or [])
    for att in case.get("attachments") or []:
        name = str(att.get("name", ""))
        if pattern and not re.match(pattern, name):
            rep.fail("附件命名", f"{name} 不符合 {pattern}")
        else:
            rep.ok("附件命名", name)
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if allowed and ext not in allowed:
            rep.fail("附件类型", f"{name} 不在白名单 {sorted(allowed)}")
    if not case.get("attachments"):
        rep.fail("附件", "至少需要 1 个附件")

    # 3. rubric
    rubric = case.get("rubric") or []
    min_items = int(rubric_spec.get("min_items", 1))
    max_items = int(rubric_spec.get("max_items", 99))
    if not (min_items <= len(rubric) <= max_items):
        rep.fail("rubric 条目数", f"{len(rubric)} 不在 {min_items}-{max_items}")
    else:
        rep.ok("rubric 条目数", str(len(rubric)))

    total = 0.0
    for item in rubric:
        rid = item.get("id", "?")
        weight = float(item.get("weight", 0))
        total += weight
        if rubric_spec.get("require_binary_verdict") and item.get("verdict") != "binary":
            rep.fail(f"rubric · {rid} 判定方式", "必须是 binary（可判 0/1），不能主观分档")
        condition = str(item.get("pass_condition", "")).strip()
        if rubric_spec.get("require_pass_condition") and not condition:
            rep.fail(f"rubric · {rid} 通过条件", "缺失，平台要求可执行")
        if condition:
            hits = [w for w in SUBJECTIVE if w in condition]
            bad = [w for w in hits if not _has_negation(condition, condition.index(w))]
            if bad:
                rep.fail(f"rubric · {rid} 主观词", f"判定条件含 {bad}，不可执行")

    tol = float(rubric_spec.get("weights_sum_tolerance", 0.001))
    if abs(total - 1.0) > tol:
        rep.fail("rubric 权重合计", f"{total:.3f} ≠ 1.0（容差 {tol}）")
    else:
        rep.ok("rubric 权重合计", f"{total:.3f}")

    # 4. 答案可验证 / 可复算
    computed = case.get("answer_computed") or {}
    if answer_spec.get("require_unique"):
        if not computed:
            rep.fail("答案唯一性", "answer_computed 为空：没有可机器验证的标准答案")
        else:
            rep.ok("答案唯一性", "存在机器可验证的标准答案")
    if answer_spec.get("require_formula"):
        if not computed.get("formula"):
            rep.fail("答案可复算", "缺少 formula，平台不接受手算值")
        else:
            rep.ok("答案可复算", "已给公式")

    # 5. formula 能真的算出那个数（带 check_expr 时执行）
    expr = computed.get("check_expr")
    if expr:
        try:
            value = eval(str(expr), {"__builtins__": {}}, {})  # noqa: S307 - 仅执行自写算式
            key = computed.get("check_key") or "operating_cash_flow_wan"
            expected = computed.get(key)
            if expected is None:
                rep.warn("算式校验", f"check_expr 算出 {value}，但没找到比对字段 {key}")
            elif abs(float(value) - float(expected)) <= 0.01:
                rep.ok("算式校验", f"{expr} = {value} ≈ {expected}")
            else:
                rep.fail("算式校验", f"{expr} = {value}，与声明的 {key}={expected} 不一致")
        except Exception as exc:  # noqa: BLE001
            rep.fail("算式校验", f"check_expr 无法执行：{exc}")
    elif answer_spec.get("require_formula"):
        rep.warn("算式校验", "未提供 check_expr，无法自动验证公式与数值是否自洽")

    # 6. 禁用词
    answer_text = json.dumps(case.get("reference_answer") or {}, ensure_ascii=False)
    for phrase in banned:
        if phrase in answer_text:
            idx = answer_text.index(phrase)
            if not _has_negation(answer_text, idx):
                kind = "AI 痕迹" if any(k in phrase for k in ("AI", "以下是", "综上", "希望")) else "禁用词"
                rep.fail(f"参考答案 · {kind}", f"出现「{phrase}」")
    if answer_spec.get("forbid_ai_traces"):
        rep.ok("参考答案 · AI 痕迹扫描", "已扫描")

    # 7. 难度目标
    target = case.get("target_level")
    allowed_levels = difficulty.get("target_level") or []
    if allowed_levels and target not in allowed_levels:
        rep.fail("难度档位", f"{target} 不在平台目标 {allowed_levels}")
    elif target:
        rep.ok("难度档位", str(target))

    evidence = case.get("difficulty_evidence") or {}
    if not evidence.get("probe_runs"):
        rep.warn("难度证据", "未跑模型探难度：平台按得分率判定，交上去才知道不够难就晚了")
    else:
        rep.ok("难度证据", f"已跑 {evidence['probe_runs']} 次")

    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="出题交付前自检")
    ap.add_argument("case", help="题目 JSON 路径")
    ap.add_argument("--spec", default=str(DEFAULT_SPEC))
    ap.add_argument("--json", action="store_true", help="输出机器可读结果")
    args = ap.parse_args(argv)

    case_path = Path(args.case)
    spec_path = Path(args.spec)
    if not case_path.exists():
        print(f"[x] 题目文件不存在：{case_path}")
        return 1
    if not spec_path.exists():
        print(f"[x] 规格文件不存在：{spec_path}")
        return 1

    case = json.loads(case_path.read_text(encoding="utf-8"))
    spec = load_spec(spec_path)
    rep = check(case, spec)

    if args.json:
        print(json.dumps(
            {"case": case.get("id"), "failed": rep.failed,
             "rows": [{"status": s, "item": i, "detail": d} for s, i, d in rep.rows]},
            ensure_ascii=False, indent=2))
        return 0 if rep.failed == 0 else 1

    print(f"题目：{case.get('title')}（{case.get('id')}）")
    print(f"规格：{spec.get('label', spec_path.name)}\n")
    print(rep.render())
    print()
    if rep.failed:
        print(f"[×] {rep.failed} 项未通过 —— 不要提交，先修")
        return 1
    warns = sum(1 for r in rep.rows if r[0] == "WARN")
    print(f"[✓] 全部通过（{warns} 项提醒）—— 可以提交")
    return 0


if __name__ == "__main__":
    sys.exit(main())
