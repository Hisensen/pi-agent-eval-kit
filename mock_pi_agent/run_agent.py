#!/usr/bin/env python3
"""
纯 LLM 驱动的 Pi 架构证券业务 Agent (client_agent) 启动入口。

使用前：
  1. 确保已生成静态数据（data/ 目录已有文件，或重新运行 python3 generate_mock_data.py）
  2. 复制 .env.example 为 .env 并填入 OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_MODEL
  3. 运行：python3 run_agent.py
"""
import argparse
import os
import sys

from pi_core.agent import PiAgent
from pi_core.session import PiSessionLogger
from pi_core.tools import PiToolRegistry

DEFAULT_QUERY = """【OFR 1.82%，26紫荆MTN001，102690091.IB】
债券评级：-/AAA
发行规模：1.40亿元
债券期限：3年
票面利率：1.50%
上市日期：11月3日
发行人：紫荆国际能源（香港）有限公司
担保人：中国电力工程顾问集团有限公司（主体评级AAA）

我要处置以上债券，请针对该支债券的债券类型、发行人名称、发行期限，推荐5家重点询价客户"""


def load_dotenv_file(env_path: str) -> None:
    """零依赖加载项目根目录 .env 文件（不覆盖已有环境变量）。"""
    if not os.path.isfile(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


def main() -> None:
    project_root = os.path.dirname(os.path.abspath(__file__))
    load_dotenv_file(os.path.join(project_root, ".env"))

    parser = argparse.ArgumentParser(description="Pi Coding Agent (纯 LLM 驱动 · 静态模拟数据)")
    parser.add_argument("--query", type=str, default=DEFAULT_QUERY, help="业务提问内容")
    parser.add_argument("--user", type=str, default="hejiazheng@citics.com", help="用户邮箱（决定 data/auth_rules.json 中的行级权限）")
    parser.add_argument("--model", type=str, default=None, help="模型名称（默认读取 OPENAI_MODEL）")
    parser.add_argument("--base-url", type=str, default=None, help="OpenAI 兼容网关地址（默认读取 OPENAI_BASE_URL）")
    parser.add_argument("--api-key", type=str, default=None, help="API Key（默认读取 OPENAI_API_KEY）")
    parser.add_argument("--max-turns", type=int, default=25, help="最大工具调用轮次")
    parser.add_argument("--simulate-timeout", action="store_true", help="模拟 memory_search 超时异常")
    args = parser.parse_args()

    data_dir = os.path.join(project_root, "data")
    if not os.path.isfile(os.path.join(data_dir, "bond_bid_ledger.xlsx")):
        print("未找到静态数据文件，请先运行：python3 generate_mock_data.py", file=sys.stderr)
        sys.exit(1)

    session = PiSessionLogger(project_root=project_root, user_email=args.user)
    tools = PiToolRegistry(
        session=session,
        data_dir=data_dir,
        simulate_memory_timeout=args.simulate_timeout,
    )
    agent = PiAgent(
        session=session,
        tools=tools,
        model=args.model,
        api_key=args.api_key,
        base_url=args.base_url,
        max_turns=args.max_turns,
    )

    print(f"[Pi Agent] 会话启动: {session.session_id} | 用户: {args.user} | 模型: {agent.model}")
    report = agent.run(args.query)

    print("\n" + "=" * 72)
    print("最终输出报告：")
    print("=" * 72)
    print(report)
    print("=" * 72)
    print(f"[Pi Trace 已落盘] {session.jsonl_path}")
    print(f"[工作区产物目录]  {session.working_dir}")


if __name__ == "__main__":
    main()
