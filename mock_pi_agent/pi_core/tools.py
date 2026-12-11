"""
Pi Agent 业务工具集（纯静态数据与权限配置驱动，运行时绝不动态造数）。

数据源全部来自事先生成的 data/ 目录：
- data/bond_bid_ledger.xlsx      : 一级投标与转售台账
- data/client_scale_revenue.xlsx : 客户规模与营收台账
- data/auth_rules.json           : 按用户邮箱隔离的行级权限规则
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List

import pandas as pd

from .session import PiSessionLogger


class PiToolRegistry:
    """管理并执行 client_agent 的全部业务工具、静态权限校验与沙箱落盘。"""

    def __init__(
        self,
        session: PiSessionLogger,
        data_dir: str,
        simulate_memory_timeout: bool = False,
    ) -> None:
        self.session = session
        self.data_dir = os.path.abspath(data_dir)
        self.simulate_memory_timeout = simulate_memory_timeout

        self.ledger_path = os.path.join(self.data_dir, "bond_bid_ledger.xlsx")
        self.revenue_path = os.path.join(self.data_dir, "client_scale_revenue.xlsx")
        self.auth_path = os.path.join(self.data_dir, "auth_rules.json")

        for req_file in (self.ledger_path, self.revenue_path, self.auth_path):
            if not os.path.isfile(req_file):
                raise FileNotFoundError(
                    f"缺少静态数据文件 {req_file}，请先运行 python3 generate_mock_data.py 生成数据。"
                )

        with open(self.auth_path, "r", encoding="utf-8") as f:
            auth_cfg = json.load(f)
        users_cfg = auth_cfg.get("users", {})
        default_user = auth_cfg.get("default_user", "hejiazheng@citics.com")
        self.user_auth: Dict[str, Any] = users_cfg.get(
            session.user_email, users_cfg.get(default_user, {})
        )

        self.skills_root = os.path.join(
            session.project_root, "agents", session.agent_name, "skills"
        )
        self.memory_file = os.path.join(
            session.project_root, "agents", session.agent_name, "memory", "memory_store.json"
        )

        self._ledger_df: pd.DataFrame | None = None
        self._revenue_df: pd.DataFrame | None = None
        self._handlers: Dict[str, Callable[[Dict[str, Any]], str]] = {
            "memory_search": self.tool_memory_search,
            "memory_save": self.tool_memory_save,
            "ls": self.tool_ls,
            "read": self.tool_read,
            "todowrite": self.tool_todowrite,
            "query_cus_bond_bid": self.tool_query_cus_bond_bid,
            "query_client_scale_revenue": self.tool_query_client_scale_revenue,
            "python": self.tool_python,
            "edit": self.tool_edit,
            "read_image": self.tool_read_image,
        }

    def _load_ledger(self) -> pd.DataFrame:
        if self._ledger_df is None:
            self._ledger_df = pd.read_excel(self.ledger_path)
        return self._ledger_df.copy()

    def _load_revenue(self) -> pd.DataFrame:
        if self._revenue_df is None:
            self._revenue_df = pd.read_excel(self.revenue_path)
        return self._revenue_df.copy()

    def _resolve_path(self, raw_path: str) -> str:
        if raw_path.startswith("skill://"):
            rel = raw_path[len("skill://"):].lstrip("/")
            return os.path.join(self.skills_root, rel)
        if os.path.isabs(raw_path):
            return raw_path
        return os.path.join(self.session.working_dir, raw_path)

    def execute(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        handler = self._handlers.get(tool_name)
        if not handler:
            return json.dumps({"ok": False, "error": f"Unknown tool: {tool_name}"}, ensure_ascii=False)
        try:
            return handler(arguments)
        except Exception as exc:
            return f"Error executing {tool_name}: {exc}"

    # -------------------- 1. memory_search --------------------
    def tool_memory_search(self, args: Dict[str, Any]) -> str:
        if self.simulate_memory_timeout:
            time.sleep(1.0)
            return "Error: memory embedding failed: Request timed out."
        query = str(args.get("query", ""))
        if not os.path.isfile(self.memory_file):
            return json.dumps({"ok": True, "results": [], "query": query}, ensure_ascii=False)
        with open(self.memory_file, "r", encoding="utf-8") as f:
            items = json.load(f)
        tokens = [t for t in query.replace("、", " ").replace("/", " ").split() if t]
        matched = [
            it for it in items
            if not tokens or any(tok in it.get("content", "") for tok in tokens)
        ]
        return json.dumps({"ok": True, "results": matched[:5]}, ensure_ascii=False, indent=2)

    # -------------------- 2. memory_save --------------------
    def tool_memory_save(self, args: Dict[str, Any]) -> str:
        content = str(args.get("content", ""))
        os.makedirs(os.path.dirname(self.memory_file), exist_ok=True)
        items: List[Dict[str, Any]] = []
        if os.path.isfile(self.memory_file):
            with open(self.memory_file, "r", encoding="utf-8") as f:
                items = json.load(f)
        mem_id = f"mem_{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}"
        items.append({"id": mem_id, "content": content, "timestamp": datetime.now().isoformat()})
        with open(self.memory_file, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
        return f"Memory saved (id={mem_id})."

    # -------------------- 3. ls --------------------
    def tool_ls(self, args: Dict[str, Any]) -> str:
        raw_path = args.get("path", ".")
        target = self._resolve_path(raw_path)
        if not os.path.exists(target):
            return f"Error: path not found: {raw_path}"
        entries = sorted(os.listdir(target))
        lines = [target]
        for name in entries:
            full = os.path.join(target, name)
            suffix = "/" if os.path.isdir(full) else ""
            lines.append(f"  {name}{suffix}")
        return "\n".join(lines)

    # -------------------- 4. read --------------------
    def tool_read(self, args: Dict[str, Any]) -> str:
        raw_path = args.get("filePath") or args.get("path") or ""
        target = self._resolve_path(raw_path)
        if not os.path.isfile(target):
            return f"Error: file not found: {raw_path}"
        with open(target, "r", encoding="utf-8") as f:
            file_lines = f.readlines()
        out = [f"{i:6d}: {line.rstrip()}" for i, line in enumerate(file_lines, start=1)]
        return "\n".join(out)

    # -------------------- 5. todowrite --------------------
    def tool_todowrite(self, args: Dict[str, Any]) -> str:
        todos = args.get("todos", [])
        self.session.append_todo(todos)
        done = sum(1 for t in todos if t.get("status") == "completed")
        in_prog = sum(1 for t in todos if t.get("status") == "in_progress")
        pending = sum(1 for t in todos if t.get("status") == "pending")
        return f"Todo list updated: {len(todos)} tasks — {done} done, {in_prog} in progress, {pending} pending"

    # -------------------- 6. query_cus_bond_bid --------------------
    def tool_query_cus_bond_bid(self, args: Dict[str, Any]) -> str:
        bond_code = str(args.get("bond_code", "") or "")
        bond_name = str(args.get("bond_name", "") or "")
        issuer_name = str(args.get("issuer_name", "") or "")
        bond_class = str(args.get("bond_class", "") or "")
        product_type = str(args.get("product_type", "") or "")
        beg_date = str(args.get("beg_date", "") or "")
        end_date = str(args.get("end_date", "") or "")

        # 严格按 data/auth_rules.json 做行级权限校验
        denied_codes = self.user_auth.get("denied_bond_codes", [])
        denied_issuers = self.user_auth.get("denied_issuer_keywords", [])
        denied_ptypes = self.user_auth.get("denied_product_types", [])

        if (
            (bond_code and any(dc in bond_code for dc in denied_codes))
            or (issuer_name and any(kw in issuer_name for kw in denied_issuers))
            or (product_type and product_type in denied_ptypes)
        ):
            return json.dumps({"ok": False, "code": 500, "message": "无数据权限"}, ensure_ascii=False, indent=2)

        # 纯粹从静态 Excel 表过滤查询
        df = self._load_ledger()
        if beg_date:
            df = df[df["issue_date"].astype(str) >= beg_date]
        if end_date:
            df = df[df["issue_date"].astype(str) <= end_date]
        if bond_class:
            df = df[df["bond_class"].astype(str) == bond_class]
        if bond_code:
            df = df[df["bond_code"].astype(str).str.contains(bond_code, na=False)]
        if bond_name:
            df = df[df["bond_name"].astype(str).str.contains(bond_name, na=False)]
        if issuer_name:
            df = df[df["issuer_name"].astype(str).str.contains(issuer_name, na=False)]
        if product_type:
            df = df[df["product_type"].astype(str) == product_type]

        if df.empty:
            return json.dumps({"ok": False, "code": 500, "message": "未查询到数据"}, ensure_ascii=False, indent=2)

        fname = f"查询结果-{int(time.time() * 1_000_000)}.xlsx"
        fpath = os.path.join(self.session.working_dir, fname)
        df.to_excel(fpath, index=False)

        sample_records = df.head(3).fillna("").to_dict(orient="records")
        resp = {
            "ok": True,
            "file": fpath,
            "file_name": fname,
            "summary": {
                "row_count": int(len(df)),
                "columns": list(df.columns),
                "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
                "sample_data": sample_records,
            },
        }
        return json.dumps(resp, ensure_ascii=False, indent=2)

    # -------------------- 7. query_client_scale_revenue --------------------
    def tool_query_client_scale_revenue(self, args: Dict[str, Any]) -> str:
        beg_month = str(args.get("beg_month", "2026-01") or "2026-01")
        end_month = str(args.get("end_month", "2026-11") or "2026-11")
        dimensions = args.get("dimensions", ["客户简称", "机构类型"])

        if not self.user_auth.get("allow_client_scale_revenue", False):
            resp = {
                "ok": False,
                "has_auth": False,
                "dimensions": dimensions,
                "range": {"beg_month": beg_month, "end_month": end_month},
                "message": "下属人员查询失败: 未查询到数据",
                "warnings": [],
            }
            return json.dumps(resp, ensure_ascii=False, indent=2)

        df = self._load_revenue()
        df = df[(df["月份"] >= beg_month) & (df["月份"] <= end_month)]
        client_names = str(args.get("client_names", "") or "")
        if client_names:
            names = [n.strip() for n in client_names.split(",") if n.strip()]
            df = df[df["客户简称"].isin(names)]

        if df.empty:
            return json.dumps({"ok": False, "has_auth": True, "message": "未查询到数据"}, ensure_ascii=False, indent=2)

        valid_dims = [d for d in dimensions if d in df.columns] or ["客户简称", "机构类型"]
        agg = df.groupby(valid_dims, as_index=False).agg(
            {"规模合计(亿元)": "sum", "营收合计(万元)": "sum"}
        )
        agg["规模合计(亿元)"] = agg["规模合计(亿元)"].round(2)
        agg["营收合计(万元)"] = agg["营收合计(万元)"].round(2)
        agg = agg.sort_values("规模合计(亿元)", ascending=False)

        fname = f"客户规模营收-{int(time.time() * 1_000_000)}.xlsx"
        fpath = os.path.join(self.session.working_dir, fname)
        agg.to_excel(fpath, index=False)
        return json.dumps(
            {
                "ok": True,
                "has_auth": True,
                "file": fpath,
                "file_name": fname,
                "row_count": int(len(agg)),
                "top5_preview": agg.head(5).to_dict(orient="records"),
            },
            ensure_ascii=False,
            indent=2,
        )

    # -------------------- 8. python --------------------
    def tool_python(self, args: Dict[str, Any]) -> str:
        filename = args.get("filename", "script.py")
        content = args.get("content")
        script_path = os.path.join(self.session.working_dir, filename)
        if content is not None:
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(content)
        if not os.path.isfile(script_path):
            return f"Error: script not found: {script_path}"

        proc = subprocess.run(
            [sys.executable, script_path],
            cwd=self.session.working_dir,
            capture_output=True,
            text=True,
            timeout=60,
        )
        parts = [f"Script: {script_path}", f"Exit code: {proc.returncode}"]
        if proc.stdout.strip():
            parts.append("\n--- stdout ---\n" + proc.stdout.rstrip())
        if proc.stderr.strip():
            parts.append("\n--- stderr ---\n" + proc.stderr.rstrip())
        return "\n".join(parts)

    # -------------------- 9. edit --------------------
    def tool_edit(self, args: Dict[str, Any]) -> str:
        raw_path = args.get("filePath") or args.get("path") or ""
        old_str = args.get("oldString", "")
        new_str = args.get("newString", "")
        target = self._resolve_path(raw_path)
        if not os.path.isfile(target):
            return f"Error: file not found: {target}"
        with open(target, "r", encoding="utf-8") as f:
            text = f.read()
        if old_str not in text:
            return f"Error: oldString not found in {target}"
        new_text = text.replace(old_str, new_str, 1)
        with open(target, "w", encoding="utf-8") as f:
            f.write(new_text)
        return f"Edit applied to {target}"

    # -------------------- 10. read_image --------------------
    def tool_read_image(self, args: Dict[str, Any]) -> str:
        img_name = args.get("image", "")
        target = self._resolve_path(img_name)
        if not os.path.isfile(target):
            return f"Error: image file not found: {target}"
        size_kb = os.path.getsize(target) / 1024.0
        if size_kb < 5:
            return f"是，图片文件过小（{size_kb:.1f}KB），可能为空白图表。"
        return (
            f"否，图表数据完整无乱码遮挡（文件大小 {size_kb:.1f}KB），"
            "坐标轴、数值标签与图例排布清晰可读。"
        )

    # -------------------- OpenAI Function Schemas --------------------
    @staticmethod
    def get_openai_tool_schemas() -> List[Dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "memory_search",
                    "description": "检索历史业务分析经验记忆",
                    "parameters": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "memory_save",
                    "description": "将可复用的业务分析方法沉淀到长期记忆库",
                    "parameters": {
                        "type": "object",
                        "properties": {"content": {"type": "string"}},
                        "required": ["content"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "ls",
                    "description": "列出技能目录（如 skill://一级投标分析报告）或当前工作目录文件",
                    "parameters": {
                        "type": "object",
                        "properties": {"path": {"type": "string"}},
                        "required": ["path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read",
                    "description": "读取技能文档（如 skill://一级投标分析报告/SKILL.md）或工作区文件",
                    "parameters": {
                        "type": "object",
                        "properties": {"filePath": {"type": "string"}},
                        "required": ["filePath"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "todowrite",
                    "description": "创建或更新当前分析任务的待办进度清单",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "todos": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "content": {"type": "string"},
                                        "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]},
                                        "priority": {"type": "string"},
                                    },
                                    "required": ["content", "status"],
                                },
                            }
                        },
                        "required": ["todos"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "query_cus_bond_bid",
                    "description": "查询客户一级投标与转售台账，返回落盘 Excel 路径及字段摘要",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "beg_date": {"type": "string"},
                            "end_date": {"type": "string"},
                            "bond_code": {"type": "string"},
                            "bond_name": {"type": "string"},
                            "bond_class": {"type": "string"},
                            "issuer_name": {"type": "string"},
                            "product_type": {"type": "string"},
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "query_client_scale_revenue",
                    "description": "查询客户规模与营收统计",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "beg_month": {"type": "string"},
                            "end_month": {"type": "string"},
                            "dimensions": {"type": "array", "items": {"type": "string"}},
                            "client_names": {"type": "string"},
                            "sort_by": {"type": "string"},
                            "sort_desc": {"type": "boolean"},
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "python",
                    "description": "在工作区写入并执行 Python 数据分析、绘图或导出 Excel 脚本",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "filename": {"type": "string"},
                            "content": {"type": "string"},
                        },
                        "required": ["filename"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "edit",
                    "description": "局部修改工作区已有脚本文件",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "filePath": {"type": "string"},
                            "oldString": {"type": "string"},
                            "newString": {"type": "string"},
                        },
                        "required": ["filePath", "oldString", "newString"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_image",
                    "description": "对生成的图表进行视觉质量自检（检查乱码、遮挡、空白）",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "image": {"type": "string"},
                            "prompt": {"type": "string"},
                        },
                        "required": ["image", "prompt"],
                    },
                },
            },
        ]
