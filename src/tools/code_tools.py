"""代码分析工具 — parse_ast, search_code"""
import ast
import os
import re
from .base import Tool


class ParseASTTool(Tool):
    """Python AST解析"""

    @property
    def name(self): return "parse_ast"

    @property
    def description(self):
        return "解析Python文件的AST, 提取类/函数/导入信息。用于获取依赖接口摘要。"

    @property
    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": "parse_ast",
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {"type": "string",
                                      "description": "Python文件路径"}
                    },
                    "required": ["file_path"]
                }
            }
        }

    def execute(self, args: dict) -> str:
        err = self._validate_args(args, ["file_path"])
        if err: return err

        file_path = args["file_path"]
        if not os.path.exists(file_path):
            return f"Error: 文件不存在 - {file_path}"

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read())

            classes = []
            functions = []
            imports = []

            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    methods = [m.name for m in node.body
                              if isinstance(m, ast.FunctionDef)]
                    classes.append({"name": node.name, "methods": methods})
                elif isinstance(node, ast.FunctionDef):
                    # 检查是否是类方法
                    is_method = False
                    for parent in ast.walk(tree):
                        if isinstance(parent, ast.ClassDef):
                            for child in ast.walk(parent):
                                if child is node:
                                    is_method = True
                                    break
                    if not is_method:
                        args_list = [a.arg for a in node.args.args]
                        functions.append({
                            "name": node.name,
                            "args": args_list
                        })
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        imports.append(f"import {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    names = ", ".join(a.name for a in node.names)
                    imports.append(f"from {node.module} import {names}")

            result = {
                "file": file_path,
                "classes": classes,
                "functions": functions,
                "imports": imports,
            }
            import json
            return json.dumps(result, ensure_ascii=False, indent=2)
        except SyntaxError as e:
            return f"Error: 语法错误 - {e}"
        except Exception as e:
            return f"Error: AST解析失败 - {e}"


class SearchCodeTool(Tool):
    """代码搜索"""

    def __init__(self, workspace: str):
        self.workspace = workspace

    @property
    def name(self): return "search_code"

    @property
    def description(self): return "在项目中搜索代码模式。支持正则表达式。"

    @property
    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": "search_code",
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string",
                                    "description": "搜索模式, 支持正则"},
                        "path": {"type": "string", "default": "src",
                                 "description": "搜索路径"}
                    },
                    "required": ["pattern"]
                }
            }
        }

    def execute(self, args: dict) -> str:
        err = self._validate_args(args, ["pattern"])
        if err: return err

        pattern = args["pattern"]
        search_path = os.path.join(self.workspace, args.get("path", "src"))

        if not os.path.isdir(search_path):
            return f"Error: 目录不存在 - {search_path}"

        results = []
        try:
            regex = re.compile(pattern, re.IGNORECASE)
        except re.error as e:
            return f"Error: 无效正则 - {e}"

        for root, dirs, files in os.walk(search_path):
            # 跳过隐藏目录和__pycache__
            dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
            for fname in files:
                if not fname.endswith(".py"):
                    continue
                fpath = os.path.join(root, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        for lineno, line in enumerate(f, 1):
                            if regex.search(line):
                                rel_path = os.path.relpath(fpath, self.workspace)
                                results.append(f"{rel_path}:{lineno}: {line.strip()}")
                except Exception:
                    continue

        if not results:
            return f"未找到匹配 '{pattern}' 的代码"
        return "\n".join(results[:50])  # 最多50条结果
