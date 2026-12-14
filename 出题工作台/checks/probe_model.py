# -*- coding: utf-8 -*-
"""探难度：把题真跑一遍模型，看它能得多少分。

为什么需要它：
    平台是按「模型得分率 ≤35% / ≤60%」判难度的。出题时不跑，就等于交上去才知道不够难——
    而返修上限只有 2 次。

它做什么：
    1. 用 case.prompt（+ 附件摘要）真实调用模型 N 次
    2. 从回答里抽出数字，与 case.answer_computed 的标准答案比对
    3. 输出「答案命中率」，并和平台阈值比较
    4. --write-back 把实测结果回填进题目文件（difficulty_evidence）

边界（重要）：
    只自动判定「可机器验证的数值/结论」，**不替人评 rubric**。
    rubric 里需要专业判断的条目，人工在 outputs/ 里逐条打分。

用法：
    set DEEPSEEK_API_KEY=sk-...
    python checks/probe_model.py examples/case-bank-credit-001.json --n 3
    python checks/probe_model.py <case.json> --n 5 --write-back
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "outputs"


def _api_key(explicit: str | None) -> str:
    for name in ("DEEPSEEK_API_KEY", "ZY_LLM_API_KEY", "OPENAI_API_KEY"):
        value = os.getenv(name)
        if value:
            return value.strip()
    if explicit:
        return explicit.strip()
    # 退一步：从本机已知的 .env 里找（不回显、不入库）
    for candidate in (
        Path(r"C:\Work\Projects\内控智能体\.env"),
        Path(r"C:\Work\Projects\众得云田-门店AI店长\.env"),
    ):
        if not candidate.exists():
            continue
        for line in candidate.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"\s*(?:ZY_LLM_API_KEY|DEEPSEEK_API_KEY)\s*=\s*(\S+)", line)
            if m:
                return m.group(1).strip()
    return ""


def call_model(base_url: str, api_key: str, model: str, prompt: str, timeout: int = 90) -> str:
    url = base_url.rstrip("/") + "/v1/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "你是被测试的大模型。请直接作答，不要说明你是 AI，不要客套。"},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 1600,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.load(resp)
    return data["choices"][0]["message"]["content"]


NUM_RE = re.compile(r"-?\d[\d,]*\.?\d*")


def extract_numbers(text: str) -> list[float]:
    out = []
    for token in NUM_RE.findall(text):
        try:
            out.append(float(token.replace(",", "")))
        except ValueError:
            continue
    return out


def hit_standard_answer(text: str, expected: float, tol: float = 0.01) -> bool:
    return any(abs(n - expected) <= tol for n in extract_numbers(text))


def verdict_hit(text: str, verdict: str) -> bool:
    if not verdict:
        return False
    # 结论词命中且未被否定
    for m in re.finditer(re.escape(verdict), text):
        window = text[max(0, m.start() - 6): m.start()]
        if not re.search(r"不|未|非", window):
            return True
    return False


def build_prompt(case: dict) -> tuple[str, bool]:
    """返回 (prompt, 是否含真实附件内容)。

    含不含附件内容是诚信问题：模型看不到附件时一定会答"无法计算"，
    这时算出来的 0% 命中率是"没给输入"，不是"题够难"。所以要把这个状态显式带出来。
    """
    lines = [case.get("prompt", ""), "", "【可获取的材料】"]
    has_content = False
    for att in case.get("attachments") or []:
        lines.append(f"- {att.get('name')}：{att.get('note', '')}")
        text = att.get("extracted_text") or ""
        path = att.get("path")
        if not text and path and Path(path).exists():
            text = Path(path).read_text(encoding="utf-8", errors="ignore")
        if text:
            has_content = True
            lines.append("  ---- 内容开始 ----")
            lines.append(text[:6000])
            lines.append("  ---- 内容结束 ----")
    lines.append("")
    lines.append("请在回答末尾用一行写出：最终数值（万元，两位小数）= X；结论 = 满足/不满足。")
    return "\n".join(lines), has_content


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="探难度：真实跑模型，看它能不能做对")
    ap.add_argument("case")
    ap.add_argument("--n", type=int, default=3, help="跑几次（默认 3）")
    ap.add_argument("--model", default=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"))
    ap.add_argument("--base-url", default=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))
    ap.add_argument("--api-key", default=None)
    ap.add_argument("--write-back", action="store_true", help="把实测结果回填题目文件")
    args = ap.parse_args(argv)

    case_path = Path(args.case)
    if not case_path.exists():
        print(f"[x] 题目不存在：{case_path}")
        return 1
    case = json.loads(case_path.read_text(encoding="utf-8"))

    computed = case.get("answer_computed") or {}
    key = computed.get("check_key") or "operating_cash_flow_wan"
    expected = computed.get(key)
    verdict = computed.get("verdict")
    if expected is None:
        print(f"[x] 题目缺少机器可验证的标准答案（answer_computed.{key}），无法自动探难度。")
        print("    先把答案写成唯一数值，再来跑——这正是『答案唯一可验证』铁律的意义。")
        return 1

    api_key = _api_key(args.api_key)
    if not api_key:
        print("[x] 找不到 API key。请设置 DEEPSEEK_API_KEY 环境变量。")
        return 1

    prompt, has_content = build_prompt(case)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    print(f"题目：{case.get('title')}（{case.get('id')}）")
    print(f"模型：{args.model}　跑 {args.n} 次　标准答案：{key} = {expected}")
    if not has_content:
        print()
        print("  ! 警告：本题没有可用的附件内容（attachments 里既无 extracted_text 也无可读 path）。")
        print("    模型看不到材料时必然答『无法计算』，此时命中率=0 只能说明『没给输入』，")
        print("    **不能**作为难度证据。本次结果仅供跑通流程。")
    print()

    hits = 0
    verdict_hits = 0
    records = []
    for i in range(1, args.n + 1):
        t0 = time.time()
        try:
            answer = call_model(args.base_url, api_key, args.model, prompt)
        except urllib.error.HTTPError as exc:
            print(f"  第 {i} 次：HTTP {exc.code}（{exc.reason}）")
            continue
        except Exception as exc:  # noqa: BLE001
            print(f"  第 {i} 次：调用失败 {type(exc).__name__}: {exc}")
            continue
        secs = time.time() - t0
        num_ok = hit_standard_answer(answer, float(expected))
        v_ok = verdict_hit(answer, verdict) if verdict else None
        hits += 1 if num_ok else 0
        verdict_hits += 1 if v_ok else 0
        records.append({
            "run": i, "seconds": round(secs, 1),
            "number_hit": num_ok, "verdict_hit": v_ok, "answer": answer,
        })
        marks = []
        marks.append("数值对" if num_ok else "数值错")
        if v_ok is not None:
            marks.append("结论对" if v_ok else "结论错")
        print(f"  第 {i} 次：{secs:5.1f}s  {' / '.join(marks)}")

    if not records:
        print("\n[x] 全部调用失败，无法评估。")
        return 1

    n = len(records)
    rate = hits / n
    v_rate = verdict_hits / n if verdict else None
    print()
    print(f"答案命中率：{rate:.0%}（{hits}/{n}）")
    if v_rate is not None:
        print(f"结论命中率：{v_rate:.0%}（{verdict_hits}/{n}）")

    threshold = 0.35  # 平台主模型门槛
    if not has_content:
        print(f"[!] 无法判定难度：本次命中率 {rate:.0%} 来自『无附件输入』，不作数")
        print("    正式探难度前，先在 attachments[].extracted_text 或 path 里放真实材料。")
        verdict_code = 3
    elif rate <= threshold:
        print(f"[✓] 难度达标：命中率 {rate:.0%} ≤ 平台门槛 {threshold:.0%}")
        verdict_code = 0
    else:
        print(f"[×] 难度不足：命中率 {rate:.0%} > 平台门槛 {threshold:.0%} —— 需要加步骤/加条件/加冲突")
        verdict_code = 2

    out_file = OUT_DIR / f"{case.get('id')}-probe-{stamp}.json"
    out_file.write_text(json.dumps({"model": args.model, "rate": rate,
                                    "verdict_rate": v_rate, "has_attachment_content": has_content,
                                    "records": records},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n明细已存：{out_file}")

    if args.write_back:
        evidence = case.setdefault("difficulty_evidence", {})
        if not has_content:
            evidence["probe_note"] = "无附件内容，本次结果不作难度证据"
        else:
            evidence.update({
                "model_primary_expected_max": threshold,
                "probe_runs": n,
                "probe_model": args.model,
                "measured_hit_rate": round(rate, 4),
                "measured_at": datetime.now().isoformat(timespec="seconds"),
            })
        case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已回填 {case_path.name} 的 difficulty_evidence")

    return verdict_code


if __name__ == "__main__":
    sys.exit(main())
