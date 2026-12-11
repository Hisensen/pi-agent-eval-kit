"""
公共 LLM 客户端加载器：自动读取 mock_pi_agent/.env 或当前环境变量中的 DeepSeek / OpenAI 兼容配置。
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

from openai import OpenAI


def load_env_candidates() -> None:
    """按优先级加载 .env（不覆盖已有环境变量）。"""
    here = os.path.dirname(os.path.abspath(__file__))
    eval_root = os.path.dirname(here)
    workspace_root = os.path.dirname(eval_root)
    candidates = [
        os.path.join(eval_root, ".env"),
        os.path.join(workspace_root, "mock_pi_agent", ".env"),
    ]
    for path in candidates:
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v


class JudgeLLMClient:
    """面向 L2 事实核查与 L3 业务打分的统一裁判模型客户端。"""

    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> None:
        load_env_candidates()
        self.model = model or os.getenv("JUDGE_MODEL") or os.getenv("OPENAI_MODEL", "deepseek-chat")
        self.api_key = api_key or os.getenv("JUDGE_API_KEY") or os.getenv("OPENAI_API_KEY", "")
        self.base_url = base_url or os.getenv("JUDGE_BASE_URL") or os.getenv("OPENAI_BASE_URL", None)

        if not self.api_key:
            raise ValueError("未检测到裁判模型 API Key（请确认 mock_pi_agent/.env 或环境变量 OPENAI_API_KEY）。")

        kwargs: Dict[str, Any] = {"api_key": self.api_key}
        if self.base_url:
            kwargs["base_url"] = self.base_url
        self.client = OpenAI(**kwargs)

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.0,
    ) -> Dict[str, Any]:
        """调用裁判模型并强制解析为 JSON 对象。"""
        messages: List[Dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                response_format={"type": "json_object"},
            )
        except Exception:
            # 兼容不支持 response_format 的私有网关
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
            )

        raw = (resp.choices[0].message.content or "").strip()
        return _extract_json_obj(raw)


def _extract_json_obj(text: str) -> Dict[str, Any]:
    """稳健提取模型返回的 JSON（容忍 markdown 代码块包裹）。"""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        return json.loads(m.group(1))
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start : end + 1])
    raise ValueError(f"无法从裁判输出中解析 JSON：{text[:300]}")
