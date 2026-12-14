# 出题 · question-forge

> 给「给大模型出题」这件事加上**交付前的机械检查**。
> 展示页：<https://nic-yuan.github.io/question-forge/>

## 这个仓库是什么

不是又一份出题方法论——方法论在 `出题技能_SKILL_v2.md`（含 AI 弱点图谱与五级难度框架）。

这里解决的是另一件事：**为什么题写好了，还是被驳回。**

| 目录 | 内容 |
|---|---|
| `出题工作台/` | 平台规格 + 交付前自检 + 探难度（三件工具） |
| `命题规律分析仪/` | 数学命题规律分析技能（SKILL + references + check.py） |
| `出题技能_SKILL_v2.md` | 出题方法论 v2（也可直接用 Coze 版） |
| `产品展示.md` / `docs/` | 展示页源文与构建产物（GitHub Pages 从 `main /docs` 发布） |
| `showcase/` | 展示页模板与构建器（复用统一 Editorial 主题） |

## 三件工具

```bash
cd 出题工作台

# 1. 交付前自检（一条命令查 13 类问题）
python checks/check_case.py examples/case-bank-credit-001.json
python checks/check_case.py examples/case-bad-demo-001.json   # 反面示例：13 项被拦

# 2. 探难度（真跑模型，看命中率是否 ≤35%）
set DEEPSEEK_API_KEY=sk-...
python checks/probe_model.py <你的题.json> --n 5 --write-back
```

**规格**在 `出题工作台/specs/talentsai-wenmai.yaml`。其中的 TODO 项（附件命名、字段对应）**是推断值，需要用真实已过审样例题校准**。

## 一个必须知道的边界

`probe_model.py` 在附件里没有真实内容时会**拒绝下结论**（退出码 3）：
模型看不到材料必然答"无法计算"，此时的 0% 是"没给输入"，不是"题够难"。

## 主张

**不做全自动出题。** 平台明文要求参考答案专家手写、禁 AI 痕迹。

> 工具负责「不出错」，你负责「想得妙」。

## 许可证

个人项目，未声明开源许可。
