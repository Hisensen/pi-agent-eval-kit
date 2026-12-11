# Pi Agent Backtest & Evaluation Kit (`pi-agent-eval-kit`)

面向 **Pi (`pi-coding-agent`)** 架构业务 Agent 的自动回测与三层评测套件，包含高仿真本地模拟 Agent（纯 LLM 驱动 + 静态业务底表）以及独立解耦的自动评测系统。

## 目录结构

```
pi-agent-eval-kit/
├── mock_pi_agent/                  # 纯 LLM 驱动的本地 Pi 架构模拟 Agent
│   ├── generate_mock_data.py       # 静态业务底表、营收表与权限配置生成脚本
│   ├── data/                       # 静态模拟台账、营收表与 auth_rules.json
│   ├── agents/client_agent/        # 业务 SKILL.md 与初始记忆库
│   ├── pi_core/                    # Pi 树形 Session 记录器、10 工具集、LLM 主循环
│   └── run_agent.py                # 单次运行入口
└── eval_system/                    # 独立解耦的自动回测与三层评测系统
    ├── datasets/golden_cases.jsonl # 标准测试题库（含得分点与合规红线）
    ├── core/                       # Pi 树形 Trace 解析器 + L1/L2/L3 评测器 + HTML 报告生成
    ├── eval_trace.py               # 离线批改 / 双版本双向 A/B 盲测入口
    └── run_backtest.py             # 一键批量回测与门禁汇总入口
```

## 快速开始

### 1. 安装依赖与配置模型
```bash
pip install -r mock_pi_agent/requirements.txt
cp mock_pi_agent/.env.example mock_pi_agent/.env
# 编辑 mock_pi_agent/.env 填入你的 OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_MODEL
```

### 2. 运行本地 Pi Agent 生成 Trace
```bash
cd mock_pi_agent
python3 run_agent.py
```

### 3. 运行离线评测或一键批量回测
```bash
cd eval_system

# 离线评测并对比两份 Trace（自动触发双向 A/B 盲测）
python3 eval_trace.py --traces <trace_a.jsonl> <trace_b.jsonl> --labels "Baseline" "Candidate" --case-id case_001

# 一键批量回测全部标准考题
python3 run_backtest.py --tag v1_test
```

## 评分架构（满分 100 分）
- **L1 工程与规范（20 分，纯 Python）**：主链完整性、耗时与超时检测、工具报错、图表视觉自检合规、核心实体召回率。
- **L2 数据真实性（30 分，红线一票否决）**：将报告关键数字与权限声明回溯核对 Trace 工具返回证据池，发现编造/篡改直接阻断。
- **L3 业务质量（50 分，LLM-as-a-Judge）**：Checklist 原子得分点（30 分）+ 四维 Rubric（20 分）+ 双向交换位置 Pairwise A/B 盲测。
