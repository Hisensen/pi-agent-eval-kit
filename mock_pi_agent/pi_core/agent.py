"""
纯粹的 LLM 驱动 Pi Coding Agent 主循环。

支持任意 OpenAI 兼容接口（OpenAI / DeepSeek / Qwen / 内部私有网关），
由大模型自主规划、多轮调用 PiToolRegistry 中的 10 个工具，
并将完整树形轨迹实时落盘为标准 Pi 格式的 <session_id>_entries.jsonl。
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, Optional

from openai import OpenAI

from .session import PiSessionLogger
from .tools import PiToolRegistry

SYSTEM_PROMPT = """你是中信证券固定收益销售团队的业务分析 Agent（client_agent，基于 pi-coding-agent 架构）。
你的核心职责是：接收业务人员的债券处置、一级投标分析或客户推荐需求，自主调用工具查数、用 Python 精准计算并输出结构化分析报告。

工作规范：
1. 接到任务后，先调用 memory_search 检索历史经验，并调用 ls/read 查看 skill://一级投标分析报告/SKILL.md 规范。
2. 用 todowrite 规划任务步骤，并在完成后更新状态。
3. 严禁心算或编造任何数字！所有统计、打分、稳健性检验、净价测算、图表（.png）和明细表（.xlsx）必须在 python 工具中完成。
4. 若 query_cus_bond_bid 或 query_client_scale_revenue 返回「无数据权限」或「未查询到数据」，必须在报告开篇的「数据口径」表格中如实披露，并合理降级到同类可比债券池（如 bond_class="中票"）做客户匹配。
5. 生成图片后必须调用 read_image 做视觉自检。
6. 分析完成后调用 memory_save 沉淀可复用方法，最后输出结构清晰的 Markdown 报告。
"""


class PiAgent:
    """纯 LLM 驱动的 Pi 架构证券业务 Agent。"""

    def __init__(
        self,
        session: PiSessionLogger,
        tools: PiToolRegistry,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        max_turns: int = 25,
        temperature: float = 0.2,
        system_prompt: Optional[str] = None,
        verbose: bool = True,
    ) -> None:
        self.session = session
        self.tools = tools
        self.model = model or os.getenv("OPENAI_MODEL", "deepseek-chat")
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL", None)
        self.max_turns = max_turns
        self.temperature = temperature
        self.system_prompt = system_prompt or SYSTEM_PROMPT
        self.verbose = verbose

        if not self.api_key:
            raise ValueError(
                "未检测到 OPENAI_API_KEY。请在 mock_pi_agent/.env 中配置，或通过环境变量 / --api-key 传入。"
            )

        client_kwargs: Dict[str, Any] = {"api_key": self.api_key}
        if self.base_url:
            client_kwargs["base_url"] = self.base_url
        self.client = OpenAI(**client_kwargs)

    def run(self, user_query: str) -> str:
        self.session.append_message(role="user", content=user_query)
        tool_schemas = self.tools.get_openai_tool_schemas()

        for turn in range(1, self.max_turns + 1):
            t0 = time.time()
            messages = [{"role": "system", "content": self.system_prompt}] + self.session.get_openai_messages()

            resp = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tool_schemas,
                tool_choice="auto",
                temperature=self.temperature,
            )
            msg = resp.choices[0].message
            dt_llm = time.time() - t0

            if msg.tool_calls:
                tc_serialized = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in msg.tool_calls
                ]
                self.session.append_message(
                    role="assistant",
                    content=msg.content if msg.content else None,
                    tool_calls=tc_serialized,
                )

                for tc in msg.tool_calls:
                    fn_name = tc.function.name
                    try:
                        parsed_args = json.loads(tc.function.arguments or "{}")
                    except json.JSONDecodeError:
                        parsed_args = {}

                    t_tool = time.time()
                    res = self.tools.execute(fn_name, parsed_args)
                    dt_tool = time.time() - t_tool
                    self.session.append_message(role="tool", content=res, tool_call_id=tc.id)

                    if self.verbose:
                        preview = res.replace("\n", " ")[:90]
                        print(f"[Turn {turn:02d}] LLM={dt_llm:.1f}s | Tool={fn_name} ({dt_tool:.2f}s) -> {preview}")
            else:
                final_text = msg.content or ""
                self.session.append_message(role="assistant", content=final_text)
                if self.verbose:
                    print(f"[Turn {turn:02d}] LLM={dt_llm:.1f}s | 输出最终报告 ({len(final_text)} 字符)")
                return final_text

        fallback = f"已达到最大工具调用轮次上限（{self.max_turns} 轮），任务提前终止。"
        self.session.append_message(role="assistant", content=fallback)
        return fallback
