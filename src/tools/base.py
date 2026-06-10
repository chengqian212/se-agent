"""Tool基类定义"""
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ToolResult:
    """工具执行结果"""
    success: bool
    output: str
    error: str = ""


class Tool(ABC):
    """工具基类

    每个工具必须提供:
    - name: 工具名（唯一标识）
    - description: 工具描述（给LLM看的）
    - schema: OpenAI Function Calling JSON Schema
    - execute(args): 执行工具逻辑
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """工具名"""
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """工具描述"""
        ...

    @property
    @abstractmethod
    def schema(self) -> dict:
        """OpenAI Function Calling JSON Schema"""
        ...

    @abstractmethod
    def execute(self, args: dict) -> str:
        """执行工具, 返回字符串结果"""
        ...

    def _validate_args(self, args: dict, required: list[str]) -> str:
        """校验必填参数"""
        missing = [r for r in required if r not in args]
        if missing:
            return f"Error: 缺少必填参数: {missing}"
        return ""
