"""
Pi 树形 Session JSONL 解析器。

核心特性：
1. 沿 parent_id 链回溯有效主分支（Active Branch），避免分支/重试历史干扰评测。
2. 拆解端到端耗时 = LLM 推理等待耗时 + 工具实际执行耗时。
3. 汇总受信任证据池（evidence_pool）与受限/空数据查询清单，供 L2 防幻觉核查使用。
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class ToolEvent:
    entry_index: int
    rel_start_sec: float
    duration_sec: float
    tool_name: str
    arguments: str
    ok: bool
    error_type: str  # "", "无数据权限", "未查询到数据", "请求超时", "执行报错"
    output: str


@dataclass
class ParsedTrace:
    trace_path: str
    session_id: str
    total_entries: int
    active_branch_len: int
    branch_count: int
    broken_links: int

    user_query: str
    final_answer: str
    finished: bool

    total_duration_sec: float
    llm_duration_sec: float
    tool_duration_sec: float
    max_tool_duration_sec: float
    max_tool_name: str
    assistant_turns: int

    tool_events: List[ToolEvent] = field(default_factory=list)
    denied_or_empty_queries: List[Dict[str, str]] = field(default_factory=list)
    evidence_pool: str = ""
    mentioned_images: List[str] = field(default_factory=list)
    mentioned_excels: List[str] = field(default_factory=list)
    todo_snapshots: int = 0


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def _classify_tool_error(content: str) -> tuple[bool, str]:
    c = content.strip()
    if '"has_auth": false' in c or "无数据权限" in c:
        return False, "无数据权限"
    if '"ok": false' in c and "未查询到数据" in c:
        return False, "未查询到数据"
    if "timed out" in c.lower() or "timeout" in c.lower():
        return False, "请求超时"
    if '"ok": false' in c or c.startswith("Error:") or "Exit code: 1" in c or "Traceback (most recent call last)" in c:
        return False, "执行报错"
    return True, ""


def parse_pi_trace(jsonl_path: str) -> ParsedTrace:
    """读取并解析一份 Pi 格式 *_entries.jsonl 轨迹文件。"""
    abs_path = os.path.abspath(jsonl_path)
    with open(abs_path, "r", encoding="utf-8") as f:
        raw_rows = [json.loads(line) for line in f if line.strip()]

    if not raw_rows:
        raise ValueError(f"空 Trace 文件：{abs_path}")

    session_header = raw_rows[0] if raw_rows[0].get("type") == "session" else {}
    session_id = session_header.get("id") or os.path.basename(abs_path).replace("_entries.jsonl", "")

    # 构建树节点索引并检测分支与断链
    by_id: Dict[str, Dict[str, Any]] = {}
    children_map: Dict[Optional[str], List[str]] = {}
    for idx, row in enumerate(raw_rows):
        row["_idx"] = idx
        if "id" in row:
            by_id[row["id"]] = row
        if row.get("type") != "session":
            pid = row.get("parent_id")
            children_map.setdefault(pid, []).append(row.get("id", f"idx_{idx}"))

    branch_count = sum(1 for pid, kids in children_map.items() if pid is not None and len(kids) > 1)
    broken_links = sum(
        1 for row in raw_rows[2:]
        if row.get("type") != "session" and row.get("parent_id") is not None and row.get("parent_id") not in by_id
    )

    # 沿 parent_id 从最末节点回溯有效主分支
    leaf = raw_rows[-1]
    chain: List[Dict[str, Any]] = []
    visited = set()
    cur: Optional[Dict[str, Any]] = leaf
    while cur is not None and cur.get("type") != "session":
        cid = cur.get("id")
        if cid in visited:
            break
        visited.add(cid)
        chain.append(cur)
        pid = cur.get("parent_id")
        cur = by_id.get(pid) if pid else None
    chain.reverse()
    if not chain:
        chain = [r for r in raw_rows if r.get("type") != "session"]

    t0 = _parse_iso(raw_rows[0]["timestamp"])
    t_end = _parse_iso(chain[-1]["timestamp"])
    total_duration = round(max(0.0, (t_end - t0).total_seconds()), 2)

    user_query = ""
    final_answer = ""
    finished = False
    assistant_turns = 0
    todo_snapshots = 0

    pending_calls: Dict[str, tuple[str, str, datetime, float]] = {}
    tool_events: List[ToolEvent] = []
    denied_or_empty: List[Dict[str, str]] = []
    evidence_chunks: List[str] = []

    # 估算每个 assistant 轮次的思考等待时间
    prev_ts = t0
    llm_duration = 0.0
    tool_wall_duration = 0.0
    in_tool_batch = False
    batch_start_ts: Optional[datetime] = None

    for row in chain:
        tp = row.get("type")
        cur_ts = _parse_iso(row["timestamp"])

        if tp == "todo":
            todo_snapshots += 1
            continue
        if tp != "message":
            continue

        msg = row.get("message", {})
        role = msg.get("role")

        if role == "user":
            if not user_query:
                user_query = str(msg.get("content", ""))
            prev_ts = cur_ts
            in_tool_batch = False

        elif role == "assistant":
            assistant_turns += 1
            if in_tool_batch and batch_start_ts is not None:
                tool_wall_duration += max(0.0, (prev_ts - batch_start_ts).total_seconds())
                in_tool_batch = False

            llm_duration += max(0.0, (cur_ts - prev_ts).total_seconds())
            tcs = msg.get("tool_calls") or []
            if tcs:
                in_tool_batch = True
                batch_start_ts = cur_ts
                rel_start = round((cur_ts - t0).total_seconds(), 2)
                for tc in tcs:
                    fn = tc.get("function", {})
                    pending_calls[tc["id"]] = (
                        fn.get("name", "unknown"),
                        str(fn.get("arguments", "")),
                        cur_ts,
                        rel_start,
                    )
            else:
                final_answer = str(msg.get("content", ""))
                finished = bool(final_answer.strip())
            prev_ts = cur_ts

        elif role == "tool":
            tcid = msg.get("tool_call_id", "")
            out_str = str(msg.get("content", ""))
            ok, err_type = _classify_tool_error(out_str)
            fn_name, args_str, call_ts, rel_start = pending_calls.get(
                tcid, ("unknown", "", prev_ts, round((cur_ts - t0).total_seconds(), 2))
            )
            dur = round(max(0.0, (cur_ts - call_ts).total_seconds()), 2)

            tool_events.append(
                ToolEvent(
                    entry_index=row["_idx"],
                    rel_start_sec=rel_start,
                    duration_sec=dur,
                    tool_name=fn_name,
                    arguments=args_str,
                    ok=ok,
                    error_type=err_type,
                    output=out_str,
                )
            )

            if err_type in ("无数据权限", "未查询到数据"):
                denied_or_empty.append({
                    "tool": fn_name,
                    "args": args_str[:200],
                    "error_type": err_type,
                })

            # 收集关键受信任证据（重点保留 python 计算输出、查数摘要、read_image 结果）
            if ok and fn_name in ("python", "query_cus_bond_bid", "query_client_scale_revenue", "read_image"):
                snippet = out_str if len(out_str) <= 2600 else out_str[:2600] + "\n...[truncated]"
                evidence_chunks.append(f"[{fn_name} @ +{rel_start}s | args={args_str[:120]}]\n{snippet}")
            elif not ok:
                evidence_chunks.append(f"[{fn_name} FAILED ({err_type}) @ +{rel_start}s | args={args_str[:120]}]\n{out_str[:300]}")

            prev_ts = cur_ts

    if in_tool_batch and batch_start_ts is not None:
        tool_wall_duration += max(0.0, (prev_ts - batch_start_ts).total_seconds())

    max_tool = max(tool_events, key=lambda e: e.duration_sec, default=None)
    mentioned_images = sorted(set(re.findall(r"[\w\u4e00-\u9fff\-]+\.(?:png|jpg|jpeg)", final_answer)))
    mentioned_excels = sorted(set(re.findall(r"[\w\u4e00-\u9fff\-]+\.xlsx", final_answer)))

    # 控制证据池总长在安全上下文窗口内（保留最新的关键计算输出优先）
    evidence_text = "\n\n---\n\n".join(evidence_chunks)
    if len(evidence_text) > 18000:
        evidence_text = evidence_text[-18000:]

    return ParsedTrace(
        trace_path=abs_path,
        session_id=session_id,
        total_entries=len(raw_rows),
        active_branch_len=len(chain),
        branch_count=branch_count,
        broken_links=broken_links,
        user_query=user_query,
        final_answer=final_answer,
        finished=finished,
        total_duration_sec=total_duration,
        llm_duration_sec=round(llm_duration, 2),
        tool_duration_sec=round(tool_wall_duration, 2),
        max_tool_duration_sec=max_tool.duration_sec if max_tool else 0.0,
        max_tool_name=max_tool.tool_name if max_tool else "",
        assistant_turns=assistant_turns,
        tool_events=tool_events,
        denied_or_empty_queries=denied_or_empty,
        evidence_pool=evidence_text,
        mentioned_images=mentioned_images,
        mentioned_excels=mentioned_excels,
        todo_snapshots=todo_snapshots,
    )
