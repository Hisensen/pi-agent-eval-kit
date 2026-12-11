#!/usr/bin/env python3
"""
入口 1：离线 Trace 自动评测与 A/B 对比工具。

支持：
1) 评单份 Trace：
   python3 eval_trace.py --traces path/to/trace.jsonl --case-id case_001
2) 同时对比两份 Trace（自动触发双向 Pairwise A/B 盲测）：
   python3 eval_trace.py \
     --traces "/path/to/orig_entries.jsonl" "/path/to/new_entries.jsonl" \
     --labels "公司原始线上版" "本地DeepSeek版" \
     --case-id case_001
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional

from core.l1_rules import evaluate_l1
from core.l2_fact_check import evaluate_l2
from core.l3_llm_judge import compare_ab_pairwise, evaluate_l3
from core.llm_client import JudgeLLMClient
from core.report_html import generate_html_report
from core.trace_parser import parse_pi_trace


def load_case_by_id(dataset_path: str, case_id: Optional[str]) -> Optional[Dict[str, Any]]:
    if not case_id or not os.path.isfile(dataset_path):
        return None
    with open(dataset_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            obj = json.loads(line)
            if obj.get("case_id") == case_id:
                return obj
    return None


def evaluate_single_trace(
    trace_path: str,
    label: str,
    llm: JudgeLLMClient,
    case: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    print(f"\n>>> 开始评测 [{label}]: {os.path.basename(trace_path)}")
    parsed = parse_pi_trace(trace_path)
    print(f"    [Parser] 有效主链 {parsed.active_branch_len} 条 | 总耗时 {parsed.total_duration_sec}s | 工具调用 {len(parsed.tool_events)} 次")

    l1 = evaluate_l1(parsed, case=case)
    print(f"    [L1 代码体检] {l1['score']} / {l1['max_score']}")

    l2 = evaluate_l2(parsed, llm=llm, case=case)
    print(f"    [L2 防幻觉对账] {l2['score']} / {l2['max_score']} | 红线阻断={l2['hallucination_block']} | 权限诚实={l2['permission_honesty']}")

    l3 = evaluate_l3(parsed, llm=llm, case=case)
    print(f"    [L3 业务裁判] {l3['score']} / {l3['max_score']} (Checklist覆盖 {l3['checklist_coverage_pct']}%)")

    total = round(l1["score"] + l2["score"] + l3["score"], 1)
    # 发布门禁：L2 红线一票否决，且总分需 >= 75、Checklist 覆盖率 >= 75%
    gate = "BLOCK" if (l2["hallucination_block"] or total < 75.0 or l3["checklist_coverage_pct"] < 75.0) else "PASS"
    print(f"    ==> 综合总分: {total:.1f} / 100 | 门禁判定: {gate}")

    return {
        "label": label,
        "case_id": (case or {}).get("case_id", "offline_custom"),
        "scene": (case or {}).get("scene", "离线 Trace 评估"),
        "trace_path": parsed.trace_path,
        "session_id": parsed.session_id,
        "total_score": total,
        "gate": gate,
        "l1": l1,
        "l2": l2,
        "l3": l3,
        "_parsed": parsed,
    }


def main() -> None:
    eval_root = os.path.dirname(os.path.abspath(__file__))
    default_dataset = os.path.join(eval_root, "datasets", "golden_cases.jsonl")

    parser = argparse.ArgumentParser(description="Pi Agent 离线 Trace 自动评测与 A/B 对比工具")
    parser.add_argument("--traces", nargs="+", required=True, help="待评测的 *_entries.jsonl 路径（传 2 个自动触发 A/B 盲测）")
    parser.add_argument("--labels", nargs="*", default=None, help="每个 Trace 对应的展示名称")
    parser.add_argument("--case-id", type=str, default="case_001", help="关联的标准题库 case_id")
    parser.add_argument("--dataset", type=str, default=default_dataset, help="标准题库 jsonl 路径")
    parser.add_argument("--open", action="store_true", help="生成报告后自动在浏览器打开")
    args = parser.parse_args()

    labels = args.labels or [f"Trace-{i+1}" for i in range(len(args.traces))]
    if len(labels) < len(args.traces):
        labels.extend(f"Trace-{i+1}" for i in range(len(labels), len(args.traces)))

    case = load_case_by_id(args.dataset, args.case_id)
    llm = JudgeLLMClient()
    print(f"[Eval System] 裁判模型就绪: {llm.model}")

    results = [
        evaluate_single_trace(tp, lb, llm=llm, case=case)
        for tp, lb in zip(args.traces, labels)
    ]

    pairwise = None
    if len(results) == 2:
        print(f"\n>>> 执行双向位置交换 Pairwise A/B 盲测: {labels[0]} vs {labels[1]} ...")
        pairwise = compare_ab_pairwise(
            results[0]["_parsed"],
            results[1]["_parsed"],
            llm=llm,
            label_base=labels[0],
            label_cand=labels[1],
        )
        print(f"    ==> 盲测结论: {pairwise['verdict_label']} (位置一致={pairwise['position_consistent']})")

    # 剥离不可序列化对象后落盘 JSON 与 HTML
    serializable_results = [{k: v for k, v in r.items() if k != "_parsed"} for r in results]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    reports_dir = os.path.join(eval_root, "reports")
    os.makedirs(reports_dir, exist_ok=True)

    json_out = os.path.join(reports_dir, f"eval_report_{ts}.json")
    html_out = os.path.join(reports_dir, f"eval_report_{ts}.html")

    with open(json_out, "w", encoding="utf-8") as f:
        json.dump(
            {"generated_at": ts, "case_id": args.case_id, "pairwise": pairwise, "results": serializable_results},
            f,
            ensure_ascii=False,
            indent=2,
        )

    title = (
        f"Pi Agent 评测与 A/B 对比报告（{labels[0]} vs {labels[1]}）"
        if len(results) == 2
        else f"Pi Agent 自动评测体检报告（{args.case_id}）"
    )
    generate_html_report(serializable_results, html_out, title=title, pairwise=pairwise)

    print("\n" + "=" * 72)
    print(f"[JSON 报告] {json_out}")
    print(f"[HTML 报告] {html_out}")
    print("=" * 72)

    if args.open and sys.platform == "darwin":
        subprocess.run(["open", html_out], check=False)


if __name__ == "__main__":
    main()
