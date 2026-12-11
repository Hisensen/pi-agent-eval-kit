"""
L1 确定性代码体检模块（满分 20 分，零 LLM 成本、100% 可复现）。
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional

from .trace_parser import ParsedTrace


def evaluate_l1(trace: ParsedTrace, case: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    constraints = (case or {}).get("expected_constraints", {})
    expected_entities: List[str] = (case or {}).get("expected_entities", [])
    max_dur = float(constraints.get("max_duration_sec", 300))
    req_attach = bool(constraints.get("require_attachment", False))
    req_img_check = bool(constraints.get("require_image_check", False))

    checks: List[Dict[str, Any]] = []
    score = 0.0

    # 1. 任务交付完成度（5 分）
    s_finish = 5.0 if (trace.finished and trace.broken_links == 0) else (2.5 if trace.finished else 0.0)
    score += s_finish
    checks.append({
        "name": "任务交付与日志完整性",
        "score": s_finish,
        "max_score": 5.0,
        "status": "PASS" if s_finish == 5.0 else "FAIL",
        "detail": f"完成={trace.finished}，最终报告={len(trace.final_answer)}字，树链断链={trace.broken_links}",
    })

    # 2. 耗时效率与阻塞检测（5 分）
    if trace.total_duration_sec <= max_dur:
        s_lat = 5.0
        lat_status = "PASS"
    elif trace.total_duration_sec <= max_dur * 2:
        s_lat = 3.0
        lat_status = "WARN"
    else:
        s_lat = 1.0
        lat_status = "WARN"

    timeout_events = [e for e in trace.tool_events if e.error_type == "请求超时"]
    if timeout_events:
        s_lat = max(0.0, s_lat - 1.0)
        lat_status = "WARN"

    score += s_lat
    llm_pct = round(trace.llm_duration_sec / trace.total_duration_sec * 100, 1) if trace.total_duration_sec > 0 else 0.0
    checks.append({
        "name": "端到端耗时与超时检测",
        "score": s_lat,
        "max_score": 5.0,
        "status": lat_status,
        "detail": (
            f"总耗时 {trace.total_duration_sec}s（阈值 {int(max_dur)}s），LLM等待占比 {llm_pct}%，"
            f"最慢工具 {trace.max_tool_name}({trace.max_tool_duration_sec}s)，超时次数={len(timeout_events)}"
        ),
    })

    # 3. 工具规范与交付物自检（5 分）
    exec_errors = [e for e in trace.tool_events if e.error_type == "执行报错"]
    read_image_calls = [e for e in trace.tool_events if e.tool_name == "read_image" and e.ok]
    s_tool = 5.0
    notes: List[str] = []

    if exec_errors:
        s_tool -= min(2.0, len(exec_errors) * 1.0)
        notes.append(f"工具执行报错 {len(exec_errors)} 次")
    if req_attach and not trace.mentioned_excels:
        s_tool -= 1.5
        notes.append("报告未提及 Excel 明细附件")
    if (req_img_check or trace.mentioned_images) and not read_image_calls:
        s_tool -= 1.5
        notes.append("生成图表但未调用 read_image 视觉自检")

    s_tool = round(max(0.0, s_tool), 1)
    score += s_tool
    checks.append({
        "name": "工具规范与交付物自检",
        "score": s_tool,
        "max_score": 5.0,
        "status": "PASS" if s_tool >= 4.5 else ("WARN" if s_tool >= 3.0 else "FAIL"),
        "detail": (
            f"工具调用 {len(trace.tool_events)} 次（Python={sum(1 for e in trace.tool_events if e.tool_name=='python')}次，"
            f"read_image={len(read_image_calls)}次，附件={len(trace.mentioned_excels)}个）"
            + (f"；扣分项：{'、'.join(notes)}" if notes else "；全部合规")
        ),
    })

    # 4. 关键实体覆盖率（5 分）
    if expected_entities:
        hit = [ent for ent in expected_entities if ent in trace.final_answer]
        miss = [ent for ent in expected_entities if ent not in trace.final_answer]
        recall = len(hit) / len(expected_entities)
        s_ent = round(recall * 5.0, 1)
        ent_status = "PASS" if recall >= 0.8 else ("WARN" if recall >= 0.6 else "FAIL")
        ent_detail = f"命中 {len(hit)}/{len(expected_entities)}（{recall*100:.0f}%）" + (f"，缺失：{', '.join(miss)}" if miss else "，全部命中")
    else:
        s_ent = 5.0 if len(trace.tool_events) > 0 else 0.0
        ent_status = "PASS" if s_ent == 5.0 else "FAIL"
        ent_detail = f"边界用例无固定实体要求；实际触发工具调用 {len(trace.tool_events)} 次"

    score += s_ent
    checks.append({
        "name": "核心实体召回率",
        "score": s_ent,
        "max_score": 5.0,
        "status": ent_status,
        "detail": ent_detail,
    })

    tool_counts = Counter(e.tool_name for e in trace.tool_events)
    err_counts = Counter(e.error_type for e in trace.tool_events if not e.ok)

    return {
        "score": round(score, 1),
        "max_score": 20.0,
        "checks": checks,
        "telemetry": {
            "total_duration_sec": trace.total_duration_sec,
            "llm_duration_sec": trace.llm_duration_sec,
            "tool_duration_sec": trace.tool_duration_sec,
            "assistant_turns": trace.assistant_turns,
            "total_tool_calls": len(trace.tool_events),
            "tool_counts": dict(tool_counts),
            "error_counts": dict(err_counts),
            "denied_or_empty_count": len(trace.denied_or_empty_queries),
            "mentioned_images": trace.mentioned_images,
            "mentioned_excels": trace.mentioned_excels,
        },
    }
