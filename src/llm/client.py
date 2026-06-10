"""LLM统一调用接口 - 模型无关的抽象层"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Message:
    """统一消息格式"""
    role: str
    content: str
    tool_call_id: Optional[str] = None
    tool_calls: Optional[list[dict]] = None
    name: Optional[str] = None


@dataclass
class LLMResponse:
    """统一LLM响应格式"""
    content: Optional[str] = None
    tool_calls: Optional[list[dict]] = None
    usage: dict = field(default_factory=dict)
    model: str = ""
    finish_reason: str = ""


class LLMClient(ABC):
    """模型无关的LLM调用接口"""

    @abstractmethod
    def chat(self, messages: list[Message], temperature: float = 0.3,
             max_tokens: int = 8192, **kwargs) -> LLMResponse:
        """普通对话"""
        ...

    @abstractmethod
    def chat_with_tools(self, messages: list[Message], tools: list[dict],
                        tool_choice: str = "auto", temperature: float = 0.3,
                        max_tokens: int = 8192, **kwargs) -> LLMResponse:
        """带工具调用的对话"""
        ...

    @property
    @abstractmethod
    def model_name(self) -> str:
        """当前模型名"""
        ...
