# Pi Agent 自动回测与三层评测系统 (`eval_system`)

独立于 `mock_pi_agent/` 的自动化评测与回测系统，既可以直接评测公司线上导出的任意 `*_entries.jsonl`，也可以一键调度本地 Pi Agent 跑全量回归题库。

## 评分架构（总分 100 分）
- **L1 确定性代码体检（20 分）**：沿 Pi 树形 `parent_id` 回溯主链，检查交付完整性、耗时拆解与超时瓶颈、工具报错、图表视觉自检合规与核心实体召回率。
- **L2 事实忠实度与金融防幻觉（30 分 · 红线一票否决）**：把报告里的核心数字与权限声明逐条回溯核对 Trace 工具原始返回证据池；一旦发现篡改数据或无权限编造，立即触发 `HALLUCINATION_BLOCK`。
- **L3 业务质量裁判（50 分）**：原子得分点 Checklist（30 分）+ 4 维业务 Rubric（20 分）；传入 2 份 Trace 时自动触发**双向位置交换 Pairwise A/B 盲测**。

## 常用命令

```bash
cd /Users/macbookpro/Desktop/中信证劵/eval_system

# 1. 离线评测并对比两份 Trace（自动 A/B 盲测 + 浏览器打开 HTML 报告）
python3 eval_trace.py \
  --traces "../20261207134801-564a1923_entries.jsonl" \
           "../mock_pi_agent/agents/client_agent/users/hejiazheng@citics.com/sessions/20261209103043-695def30_entries.jsonl" \
  --labels "公司线上原始版" "本地DeepSeek版" \
  --case-id case_001 --open

# 2. 一键批量回测全部 3 道标准考题（含权限边界防幻觉压测）
python3 run_backtest.py --tag v1_deepseek --open
```
