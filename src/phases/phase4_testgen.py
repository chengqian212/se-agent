"""Phase 4: 测试生成 — 双源Agent循环"""
import os, json, ast
from ..llm.client import LLMClient, Message
from ..tools.registry import ToolRegistry
from ..context import PipelineContext


TEST_GEN_PROMPT = """你是测试工程师。请为以下代码生成pytest测试。

对每个函数生成至少3类测试:
- 正常输入→预期输出
- 边界值→边界行为
- 异常输入→异常或错误响应

使用:
- pytest框架 + pytest.raises
- unittest.mock处理外部依赖
- fixture管理共享资源
- 测试函数命名: test_{函数名}_{场景}

源代码:
{source_code}

依赖接口（可import的模块）:
{dependencies}

请生成测试代码并用write_file写入测试文件。"""


class Phase4TestGen:
    """Phase 4: 测试生成Agent循环"""

    def __init__(self, llm: LLMClient, tools: ToolRegistry):
        self.llm = llm
        self.tools = tools

    def run(self, ctx: PipelineContext, workspace: str) -> dict[str, str]:
        """主入口"""
        ctx.status = "testing"
        tests = {}

        generated_files = ctx.generated_files
        spec = ctx.spec or {}

        # 源A: Spec驱动 → 行为测试
        spec_tests = self._gen_spec_tests(spec, ctx, workspace)
        tests.update(spec_tests)

        # 源B: 代码驱动 → 单元测试
        for filepath, code in generated_files.items():
            if filepath in ("requirements.txt", ".gitignore", "README.md"):
                continue
            if "__init__" in filepath:
                continue

            print(f"  [Phase 4] 生成测试: {filepath}")
            try:
                unit_tests = self._gen_unit_tests(filepath, code, ctx, workspace)
                tests.update(unit_tests)
            except Exception as e:
                print(f"  [Phase 4] ✗ {filepath}: {e}")
                ctx.record_error(str(e), "phase4")

        ctx.test_files = tests
        ctx.status = "tests_generated"
        return tests

    def _gen_spec_tests(self, spec: dict, ctx: PipelineContext,
                        workspace: str) -> dict[str, str]:
        """源A: Spec→行为测试"""
        tests = {}
        modules = spec.get("modules", [])

        for module in modules:
            apis = module.get("apis", [])
            if not apis:
                continue

            # 构建测试场景描述
            api_desc = "\n".join(
                f"  {api['method']} {api['path']} - {api.get('summary', '')}"
                for api in apis
            )
            test_prompt = f"""基于以下API定义生成pytest集成测试:

模块: {module['name']}
API:
{api_desc}

生成测试文件 tests/spec/test_{module['name']}_api.py,
使用httpx.AsyncClient测试FastAPI应用。"""

            messages = [Message(role="user", content=test_prompt)]
            response = self.llm.chat_with_tools(
                messages, self.tools.list_for("testgen"),
                temperature=0.3, max_tokens=3000
            )
            ctx.record_token_usage(response.usage, "phase4_spec")

            # 执行工具调用
            if response.tool_calls:
                tool_results = self.tools.execute_tool_calls(response.tool_calls)

            # 从工具调用中提取
            test_path = f"tests/spec/test_{module['name']}_api.py"
            full_path = os.path.join(workspace, test_path)
            if os.path.exists(full_path):
                with open(full_path, "r", encoding="utf-8") as f:
                    tests[test_path] = f.read()

        return tests

    def _gen_unit_tests(self, filepath: str, code: str,
                        ctx: PipelineContext, workspace: str) -> dict[str, str]:
        """源B: 代码→单元测试"""
        tests = {}

        # AST提取函数签名
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return tests

        functions = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                is_method = False
                for parent in ast.walk(tree):
                    if isinstance(parent, ast.ClassDef):
                        for child in ast.walk(parent):
                            if child is node:
                                is_method = True
                                break
                if not is_method:
                    args = [a.arg for a in node.args.args]
                    functions.append({"name": node.name, "args": args})

        if not functions:
            return tests

        # 提取依赖
        deps = []
        for dep_path in ctx.generated_files:
            if dep_path != filepath and dep_path.endswith(".py"):
                deps.append(dep_path.replace("/", ".").replace(".py", "").replace("src.", ""))

        prompt = TEST_GEN_PROMPT.format(
            source_code=code[:4000],
            dependencies="\n".join(deps) if deps else "无",
        )

        system_prompt = f"""需要测试的函数: {json.dumps(functions, ensure_ascii=False)}

请为这些函数生成pytest测试文件。测试文件路径: tests/test_{filepath.replace('/', '_').replace('.py', '')}.py
用write_file工具写入测试文件。"""

        messages = [
            Message(role="system", content=system_prompt),
            Message(role="user", content=prompt),
        ]
        response = self.llm.chat_with_tools(
            messages, self.tools.list_for("testgen"),
            temperature=0.3, max_tokens=3000
        )
        ctx.record_token_usage(response.usage, "phase4_unit")

        # 执行工具调用
        if response.tool_calls:
            self.tools.execute_tool_calls(response.tool_calls)

        # 检查是否写入了测试文件
        test_filename = f"tests/test_{filepath.replace('/', '_').replace('.py', '')}.py"
        full_test_path = os.path.join(workspace, test_filename)
        if os.path.exists(full_test_path):
            with open(full_test_path, "r", encoding="utf-8") as f:
                tests[test_filename] = f.read()

        return tests
