# Pi Coding Agent（证券业务 Agent 本地环境 · 纯 LLM 驱动）

严格对齐真实样本 `20261207134801-564a1923_entries.jsonl` 的本地 **Pi 架构证券分析 Agent**。
所有业务底表、权限规则和初始记忆均**事先静态生成**，Agent 运行时纯粹由真实大模型自主规划、查数、写 Python 算分画图并输出标准 Pi 树形 `entries.jsonl`。

## 1. 事先静态造好的数据资产（`data/`）
- `data/bond_bid_ledger.xlsx`：319 条一级投标与转售台账（其中 259 条中票与真实 Trace 的 16 家客户指标严格对齐，另含 60 条短融/公司债/金融债支撑扩展场景）。
- `data/client_scale_revenue.xlsx`：16 家客户 2026 年 1-11 月规模与营收明细（176 条）。
- `data/auth_rules.json`：按用户邮箱隔离的行级权限配置（`hejiazheng@citics.com` 为真实受限权限，`admin@citics.com` 为全权限测试账号）。
- `agents/client_agent/memory/memory_store.json`：预置的历史业务分析经验。

*(如需重置静态数据，运行 `python3 generate_mock_data.py` 即可。)*

## 2. 配置大模型并运行

```bash
cd /Users/macbookpro/Desktop/中信证劵/mock_pi_agent

# 第一步：复制配置模板并填入你的 API Key / 网关 / 模型名
cp .env.example .env

# 第二步：启动纯 LLM 驱动的 Pi Agent（默认使用受限账号 hejiazheng@citics.com）
python3 run_agent.py

# 可选：切换全权限测试账号或自定义提问
python3 run_agent.py --user admin@citics.com --query "帮我分析2026年基金类客户的一级投标排名与中标率"
```

每次运行完毕，会在 `agents/client_agent/users/<email>/sessions/` 下自动生成：
- `<session_id>_entries.jsonl`（严格遵循 Pi 树形规范的 Trace 日志）
- `<session_id>/working/`（大模型本次执行写出的 Python 脚本、图表 `.png`、明细 `.xlsx`）
