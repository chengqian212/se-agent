"""DeepSeek API客户端 — OpenAI SDK兼容"""
import os
from openai import OpenAI
from .client import LLMClient, Message, LLMResponse


class DeepSeekClient(LLMClient):
    """DeepSeek API客户端

    通过OpenAI SDK调用DeepSeek API。
    文档: https://api-docs.deepseek.com/zh-cn/
    """

    DEFAULT_BASE_URL = "https://api.deepseek.com"
    DEFAULT_MODEL = "deepseek-chat"

    def __init__(self, api_key: str = None, model: str = None,
                 base_url: str = None):
        self._api_key = api_key or os.environ.get("DEEPSEEK_API_KEY")
        if not self._api_key:
            raise ValueError(
                "DeepSeek API Key未设置。请设置环境变量DEEPSEEK_API_KEY "
                "或传入api_key参数。"
            )
        self._base_url = base_url or os.environ.get(
            "DEEPSEEK_BASE_URL", self.DEFAULT_BASE_URL
        )
        self._model = model or os.environ.get(
            "DEEPSEEK_MODEL", self.DEFAULT_MODEL
        )
        self._client = OpenAI(
            api_key=self._api_key,
            base_url=self._base_url,
        )

    @property
    def model_name(self) -> str:
        return self._model

    def chat(self, messages: list[Message], temperature: float = 0.3,
             max_tokens: int = 8192, **kwargs) -> LLMResponse:
        """普通对话"""
        openai_msgs = [self._to_openai_msg(m) for m in messages]
        response = self._client.chat.completions.create(
            model=self._model,
            messages=openai_msgs,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs
        )
        return self._parse_response(response)

    def chat_with_tools(self, messages: list[Message], tools: list[dict],
                        tool_choice: str = "auto", temperature: float = 0.3,
                        max_tokens: int = 8192, **kwargs) -> LLMResponse:
        """带工具调用的对话（Function Calling）"""
        openai_msgs = [self._to_openai_msg(m) for m in messages]
        response = self._client.chat.completions.create(
            model=self._model,
            messages=openai_msgs,
            tools=tools,
            tool_choice=tool_choice,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs
        )
        return self._parse_response(response)

    def _to_openai_msg(self, msg: Message) -> dict:
        """将Message转为OpenAI格式"""
        m = {"role": msg.role, "content": msg.content}
        if msg.tool_call_id:
            m["tool_call_id"] = msg.tool_call_id
        if msg.tool_calls:
            m["tool_calls"] = msg.tool_calls
        if msg.name:
            m["name"] = msg.name
        return m

    def _parse_response(self, response) -> LLMResponse:
        """将OpenAI响应转为统一的LLMResponse"""
        choice = response.choices[0]
        msg = choice.message

        tool_calls = None
        if msg.tool_calls:
            tool_calls = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments
                    }
                }
                for tc in msg.tool_calls
            ]

        usage = {
            "prompt_tokens": response.usage.prompt_tokens,
            "completion_tokens": response.usage.completion_tokens,
            "total_tokens": response.usage.total_tokens,
        }

        return LLMResponse(
            content=msg.content,
            tool_calls=tool_calls,
            usage=usage,
            model=response.model,
            finish_reason=choice.finish_reason,
        )
