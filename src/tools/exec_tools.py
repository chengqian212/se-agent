"""执行类工具 — run_command, run_tests, pip_install"""
import subprocess
import sys
import os
from .base import Tool


class RunCommandTool(Tool):
    """执行shell命令"""

    def __init__(self, workspace: str):
        self.workspace = workspace

    @property
    def name(self): return "run_command"

    @property
    def description(self):
        return "在沙箱中执行shell命令并返回stdout/stderr。支持的命令: python, pytest, pip, ls/dir"

    @property
    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": "run_command",
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string",
                                    "description": "要执行的命令"},
                        "timeout": {"type": "integer", "default": 30,
                                    "description": "超时秒数"}
                    },
                    "required": ["command"]
                }
            }
        }

    def execute(self, args: dict) -> str:
        err = self._validate_args(args, ["command"])
        if err: return err

        command = args["command"]
        timeout = args.get("timeout", 30)

        # 命令白名单检查
        allowed_prefixes = ["python", "pytest", "pip", "ls", "dir", "echo", "cat", "type"]
        cmd_lower = command.lower().strip()
        if not any(cmd_lower.startswith(p) for p in allowed_prefixes):
            return (f"Error: 命令不在白名单中。允许的命令前缀: {allowed_prefixes}\n"
                    f"如需执行 '{command.split()[0]}', 请使用对应的Tool。")

        try:
            result = subprocess.run(
                command, shell=True, capture_output=True, text=True,
                timeout=timeout, cwd=self.workspace,
                env={**os.environ, "PYTHONPATH": self.workspace}
            )
            output = result.stdout
            if result.stderr:
                output += "\n[STDERR]\n" + result.stderr
            output += f"\n[Exit Code: {result.returncode}]"
            return output
        except subprocess.TimeoutExpired:
            return f"Error: 命令超时 ({timeout}s) - {command}"
        except Exception as e:
            return f"Error: 命令执行失败 - {e}"


class RunTestsTool(Tool):
    """运行pytest测试"""

    def __init__(self, workspace: str):
        self.workspace = workspace

    @property
    def name(self): return "run_tests"

    @property
    def description(self): return "在指定目录运行pytest测试"

    @property
    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": "run_tests",
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "test_dir": {"type": "string", "default": "tests",
                                     "description": "测试目录路径"}
                    },
                    "required": []
                }
            }
        }

    def execute(self, args: dict) -> str:
        test_dir = args.get("test_dir", "tests")
        pytest_cmd = f"{sys.executable} -m pytest {test_dir} -v --tb=short 2>&1"
        try:
            result = subprocess.run(
                pytest_cmd, shell=True, capture_output=True, text=True,
                timeout=60, cwd=self.workspace
            )
            return result.stdout + "\n" + result.stderr
        except subprocess.TimeoutExpired:
            return "Error: 测试超时 (60s)"
        except Exception as e:
            return f"Error: 测试执行失败 - {e}"


class PipInstallTool(Tool):
    """安装Python包"""

    def __init__(self, workspace: str):
        self.workspace = workspace

    @property
    def name(self): return "pip_install"

    @property
    def description(self): return "安装Python依赖包"

    @property
    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": "pip_install",
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "package": {"type": "string",
                                    "description": "要安装的包名或requirements.txt路径"}
                    },
                    "required": ["package"]
                }
            }
        }

    def execute(self, args: dict) -> str:
        err = self._validate_args(args, ["package"])
        if err: return err

        package = args["package"]
        cmd = f"{sys.executable} -m pip install {package} --quiet"
        try:
            result = subprocess.run(
                cmd, shell=True, capture_output=True, text=True,
                timeout=60, cwd=self.workspace
            )
            if result.returncode == 0:
                return f"已安装: {package}"
            return f"安装失败: {result.stderr}"
        except Exception as e:
            return f"Error: 安装失败 - {e}"
