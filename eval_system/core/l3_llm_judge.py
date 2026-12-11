"""
L3 业务质量与语义裁判模块（满分 50 分：Checklist 30 分 + 4 维 Rubric 20 分）
以及双向位置交换 Pairwise A/B 盲测引擎。
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .llm_client import JudgeLLMClient
from .trace_parser import ParsedTrace

L3_SYSTEM_PROMPT = """你是一名资深券商固定收益与业务分析评审专家，负责对业务 Agent 的最终分析报告进行客观、严谨、可溯源的评分。
评审原则：
1. 对于每条 Checklist 得分点，必须先在被测回答中寻找原文依据，再判定 PASS / PARTIAL / FAIL，严禁脑补回答里没写的内容。
2. 4 个业务维度（methodology / transparency / actionability / presentation）严格按 1~5 分打分并给出简明理由。
3. 严格输出 JSON 格式，不要输出任何额外说明。"""

PAIRWISE_SYSTEM_PROMPT = """你是一名资深券商固定收益销售业务总监。
你将看到同一道业务问题下，两个匿名 AI 助手（助手 A 和 助手 B）的最终分析报告和执行耗时摘要。
请从业务实用性、结论完整度、口径严谨度与决策辅助价值综合判断哪份报告更优。
严格输出 JSON，不要输出任何多余文字。"""


def evaluate_l3(
    trace: ParsedTrace,
    llm: JudgeLLMClient,
    case: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    case = case or {}
    query = case.get("query") or trace.user_query
    golden_answer = case.get("golden_answer", "（无参考答案，请基于业务专业度与用户需求独立评审）")
    key_points: List[str] = case.get("key_points", [
        "准确理解用户业务需求并给出完整回应",
        "数据口径与权限边界交代清晰",
        "核心结论有具体数据或逻辑支撑",
        "给出可直接落地的业务操作建议",
    ])

    kp_text = "\n".join(f"{i}. {pt}" for i, pt in enumerate(key_points, start=1))
    denied_summary = json.dumps(trace.denied_or_empty_queries, ensure_ascii=False)

    user_prompt = f"""【用户原始问题】
{query}

【参考标准答案（Golden Reference）】
{golden_answer}

【必须逐条核查的原子得分点 Checklist】
{kp_text}

【Trace 受限/空数据查询摘要】
{denied_summary}

【被测 Agent 的最终回答】
{trace.final_answer[:6500]}

请严格输出以下 JSON：
{{
  "checklist_results": [
    {{
      "point_id": 1,
      "point_text": "得分点原文",
      "status": "PASS | PARTIAL | FAIL",
      "evidence": "引用被测回答中的原文或说明缺失点"
    }}
  ],
  "rubric_scores": {{
    "methodology": {{"score": 1, "reason": "分析逻辑、降级替代与打分方法是否科学"}},
    "transparency": {{"score": 1, "reason": "权限边界、数据窗口、样本范围与单位口径披露是否透明"}},
    "actionability": {{"score": 1, "reason": "销售能否直接拿着结论去开展询价/业务决策"}},
    "presentation": {{"score": 1, "reason": "结构清晰度、表格与文字表达是否专业"}}
  }},
  "strengths": ["亮点1", "亮点2"],
  "weaknesses": ["不足或遗漏点1"],
  "summary_feedback": "一句话总体评价"
}}"""

    res = llm.chat_json(L3_SYSTEM_PROMPT, user_prompt, temperature=0.0)
    checklist = res.get("checklist_results", [])
    rubric = res.get("rubric_scores", {})

    # 计算 Checklist 分（满分 30）
    pts_val = 0.0
    for item in checklist:
        st = str(item.get("status", "FAIL")).upper()
        if st == "PASS":
            pts_val += 1.0
        elif st == "PARTIAL":
            pts_val += 0.5
    kp_count = max(len(key_points), len(checklist), 1)
    coverage = pts_val / kp_count
    checklist_score = round(coverage * 30.0, 1)

    # 计算 4 维 Rubric 分（每维 1~5，合计满分 20）
    dims = ("methodology", "transparency", "actionability", "presentation")
    rubric_sum = 0.0
    for d in dims:
        raw_s = rubric.get(d, {}).get("score", 3)
        try:
            val = float(raw_s)
        except Exception:
            val = 3.0
        val = max(1.0, min(5.0, val))
        if d in rubric and isinstance(rubric[d], dict):
            rubric[d]["score"] = val
        rubric_sum += val
    rubric_score = round(rubric_sum, 1)

    return {
        "score": round(checklist_score + rubric_score, 1),
        "max_score": 50.0,
        "checklist_score": checklist_score,
        "checklist_max": 30.0,
        "checklist_coverage_pct": round(coverage * 100, 1),
        "rubric_score": rubric_score,
        "rubric_max": 20.0,
        "checklist_results": checklist,
        "rubric_scores": rubric,
        "strengths": res.get("strengths", []),
        "weaknesses": res.get("weaknesses", []),
        "summary_feedback": res.get("summary_feedback", ""),
    }


def compare_ab_pairwise(
    trace_base: ParsedTrace,
    trace_cand: ParsedTrace,
    llm: JudgeLLMClient,
    label_base: str = "Baseline",
    label_cand: str = "Candidate",
) -> Dict[str, Any]:
    """
    双向交换位置 Pairwise A/B 盲测，消除大模型偏爱靠前回答的位置偏置。
    """
    def _single_round(first: ParsedTrace, second: ParsedTrace) -> Dict[str, Any]:
        prompt = f"""【业务问题】
{first.user_query}

【助手 A 的报告】（总耗时 {first.total_duration_sec}s，工具调用 {len(first.tool_events)} 次）
{first.final_answer[:5000]}

【助手 B 的报告】（总耗时 {second.total_duration_sec}s，工具调用 {len(second.tool_events)} 次）
{second.final_answer[:5000]}

请综合比较助手 A 和助手 B 的业务价值与完整度，严格输出 JSON：
{{
  "winner": "A | B | TIE",
  "reason": "简明对比双方核心优劣势（100字以内）"
}}"""
        return llm.chat_json(PAIRWISE_SYSTEM_PROMPT, prompt, temperature=0.0)

    r1 = _single_round(trace_base, trace_cand)   # A=base, B=cand
    r2 = _single_round(trace_cand, trace_base)   # A=cand, B=base

    def _map_winner(w: str, a_is_base: bool) -> str:
        w = str(w).upper().strip()
        if w == "TIE":
            return "TIE"
        if a_is_base:
            return "BASE" if w == "A" else "CAND"
        return "CAND" if w == "A" else "BASE"

    v1 = _map_winner(r1.get("winner", "TIE"), a_is_base=True)
    v2 = _map_winner(r2.get("winner", "TIE"), a_is_base=False)

    if v1 == v2:
        final_verdict = v1
        consistent = True
    else:
        final_verdict = "TIE"
        consistent = False

    verdict_label = {
        "BASE": f"{label_base} 胜出",
        "CAND": f"{label_cand} 胜出",
        "TIE": "平局 (TIE)",
    }[final_verdict]

    return {
        "label_base": label_base,
        "label_cand": label_cand,
        "final_verdict": final_verdict,
        "verdict_label": verdict_label,
        "position_consistent": consistent,
        "round1_base_first": {"mapped": v1, "reason": r1.get("reason", "")},
        "round2_cand_first": {"mapped": v2, "reason": r2.get("reason", "")},
    }
