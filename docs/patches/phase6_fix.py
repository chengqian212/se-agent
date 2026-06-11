"""Phase 6: Fix Loop - Agent autonomous decision + inner retry
v3.1: Added inner 3-retry loop per fix attempt + syntax check + line-level error extraction
"""
import os, json, shutil, uuid, time, re
from ..llm.client import LLMClient, Message
from ..tools.registry import ToolRegistry
from ..context import PipelineContext
from .phase5_sandbox import Phase5Sandbox, ExecutionResult


FIX_PROMPT = """You are a debugging expert. Fix the following error.

File: {file_path}
Error type: {error_type}
Error details:
{error_message}

Current code:
```python
{code}
```

Related context:
{context}

Requirements:
1. Briefly analyze the failure cause
2. Write the FIXED complete file using write_file
3. Only change the broken parts, do NOT rewrite the entire file
"""


class Phase6Fix:
    """Phase 6: Fix Loop Agent (v3.1: inner retry + syntax check + line extraction)"""

    def __init__(self, llm: LLMClient, tools: ToolRegistry, max_rounds: int = 3):
        self.llm = llm
        self.tools = tools
        self.max_rounds = max_rounds
        self.sandbox = Phase5Sandbox()

    def run(self, ctx: PipelineContext, project_dir: str) -> dict:
        ctx.status = "fixing"
        best_pass_rate = 0

        for round_idx in range(1, self.max_rounds + 1):
            ctx.fix_round = round_idx
            print(f"  [Phase 6] Fix round {round_idx}/{self.max_rounds}")

            sid = self._save_snapshot(project_dir)
            ctx.snapshots.append(sid)

            result = self.sandbox.execute(project_dir)
            ctx.execution_results.append(result)

            if result.all_passed:
                print(f"  [Phase 6] All passed!")
                ctx.status = "fixed"
                return {"status": "success", "rounds": round_idx, "result": result}

            pass_rate = result.pass_rate
            if pass_rate > best_pass_rate:
                best_pass_rate = pass_rate

            print(f"  [Phase 6] Pass rate: {pass_rate:.1%} ({result.passed}/{result.total_tests})")
            if result.failures:
                print(f"  [Phase 6] Failures: {result.failures[:3]}")

            failures = self._classify_failures(result)
            if not failures:
                print(f"  [Phase 6] Cannot parse failures")
                break

            priorities = self._prioritize(failures)
            any_fixed = False

            for failure in priorities:
                success = self._attempt_fix(failure, ctx, project_dir)
                if success:
                    any_fixed = True

            if not any_fixed:
                print(f"  [Phase 6] No progress this round, stopping")
                break

            new_result = self.sandbox.execute(project_dir)
            new_rate = new_result.pass_rate
            if new_rate < best_pass_rate - 0.1:
                print(f"  [Phase 6] Degraded ({new_rate:.1%} < {best_pass_rate:.1%}), rolling back")
                self._restore_snapshot(project_dir, sid)
                break

        ctx.status = "fix_exhausted"
        return {"status": "partial", "rounds": round_idx, "best_pass_rate": best_pass_rate}

    def _classify_failures(self, result: ExecutionResult) -> list[dict]:
        failures = []
        for line in result.failures:
            category = "other"
            if "SyntaxError" in line or "IndentationError" in line:
                category = "syntax"
            elif "ImportError" in line or "ModuleNotFoundError" in line:
                category = "import"
            elif "AttributeError" in line:
                category = "attribute"
            elif "TypeError" in line:
                category = "type"
            elif "AssertionError" in line:
                category = "assertion"

            # v3.1: Extract line number
            lineno = None
            lm = re.search(r":(\d+)", line)
            if lm:
                lineno = int(lm.group(1))

            failures.append({"raw": line, "category": category, "lineno": lineno})
        return failures

    def _prioritize(self, failures):
        order = {"syntax": 0, "import": 1, "type": 2, "attribute": 2, "assertion": 3, "other": 4}
        return sorted(failures, key=lambda f: order.get(f["category"], 5))

    def _attempt_fix(self, failure: dict, ctx: PipelineContext, project_dir: str) -> bool:
        """v3.1: Attempt fix with inner 3-retry loop + syntax check"""
        line_text = failure["raw"]

        # Extract file path from pytest output
        file_path = "src/main.py"
        fm = re.search(r"(src/\S+\.py)", line_text)
        if fm:
            file_path = fm.group(1)

        full_path = os.path.join(project_dir, file_path)
        if not os.path.exists(full_path):
            return False

        code = open(full_path, encoding="utf-8").read()

        # v3.1: Include line number in prompt
        lineno_hint = ""
        if failure.get("lineno"):
            lines_list = code.split("\n")
            ln = failure["lineno"]
            if ln <= len(lines_list):
                start = max(0, ln - 3)
                end = min(len(lines_list), ln + 2)
                context_lines = "\n".join(f"L{i+1}: {l}" for i, l in enumerate(lines_list[start:end], start))
                lineno_hint = f"\nError near line {ln}:\n{context_lines}"

        prompt = FIX_PROMPT.format(
            file_path=file_path,
            error_type=failure["category"],
            error_message=line_text[:500] + lineno_hint,
            code=code[:3000],
            context=json.dumps(ctx.spec, ensure_ascii=False)[:1000] if ctx.spec else "none",
        )

        messages = [
            Message(role="system", content="You are a debugging expert. Use write_file to output fixed code."),
            Message(role="user", content=prompt),
        ]

        # v3.1: Inner retry loop
        for attempt in range(3):
            response = self.llm.chat_with_tools(
                messages, self.tools.list_for("fix"),
                temperature=0.2, max_tokens=4000
            )
            ctx.record_token_usage(response.usage, "phase6")

            if response.tool_calls:
                tr = self.tools.execute_tool_calls(response.tool_calls)
                messages.append(Message(role="assistant", content=response.content or "", tool_calls=response.tool_calls))
                for t in tr:
                    messages.append(Message(role="tool", content=t["content"], tool_call_id=t["tool_call_id"]))

                if os.path.exists(full_path):
                    new_code = open(full_path, encoding="utf-8").read()
                    if self._check_fix_syntax(new_code):
                        return True
                    if attempt < 2:
                        messages.append(Message(role="user", content="Fixed code still has syntax errors. Try again with write_file."))
                elif attempt < 2:
                    messages.append(Message(role="user", content="write_file not called. Use write_file tool."))
            elif attempt < 2:
                messages.append(Message(role="user", content="Must call write_file to save fixed code."))

        return os.path.exists(full_path)

    @staticmethod
    def _check_fix_syntax(code):
        """v3.1: Syntax check for fixed code"""
        try:
            compile(code, "<fix>", "exec")
            return True
        except SyntaxError:
            return False

    def _save_snapshot(self, project_dir):
        sid = uuid.uuid4().hex[:8]
        sd = os.path.join(project_dir, ".snapshots", sid)
        os.makedirs(sd, exist_ok=True)
        src = os.path.join(project_dir, "src")
        if os.path.exists(src):
            shutil.copytree(src, os.path.join(sd, "src"))
        return sid

    def _restore_snapshot(self, project_dir, sid):
        sd = os.path.join(project_dir, ".snapshots", sid)
        if not os.path.exists(sd):
            return
        src = os.path.join(project_dir, "src")
        if os.path.exists(src):
            shutil.rmtree(src)
        shutil.copytree(os.path.join(sd, "src"), src)
