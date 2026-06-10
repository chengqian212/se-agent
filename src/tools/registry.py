"""Tool注册中心 — 管理所有工具及其JSON Schema"""
import json
from .base import Tool
from .file_tools import WriteFileTool, ReadFileTool, ListDirectoryTool
from .exec_tools import RunCommandTool, RunTestsTool, PipInstallTool
from .code_tools import ParseASTTool, SearchCodeTool


class AskUserTool(Tool):
    """向用户提问"""

    @property
    def name(self): return "ask_user"

    @property
    def description(self): return "向用户提问以澄清需求。仅在信息不足时使用。"

    @property
    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": "ask_user",
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "question": {"type": "string", "description": "问题"},
                        "options": {"type": "array", "items": {"type": "string"},
                                    "description": "可选选项"}
                    },
                    "required": ["question"]
                }
            }
        }

    def execute(self, args: dict) -> str:
        question = args.get("question", "")
        options = args.get("options", [])
        if options:
            return f"[需要用户输入]\n问题: {question}\n选项: {options}"
        return f"[需要用户输入]\n问题: {question}"


class GetSpecTool(Tool):
    """读取Spec"""

    def __init__(self, spec_getter=None):
        self._spec_getter = spec_getter

    @property
    def name(self): return "get_spec"

    @property
    def description(self): return "获取当前项目的需求规格(Spec)"

    @property
    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": "get_spec",
                "description": self.description,
                "parameters": {"type": "object", "properties": {}}
            }
        }

    def execute(self, args: dict) -> str:
        if self._spec_getter:
            spec = self._spec_getter()
            return json.dumps(spec, ensure_ascii=False, indent=2)
        return "Spec不可用（尚未生成）"


class ToolRegistry:
    """工具注册中心"""

    # Phase到工具名的映射
    PHASE_TOOLS = {
        "understand": ["read_file", "ask_user", "get_spec"],
        "plan": ["list_directory", "get_spec"],
        "codegen": ["write_file", "read_file", "run_command", "parse_ast", "get_spec"],
        "testgen": ["write_file", "read_file", "parse_ast", "get_spec"],
        "sandbox": ["run_command", "run_tests", "pip_install"],
        "fix": ["read_file", "write_file", "search_code", "run_command",
                "run_tests", "parse_ast", "get_spec"],
    }

    def __init__(self, workspace: str):
        self.workspace = workspace
        self._tools: dict[str, Tool] = {}
        self._register_defaults()

    def _register_defaults(self):
        """注册默认工具"""
        self.register(WriteFileTool(self.workspace))
        self.register(ReadFileTool(self.workspace))
        self.register(ListDirectoryTool(self.workspace))
        self.register(RunCommandTool(self.workspace))
        self.register(RunTestsTool(self.workspace))
        self.register(PipInstallTool(self.workspace))
        self.register(ParseASTTool())
        self.register(SearchCodeTool(self.workspace))
        self.register(AskUserTool())
        self.register(GetSpecTool())

    def register(self, tool: Tool):
        self._tools[tool.name] = tool

    def set_spec_getter(self, getter):
        """设置Spec读取回调"""
        spec_tool = self._tools.get("get_spec")
        if spec_tool:
            spec_tool._spec_getter = getter

    def get_openai_schemas(self) -> list[dict]:
        """返回OpenAI兼容的tools参数"""
        return [t.schema for t in self._tools.values()]

    def describe(self) -> str:
        """返回工具的文本描述"""
        lines = ["可用工具:"]
        for name, tool in self._tools.items():
            lines.append(f"  - {name}: {tool.description}")
        return "\n".join(lines)

    def execute(self, name: str, args: dict) -> str:
        """执行工具调用"""
        if name not in self._tools:
            return f"Error: 未知工具 '{name}'。可用: {list(self._tools.keys())}"
        try:
            return self._tools[name].execute(args)
        except Exception as e:
            return f"Error: 工具执行异常 - {e}"

    def list_for(self, phase: str) -> list[dict]:
        """返回某个Phase需要的工具Schema"""
        names = self.PHASE_TOOLS.get(phase, list(self._tools.keys()))
        return [self._tools[n].schema for n in names if n in self._tools]

    def execute_tool_calls(self, tool_calls: list[dict]) -> list[dict]:
        """批量执行OpenAI返回的tool_calls"""
        results = []
        for tc in tool_calls:
            func_name = tc["function"]["name"]
            try:
                func_args = json.loads(tc["function"]["arguments"])
            except json.JSONDecodeError:
                func_args = {}
            output = self.execute(func_name, func_args)
            results.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": output,
            })
        return results
