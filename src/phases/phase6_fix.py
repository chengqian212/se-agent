"""Phase 6: 修正循环 — Agent自主决策"""
import os, json, shutil, uuid, time
from ..llm.client import LLMClient, Message
from ..tools.registry import ToolRegistry
from ..context import PipelineContext
from .phase5_sandbox import Phase5Sandbox, ExecutionResult


FIX_PROMPT = """你是调试专家。请修复以下错误。

文件: {file_path}
错误类型: {error_type}
错误信息:
{error_message}

当前代码:
```python
{code}
```

相关上下文:
{context}

要求:
1. 简要分析失败原因
2. 用write_file写入修复后的完整文件
3. 尽量只改出错部分，不要重写整个文件
"""


class Phase6Fix:
    """Phase 6: 修正循环Agent"""

    def __init__(self, llm: LLMClient, tools: ToolRegistry,
                 max_rounds: int = 3):
        self.llm = llm
        self.tools = tools
        self.max_rounds = max_rounds
        self.sandbox = Phase5Sandbox()

    def run(self, ctx: PipelineContext, project_dir: str) -> dict:
        """主入口"""
        ctx.status = "fixing"
        best_pass_rate = 0
        best_result = None

        for round_idx in range(1, self.max_rounds + 1):
            ctx.fix_round = round_idx
            print(f"  [Phase 6] 修正轮次 {round_idx}/{self.max_rounds}")

            # 保存快照
            sid = self._save_snapshot(project_dir)
            ctx.snapshots.append(sid)

            # 执行测试
            result = self.sandbox.execute(project_dir)
            ctx.execution_results.append(result)

            if result.all_passed:
                print(f"  [Phase 6] ✓ 全部通过!")
                ctx.status = "fixed"
                return {"status": "success", "rounds": round_idx,
                        "result": result}

            pass_rate = result.pass_rate
            if pass_rate > best_pass_rate:
                best_pass_rate = pass_rate
                best_result = result

            print(f"  [Phase 6] 通过率: {pass_rate:.1%} ({result.passed}/{result.total_tests})")
            if result.failures:
                print(f"  [Phase 6] 失败: {result.failures[:3]}")

            # Agent分析失败
            failures = self._classify_failures(result)
            if not failures:
                print(f"  [Phase 6] 无法解析失败信息")
                break

            # 优先级排序
            priorities = self._prioritize(failures)
            any_fixed = False

            for failure in priorities:
                if failure["category"] in ("syntax", "import"):
                    success = self._fix_simple(failure, ctx, project_dir)
                elif failure["category"] in ("type", "attribute"):
                    success = self._fix_medium(failure, ctx, project_dir)
                else:
                    success = self._fix_logic(failure, ctx, project_dir)

                if success:
                    any_fixed = True

            if not any_fixed:
                print(f"  [Phase 6] 本轮无修复进展，终止")
                break

            # 检查是否更差
            new_result = self.sandbox.execute(project_dir)
            new_rate = new_result.pass_rate
            if new_rate < best_pass_rate - 0.1:
                print(f"  [Phase 6] 修复后更差({new_rate:.1%} < {best_pass_rate:.1%})，回退")
                self._restore_snapshot(project_dir, sid)
                break

        ctx.status = "fix_exhausted"
        return {"status": "partial", "rounds": round_idx,
                "best_pass_rate": best_pass_rate, "result": best_result}

    def _classify_failures(self, result: ExecutionResult) -> list[dict]:
        """分类失败"""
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

            failures.append({"raw": line, "category": category})
        return failures

    def _prioritize(self, failures: list[dict]) -> list[dict]:
        """优先级排序: syntax > import > type/attribute > assertion > other"""
        order = {"syntax": 0, "import": 1, "type": 2, "attribute": 2,
                 "assertion": 3, "other": 4}
        return sorted(failures, key=lambda f: order.get(f["category"], 5))

    def _fix_simple(self, failure: dict, ctx: PipelineContext,
                    project_dir: str) -> bool:
        """修复简单错误"""
        return self._attempt_fix(failure, ctx, project_dir)

    def _fix_medium(self, failure: dict, ctx: PipelineContext,
                    project_dir: str) -> bool:
        """修复中等错误"""
        return self._attempt_fix(failure, ctx, project_dir)

    def _fix_logic(self, failure: dict, ctx: PipelineContext,
                   project_dir: str) -> bool:
        """修复逻辑错误"""
        return self._attempt_fix(failure, ctx, project_dir)

    def _attempt_fix(self, failure: dict, ctx: PipelineContext,
                     project_dir: str) -> bool:
        """尝试修复"""
        # 提取文件路径（从pytest输出）
        line_text = failure["raw"]
        file_path = "src/main.py"  # 默认

        # 尝试从pytest输出中提取文件路径
        import re
        file_match = re.search(r'(src/\S+\.py)', line_text)
        if file_match:
            file_path = file_match.group(1)

        full_path = os.path.join(project_dir, file_path)
        if not os.path.exists(full_path):
            return False

        with open(full_path, "r", encoding="utf-8") as f:
            code = f.read()

        prompt = FIX_PROMPT.format(
            file_path=file_path,
            error_type=failure["category"],
            error_message=line_text[:500],
            code=code[:3000],
            context=json.dumps(ctx.spec, ensure_ascii=False)[:1000] if ctx.spec else "无",
        )

        messages = [
            Message(role="system", content="你是调试专家。使用write_file写入修复后的代码。"),
            Message(role="user", content=prompt),
        ]

        response = self.llm.chat_with_tools(
            messages, self.tools.list_for("fix"),
            temperature=0.2, max_tokens=4000
        )
        ctx.record_token_usage(response.usage, "phase6")

        # 执行工具调用（write_file等）
        if response.tool_calls:
            self.tools.execute_tool_calls(response.tool_calls)

        # 检查修复结果
        return os.path.exists(full_path)

    def _save_snapshot(self, project_dir: str) -> str:
        sid = uuid.uuid4().hex[:8]
        snapshot_dir = os.path.join(project_dir, ".snapshots", sid)
        os.makedirs(snapshot_dir, exist_ok=True)

        src = os.path.join(project_dir, "src")
        if os.path.exists(src):
            shutil.copytree(src, os.path.join(snapshot_dir, "src"))

        return sid

    def _restore_snapshot(self, project_dir: str, sid: str):
        snapshot_dir = os.path.join(project_dir, ".snapshots", sid)
        if not os.path.exists(snapshot_dir):
            return

        src = os.path.join(project_dir, "src")
        if os.path.exists(src):
            shutil.rmtree(src)
        shutil.copytree(os.path.join(snapshot_dir, "src"), src)
