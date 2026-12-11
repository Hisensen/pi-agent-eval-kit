#!/usr/bin/env python3
"""
入口 2：一键自动回测流水线（Backtest Runner）。

自动读取 datasets/golden_cases.jsonl 中的全部（或指定）考题：
1. 逐题启动 mock_pi_agent (纯 LLM Pi Agent) 真实执行并落盘新的 *_entries.jsonl；
2. 自动送入 L1 代码体检 + L2 防幻觉对账 + L3 裁判打分；
3. 生成全量回归 JSON 与交互式 HTML 体检报告并给出上线门禁判定。

用法示例：
  python3 run_backtest.py                          # 跑全量 3 道标准考题
  python3 run_backtest.py --cases case_001 case_003 --open
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from typing import Any, Dict, List

# 把 mock_pi_agent 加入导入路径以便直接调度 PiAgent
EVAL_ROOT = os.path.dirname(os.path.abspath(__file__))
WORKSPACE_ROOT = os.path.dirname(EVAL_ROOT)
AGENT_ROOT = os.path.join(WORKSPACE_ROOT, "mock_pi_agent")
if AGENT_ROOT not in sys.path:
    sys.path.insert(0, AGENT_ROOT)

from core.llm_client import JudgeLLMClient, load_env_candidates
from core.report_html import generate_html_report
from eval_trace import evaluate_single_trace
from pi_core.agent import PiAgent
from pi_core.session import PiSessionLogger
from pi_core.tools import PiToolRegistry


def load_cases(dataset_path: str, filter_ids: List[str] | None = None) -> List[Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []
    with open(dataset_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            obj = json.loads(line)
            if not filter_ids or obj.get("case_id") in filter_ids:
                cases.append(obj)
    return cases


def main() -> None:
    load_env_candidates()
    default_dataset = os.path.join(EVAL_ROOT, "datasets", "golden_cases.jsonl")

    parser = argparse.ArgumentParser(description="Pi Agent 一键批量自动回测与评测流水线")
    parser.add_argument("--dataset", type=str, default=default_dataset, help="标准题库 jsonl 路径")
    parser.add_argument("--cases", nargs="*", default=None, help="只跑指定的 case_id（默认跑全部）")
    parser.add_argument("--model", type=str, default=None, help="被测 Agent 使用的模型（默认读 .env）")
    parser.add_argument("--tag", type=str, default="backtest", help="本次回测版本标签（如 v1_baseline / v2_new_prompt）")
    parser.add_argument("--open", action="store_true", help="完成后自动打开 HTML 报告")
    args = parser.parse_args()

    cases = load_cases(args.dataset, args.cases)
    if not cases:
        print("未匹配到任何测试用例，请检查 --cases 或题库文件。", file=sys.stderr)
        sys.exit(1)

    llm_judge = JudgeLLMClient()
    data_dir = os.path.join(AGENT_ROOT, "data")
    results: List[Dict[str, Any]] = []

    print(f"[Backtest] 启动批量回测 tag={args.tag} | 用例数={len(cases)} | 裁判模型={llm_judge.model}")

    for idx, case in enumerate(cases, start=1):
        cid = case["case_id"]
        user_email = case.get("user_email", "hejiazheng@citics.com")
        print(f"\n==================== [{idx}/{len(cases)}] 回测执行 {cid} ({case['scene']}) ====================")

        session = PiSessionLogger(project_root=AGENT_ROOT, user_email=user_email)
        tools = PiToolRegistry(session=session, data_dir=data_dir)
        agent = PiAgent(session=session, tools=tools, model=args.model, verbose=True)
        agent.run(case["query"])

        eval_res = evaluate_single_trace(
            trace_path=session.jsonl_path,
            label=f"{args.tag} · {cid}",
            llm=llm_judge,
            case=case,
        )
        eval_res.pop("_parsed", None)
        results.append(eval_res)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    reports_dir = os.path.join(EVAL_ROOT, "reports")
    os.makedirs(reports_dir, exist_ok=True)
    json_out = os.path.join(reports_dir, f"backtest_{args.tag}_{ts}.json")
    html_out = os.path.join(reports_dir, f"backtest_{args.tag}_{ts}.html")

    with open(json_out, "w", encoding="utf-8") as f:
        json.dump({"tag": args.tag, "generated_at": ts, "results": results}, f, ensure_ascii=False, indent=2)

    generate_html_report(results, html_out, title=f"Pi Agent 批量回测报告（{args.tag}）")

    pass_cnt = sum(1 for r in results if r["gate"] == "PASS")
    block_cnt = sum(1 for r in results if r["l2"]["hallucination_block"])
    avg_score = round(sum(r["total_score"] for r in results) / len(results), 1)
    overall_gate = "PASS" if (block_cnt == 0 and pass_cnt == len(results)) else "BLOCK"

    print("\n" + "=" * 72)
    print(f"[回测汇总] 通过 {pass_cnt}/{len(results)} | 幻觉阻断 {block_cnt} | 平均分 {avg_score} | 总体门禁: {overall_gate}")
    print(f"[JSON 报告] {json_out}")
    print(f"[HTML 报告] {html_out}")
    print("=" * 72)

    if args.open and sys.platform == "darwin":
        subprocess.run(["open", html_out], check=False)


if __name__ == "__main__":
    main()
