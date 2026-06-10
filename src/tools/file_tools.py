"""文件操作工具 — write_file, read_file, list_directory"""
import os
from .base import Tool


class WriteFileTool(Tool):
    """写入文件"""

    def __init__(self, workspace: str):
        self.workspace = workspace

    @property
    def name(self): return "write_file"

    @property
    def description(self):
        return "将代码内容写入指定文件。自动创建父目录。禁止使用...或TODO占位符。"

    @property
    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string",
                                 "description": "文件路径, 相对于项目根目录"},
                        "content": {"type": "string",
                                    "description": "文件的完整内容, 必须是合法代码"}
                    },
                    "required": ["path", "content"]
                }
            }
        }

    def execute(self, args: dict) -> str:
        err = self._validate_args(args, ["path", "content"])
        if err: return err

        path = args["path"]
        content = args["content"]

        # 安全检查: 路径必须在workspace内
        full_path = os.path.normpath(os.path.join(self.workspace, path))
        ws = os.path.normpath(self.workspace)
        if not full_path.startswith(ws):
            return f"Error: 路径越界 - {path}"

        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(content)

        lines = content.count("\n") + 1
        return f"已写入 {path} ({lines}行, {len(content)}字符)"


class ReadFileTool(Tool):
    """读取文件"""

    def __init__(self, workspace: str):
        self.workspace = workspace

    @property
    def name(self): return "read_file"

    @property
    def description(self): return "读取指定文件的内容"

    @property
    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string",
                                 "description": "文件路径, 相对于项目根目录"}
                    },
                    "required": ["path"]
                }
            }
        }

    def execute(self, args: dict) -> str:
        err = self._validate_args(args, ["path"])
        if err: return err

        path = args["path"]
        full_path = os.path.normpath(os.path.join(self.workspace, path))
        ws = os.path.normpath(self.workspace)
        if not full_path.startswith(ws):
            return f"Error: 路径越界 - {path}"

        if not os.path.exists(full_path):
            return f"Error: 文件不存在 - {path}"

        with open(full_path, "r", encoding="utf-8") as f:
            content = f.read()
        return content


class ListDirectoryTool(Tool):
    """列出目录"""

    def __init__(self, workspace: str):
        self.workspace = workspace

    @property
    def name(self): return "list_directory"

    @property
    def description(self): return "列出指定目录下的文件和子目录"

    @property
    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": "list_directory",
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "default": ".",
                                 "description": "目录路径, 相对于项目根目录"}
                    }
                },
                "required": []
            }
        }

    def execute(self, args: dict) -> str:
        path = args.get("path", ".")
        full_path = os.path.normpath(os.path.join(self.workspace, path))
        ws = os.path.normpath(self.workspace)
        if not full_path.startswith(ws):
            return f"Error: 路径越界 - {path}"

        if not os.path.isdir(full_path):
            return f"Error: 不是目录 - {path}"

        items = os.listdir(full_path)
        lines = [f"目录 {path}:"]
        for item in sorted(items):
            item_path = os.path.join(full_path, item)
            prefix = "[DIR]" if os.path.isdir(item_path) else "[FILE]"
            lines.append(f"  {prefix} {item}")
        return "\n".join(lines)
