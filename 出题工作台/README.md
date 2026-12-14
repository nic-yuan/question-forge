# 出题工作台

> 给「给大模型出题」这件事加上**交付前的机械检查**。
> 方法论在 `../出题技能_SKILL_v2.md`（494 行，含弱点图谱与五级难度），本目录只做三件事：**规格化、自检、探难度**。

---

## 为什么不是"再写一个出题技能"

出题技能已经有了，而且带实战教训（"藏信息"策略 v1–v3 全败）。真正卡住过审率的是三个工程问题：

| 瓶颈 | 表现 | 这里的解法 |
|---|---|---|
| 交付规格靠人肉对照 | 附件命名、rubric 结构、字数、禁用词漏一项就返修 | `specs/*.yaml` + `checks/check_case.py` |
| 答案是否可复算没人验 | 手算值与代码值差 0.01 就是错答案 | 题目里带 `check_expr`，脚本执行校验 |
| **难度是否达标交上去才知道** | 平台按"模型得分率 ≤35%/≤60%"判，返修上限 2 次 | `checks/probe_model.py` 真跑模型探难度 |

---

## 三件东西

### 1. 规格（`specs/`）

把平台要求写成可执行约束。当前只有一家（依据 v2 项目A + 官方招募页）：

```yaml
# specs/talentsai-wenmai.yaml
difficulty: { model_primary_max: 0.35, model_secondary_max: 0.60 }
delivery:   { required: [attachments, prompt, rubric, reference_answer] }
rubric:     { require_binary_verdict: true, min_items: 6 }
answer:     { require_unique: true, require_formula: true, forbid_ai_traces: true }
```

**规格里的 TODO 项（附件命名/字段对应）需要用真实已过审样例题校准**——没有样例题时，这部分是推断值，脚本会按推断值检查，请不要当成平台官方口径。

### 2. 自检（`checks/check_case.py`）

```bash
python checks/check_case.py examples/case-bank-credit-001.json
python checks/check_case.py examples/case-bad-demo-001.json   # 演示：13 项被拦
```

检查项：四件套是否齐、附件命名与类型、rubric 条目数与权重合计、**每项能否二值判定**、判定条件里有无主观词（含否定语境豁免）、答案是否唯一可验证、`check_expr` 算出来是否等于声明值、参考答案有无 AI 痕迹、难度档位、是否跑过探难度。

### 3. 探难度（`checks/probe_model.py`）

```bash
set DEEPSEEK_API_KEY=sk-...
python checks/probe_model.py examples/case-bank-credit-001.json --n 3
python checks/probe_model.py <case.json> --n 5 --write-back
```

它把题真喂给模型，抽出回答里的数字与标准答案比对，输出**答案命中率/结论命中率**，并与 35% 门槛比较。

**边界（必须知道）**：
- 只自动判定"可机器验证的数值/结论"，**不替人评 rubric**
- **附件里必须放真实内容**（`attachments[].extracted_text` 或可读的 `path`）。没有内容时模型必然答"无法计算"，此时 0% 命中率只是"没给输入"，脚本会明确警告并返回退出码 3，**不能当难度证据**

---

## 目录

```
specs/talentsai-wenmai.yaml     平台交付规格（含待校准 TODO）
checks/check_case.py            交付前自检
checks/probe_model.py           探难度（真跑模型）
examples/case-bank-credit-001.json   示例题（附件数字为演示数据）
examples/case-bad-demo-001.json      反面示例（用来验证自检能拦住）
outputs/                        探难度明细（不入库）
```

---

## 一天怎么用

1. 按 v2 方法论想题（这步不能自动化：平台明文要求参考答案专家手写、禁 AI 痕迹）
2. 写 `case.json`，数字用代码算，把算式填进 `check_expr`
3. `check_case.py` → 全绿
4. 把真实附件文本塞进 `extracted_text` → `probe_model.py --n 5`
5. 命中率 > 35% → 加步骤/加条件/加冲突，回到第 1 步
6. 命中率 ≤ 35% → 交
7. 被驳回 → 把驳回原文记进 `rejections.jsonl`，同类原因累积 3 次就改规格或加检查

---

## 一句话

**工具负责"不出错"，你负责"想得妙"。**
