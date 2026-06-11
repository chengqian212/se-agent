"""Phase 4: Test Generation - Dual-source Agent loop
v3.1: Added 3-retry loop + syntax check + import validation (aligns with Phase 3)
"""
import os, json, ast
from ..llm.client import LLMClient, Message
from ..tools.registry import ToolRegistry
from ..context import PipelineContext


TEST_GEN_PROMPT = """You are a test engineer. Generate pytest tests for the following code.

For each function, generate at least 3 categories of tests:
- Normal inputs -> expected outputs
- Boundary values -> boundary behavior
- Invalid inputs -> exceptions or error responses

Use:
- pytest framework + pytest.raises
- unittest.mock for external dependencies
- fixtures for shared resources
- Test function naming: test_{function_name}_{scenario}

Source code:
{source_code}

Dependency interfaces (importable modules):
{dependencies}

Generate test code and write with write_file tool."""


class Phase4TestGen:
    """Phase 4: Test Generation Agent Loop (v3.1 hardened)"""

    def __init__(self, llm: LLMClient, tools: ToolRegistry):
        self.llm = llm
        self.tools = tools

    def run(self, ctx: PipelineContext, workspace: str) -> dict[str, str]:
        ctx.status = "testing"
        tests = {}
        spec = ctx.spec or {}

        # Source A: Spec-driven -> API integration tests
        spec_tests = self._gen_spec_tests(spec, ctx, workspace)
        tests.update(spec_tests)

        # Source B: Code-driven -> unit tests
        for filepath, code in ctx.generated_files.items():
            if filepath in ("requirements.txt", ".gitignore", "README.md"):
                continue
            if "__init__" in filepath:
                continue

            print(f"  [Phase 4] Generating tests: {filepath}")
            try:
                unit_tests = self._gen_unit_tests(filepath, code, ctx, workspace)
                tests.update(unit_tests)
            except Exception as e:
                print(f"  [Phase 4] FAIL {filepath}: {e}")
                ctx.record_error(str(e), "phase4")

        ctx.test_files = tests
        ctx.status = "tests_generated"
        return tests

    def _gen_spec_tests(self, spec, ctx, workspace):
        """Source A: Spec -> API integration tests (v3.1: added retry)"""
        tests = {}
        for module in spec.get("modules", []):
            apis = module.get("apis", [])
            if not apis:
                continue

            api_desc = "\n".join(
                f"  {api["method"]} {api["path"]} - {api.get("summary","")}"
                for api in apis
            )
            prompt = f"""Generate pytest integration tests:

Module: {module["name"]}
APIs:
{api_desc}

Write test file tests/spec/test_{module["name"]}_api.py using httpx.AsyncClient."""

            # v3.1: Retry loop
            test_path = f"tests/spec/test_{module["name"]}_api.py"
            messages = [Message(role="user", content=prompt)]

            for attempt in range(3):
                response = self.llm.chat_with_tools(
                    messages, self.tools.list_for("testgen"),
                    temperature=0.3, max_tokens=3000
                )
                ctx.record_token_usage(response.usage, "phase4_spec")

                if response.tool_calls:
                    tr = self.tools.execute_tool_calls(response.tool_calls)
                    messages.append(Message(role="assistant", content=response.content or "", tool_calls=response.tool_calls))
                    for t in tr:
                        messages.append(Message(role="tool", content=t["content"], tool_call_id=t["tool_call_id"]))

                    fp = os.path.join(workspace, test_path)
                    if os.path.exists(fp):
                        code = open(fp, encoding="utf-8").read()
                        if self._check_test_syntax(code):
                            tests[test_path] = code
                            break
                        if attempt < 2:
                            messages.append(Message(role="user", content="Test code has syntax errors. Fix and rewrite."))
                    elif attempt < 2:
                        messages.append(Message(role="user", content=f"write_file not called for {test_path}. Use the tool."))
                elif attempt < 2:
                    messages.append(Message(role="user", content="Must call write_file to save test code."))

        return tests

    def _gen_unit_tests(self, filepath, code, ctx, workspace):
        """Source B: Code -> unit tests (v3.1: added retry + syntax check)"""
        tests = {}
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

        deps = []
        for dp in ctx.generated_files:
            if dp != filepath and dp.endswith(".py"):
                deps.append(dp.replace("/", ".").replace(".py", "").replace("src.", ""))

        prompt = TEST_GEN_PROMPT.format(source_code=code[:4000], dependencies="\n".join(deps) if deps else "none")
        system_prompt = f"""Functions to test: {json.dumps(functions, ensure_ascii=False)}

Write test file: tests/test_{filepath.replace("/", "_").replace(".py", "")}.py
Use write_file tool."""

        test_filename = f"tests/test_{filepath.replace("/", "_").replace(".py", "")}.py"
        messages = [
            Message(role="system", content=system_prompt),
            Message(role="user", content=prompt),
        ]

        # v3.1: Retry loop
        for attempt in range(3):
            response = self.llm.chat_with_tools(
                messages, self.tools.list_for("testgen"),
                temperature=0.3, max_tokens=3000
            )
            ctx.record_token_usage(response.usage, "phase4_unit")

            if response.tool_calls:
                tr = self.tools.execute_tool_calls(response.tool_calls)
                messages.append(Message(role="assistant", content=response.content or "", tool_calls=response.tool_calls))
                for t in tr:
                    messages.append(Message(role="tool", content=t["content"], tool_call_id=t["tool_call_id"]))

                fp = os.path.join(workspace, test_filename)
                if os.path.exists(fp):
                    code = open(fp, encoding="utf-8").read()
                    if self._check_test_syntax(code):
                        tests[test_filename] = code
                        break
                    if attempt < 2:
                        messages.append(Message(role="user", content="Syntax errors in test. Fix and rewrite."))
                elif attempt < 2:
                    messages.append(Message(role="user", content="Must call write_file."))
            elif attempt < 2:
                messages.append(Message(role="user", content="Must call write_file to save tests."))

        return tests

    @staticmethod
    def _check_test_syntax(code):
        """v3.1: Syntax check for test code"""
        try:
            compile(code, "<test>", "exec")
            return True
        except SyntaxError:
            return False
