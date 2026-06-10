"""OpenAI API客户端 — OpenAI SDK"""
import os
from openai import OpenAI
from .client import LLMClient, Message, LLMResponse


class OpenAIClient(LLMClient):
    """OpenAI API客户端"""

    def __init__(self, api_key: str = None, model: str = "gpt-4o",
                 base_url: str = None):
        self._api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not self._api_key:
            raise ValueError("OpenAI API Key未设置")
        self._base_url = base_url or os.environ.get("OPENAI_BASE_URL")
        self._model = model
        self._client = OpenAI(
            api_key=self._api_key,
            base_url=self._base_url,
        )

    @property
    def model_name(self) -> str:
        return self._model

    def chat(self, messages, temperature=0.3, max_tokens=8192, **kwargs):
        openai_msgs = [self._to_msg(m) for m in messages]
        response = self._client.chat.completions.create(
            model=self._model, messages=openai_msgs,
            temperature=temperature, max_tokens=max_tokens, **kwargs
        )
        return self._parse(response)

    def chat_with_tools(self, messages, tools, tool_choice="auto",
                        temperature=0.3, max_tokens=8192, **kwargs):
        openai_msgs = [self._to_msg(m) for m in messages]
        response = self._client.chat.completions.create(
            model=self._model, messages=openai_msgs, tools=tools,
            tool_choice=tool_choice, temperature=temperature,
            max_tokens=max_tokens, **kwargs
        )
        return self._parse(response)

    def _to_msg(self, msg):
        m = {"role": msg.role, "content": msg.content}
        if msg.tool_call_id: m["tool_call_id"] = msg.tool_call_id
        if msg.tool_calls: m["tool_calls"] = msg.tool_calls
        if msg.name: m["name"] = msg.name
        return m

    def _parse(self, response):
        choice = response.choices[0]
        msg = choice.message
        tool_calls = None
        if msg.tool_calls:
            tool_calls = [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name,
                              "arguments": tc.function.arguments}}
                for tc in msg.tool_calls
            ]
        return LLMResponse(
            content=msg.content, tool_calls=tool_calls,
            usage={"prompt_tokens": response.usage.prompt_tokens,
                   "completion_tokens": response.usage.completion_tokens,
                   "total_tokens": response.usage.total_tokens},
            model=response.model, finish_reason=choice.finish_reason,
        )
