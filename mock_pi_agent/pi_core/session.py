"""
严格遵循 pi-coding-agent 的树形 Session JSONL 记录器。

日志格式对齐真实样本 20261207134801-564a1923_entries.jsonl：
- Entry 0: type="session" (id, timestamp, cwd, parent_session, type, version)
- Message: type="message" (id, parent_id, timestamp, type, message={role, content/tool_calls/tool_call_id})
- Todo:    type="todo"    (id, parent_id, timestamp, type, todos)
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_entry_id() -> str:
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    return f"{ts}-{uuid.uuid4().hex[:8]}"


class PiSessionLogger:
    """Pi 架构树形会话状态管理器与 JSONL 持久化记录器。"""

    def __init__(
        self,
        project_root: str,
        user_email: str = "hejiazheng@citics.com",
        agent_name: str = "client_agent",
        session_id: Optional[str] = None,
        parent_session: Optional[str] = None,
    ) -> None:
        self.project_root = os.path.abspath(project_root)
        self.user_email = user_email
        self.agent_name = agent_name
        self.session_id = session_id or _make_entry_id()
        self.parent_session = parent_session

        self.sessions_root = os.path.join(
            self.project_root, "agents", agent_name, "users", user_email, "sessions"
        )
        self.session_dir = os.path.join(self.sessions_root, self.session_id)
        self.working_dir = os.path.join(self.session_dir, "working")
        os.makedirs(self.working_dir, exist_ok=True)

        # 同时把 entries.jsonl 放在 sessions 根目录，与样本命名 <session_id>_entries.jsonl 完全一致
        self.jsonl_path = os.path.join(self.sessions_root, f"{self.session_id}_entries.jsonl")
        self.last_entry_id: Optional[str] = None
        self.entries: List[Dict[str, Any]] = []

        self._write_session_header()

    def _append_raw(self, obj: Dict[str, Any]) -> Dict[str, Any]:
        self.entries.append(obj)
        with open(self.jsonl_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        return obj

    def _write_session_header(self) -> None:
        header = {
            "id": self.session_id,
            "timestamp": _utc_now_iso(),
            "cwd": self.project_root,
            "parent_session": self.parent_session,
            "type": "session",
            "version": 1,
        }
        self._append_raw(header)
        # 与真实样本一致：首条 user message 的 parent_id 为 null
        self.last_entry_id = None

    def append_message(
        self,
        role: str,
        content: Optional[str] = None,
        tool_calls: Optional[List[Dict[str, Any]]] = None,
        tool_call_id: Optional[str] = None,
        parent_id: Optional[str] = None,
    ) -> str:
        msg: Dict[str, Any] = {"role": role}
        if content is not None:
            msg["content"] = content
        if tool_calls is not None:
            msg["tool_calls"] = tool_calls
        if tool_call_id is not None:
            msg["tool_call_id"] = tool_call_id

        eid = _make_entry_id()
        pid = self.last_entry_id if parent_id is None else parent_id
        entry = {
            "type": "message",
            "message": msg,
            "id": eid,
            "parent_id": pid,
            "timestamp": _utc_now_iso(),
        }
        self._append_raw(entry)
        self.last_entry_id = eid
        return eid

    def append_todo(self, todos: List[Dict[str, Any]]) -> str:
        eid = _make_entry_id()
        entry = {
            "type": "todo",
            "todos": todos,
            "id": eid,
            "parent_id": self.last_entry_id,
            "timestamp": _utc_now_iso(),
        }
        self._append_raw(entry)
        self.last_entry_id = eid
        return eid

    def get_openai_messages(self) -> List[Dict[str, Any]]:
        """沿主链提取 OpenAI 兼容格式的对话历史（供 LLM 模式使用）。"""
        msgs = []
        for e in self.entries:
            if e.get("type") == "message":
                msgs.append(e["message"])
        return msgs
