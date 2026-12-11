"""Optionaler Chat über Claude (Anthropic). Nutzt dieselben Funktionen/Tools wie Gemini.
Wird nur verwendet, wenn ANTHROPIC_API_KEY gesetzt ist und du im Chat „Nutze Claude“ gesagt hast."""
from __future__ import annotations

import base64
import json
import logging

import anthropic

log = logging.getLogger(__name__)

MAX_STEPS = 15


def claude_tools(declarations: list[dict]) -> list[dict]:
    return [{"name": d["name"], "description": d.get("description", ""),
             "input_schema": d.get("parameters") or {"type": "object", "properties": {}}} for d in declarations]


def to_messages(history: list[dict], message: str, attachments: list[dict] | None) -> list[dict]:
    msgs: list[dict] = []
    for h in history:
        role = "assistant" if h["role"] == "model" else "user"
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"][0]["text"] += "\n\n" + h["text"]
        elif not msgs and role == "assistant":
            msgs.append({"role": "user", "content": [{"type": "text", "text": "(Beginn des Chats)"}]})
            msgs.append({"role": role, "content": [{"type": "text", "text": h["text"]}]})
        else:
            msgs.append({"role": role, "content": [{"type": "text", "text": h["text"]}]})
    blocks = []
    for a in attachments or []:
        data = base64.standard_b64encode(a["data"]).decode()
        kind = "document" if a["mime"] == "application/pdf" else "image"
        blocks.append({"type": kind, "source": {"type": "base64", "media_type": a["mime"], "data": data}})
    blocks.append({"type": "text", "text": message or "(Ich habe dir eine Datei geschickt.)"})
    if msgs and msgs[-1]["role"] == "user":
        msgs[-1]["content"] = blocks[:-1] + msgs[-1]["content"] + [blocks[-1]]
    else:
        msgs.append({"role": "user", "content": blocks})
    return msgs


class Claude:
    def __init__(self, api_key: str, model: str, client: anthropic.AsyncAnthropic | None = None):
        self.model = model
        self.client = client or anthropic.AsyncAnthropic(api_key=api_key, timeout=120)

    async def chat(self, system: str, history: list[dict], message: str, attachments, tools, declarations,
                   on_tool=None) -> str:
        msgs = to_messages(history, message, attachments)
        tdefs = claude_tools(declarations)
        for _ in range(MAX_STEPS):
            resp = await self.client.beta.messages.create(
                model=self.model, max_tokens=16000, system=system, messages=msgs, tools=tdefs,
                output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            )
            if resp.stop_reason == "refusal":
                return "Dazu kann ich leider nichts sagen."
            calls = [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason != "tool_use" or not calls:
                text = "".join(b.text for b in resp.content if b.type == "text").strip()
                return text or "👍"
            msgs.append({"role": "assistant", "content": resp.content})  # unverändert zurückgeben
            results = []
            for c in calls:
                res = await tools.run(c.name, dict(c.input or {}))
                if on_tool:
                    on_tool(c.name, res)
                log.info("Claude-Tool %s -> %s", c.name, str(res)[:300])
                results.append({"type": "tool_result", "tool_use_id": c.id,
                                "content": json.dumps(res, ensure_ascii=False, default=str)[:20000],
                                "is_error": bool(isinstance(res, dict) and res.get("error"))})
            msgs.append({"role": "user", "content": results})
        from .llm import TOO_MUCH, TOO_MUCH_END
        return f"{TOO_MUCH}\n\n{TOO_MUCH_END}"
