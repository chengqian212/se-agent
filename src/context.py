"""上下文管理与Token预算控制"""
from dataclasses import dataclass, field
from typing import Optional
import json


@dataclass
class PipelineContext:
    """Pipeline上下文 — 各Phase间的共享工作空间

    这是Agent间的通信介质。Agent不直接通信，通过PipelineContext共享状态。
    """
    task_id: str
    original_input: str

    # Phase 1产出
    spec: Optional[dict] = None

    # Phase 2产出
    file_plans: list = field(default_factory=list)

    # Phase 3产出
    generated_files: dict[str, str] = field(default_factory=dict)
    interfaces: dict[str, dict] = field(default_factory=dict)

    # Phase 4产出
    test_files: dict[str, str] = field(default_factory=dict)

    # Phase 5产出
    execution_results: list = field(default_factory=list)

    # Phase 6状态
    fix_round: int = 0
    fix_history: list = field(default_factory=list)
    snapshots: list = field(default_factory=list)

    # 元数据
    token_usage: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    status: str = "pending"
    start_time: float = 0.0

    def record_token_usage(self, usage: dict, phase: str = ""):
        """记录Token消耗"""
        self.token_usage.append({
            **usage,
            "phase": phase,
        })

    def record_error(self, error: str, phase: str = ""):
        """记录错误"""
        self.errors.append({
            "message": error,
            "phase": phase,
        })

    def total_tokens(self) -> int:
        """总Token消耗"""
        return sum(t.get("total_tokens", 0) for t in self.token_usage)

    def total_cost(self) -> float:
        """总成本估算（DeepSeek价格）"""
        prompt_cost = sum(t.get("prompt_tokens", 0) for t in self.token_usage) * 0.27 / 1_000_000
        completion_cost = sum(t.get("completion_tokens", 0) for t in self.token_usage) * 1.10 / 1_000_000
        return round(prompt_cost + completion_cost, 6)

    def summary(self) -> dict:
        """返回摘要"""
        return {
            "task_id": self.task_id,
            "status": self.status,
            "files_generated": len(self.generated_files),
            "tests_generated": len(self.test_files),
            "total_tokens": self.total_tokens(),
            "total_cost": self.total_cost(),
            "fix_rounds": self.fix_round,
            "errors": len(self.errors),
        }


class ContextManager:
    """上下文管理 — Token预算控制 + 接口摘要生成"""

    # 各Phase的Token预算
    BUDGETS = {
        "understand": {"input": 8000, "output": 2000},
        "codegen": {"input": 4000, "output": 4000},
        "testgen": {"input": 3000, "output": 3000},
        "fix": {"input": 3000, "output": 2000},
    }

    @classmethod
    def build_context(cls, phase: str, ctx: PipelineContext,
                      extra: dict = None) -> dict:
        """为指定Phase构建上下文"""
        budget = cls.BUDGETS.get(phase, {"input": 4000, "output": 2000})

        context = {
            "phase": phase,
            "budget": budget,
        }

        if ctx.spec:
            context["spec"] = ctx.spec

        if extra:
            context.update(extra)

        return context

    @staticmethod
    def extract_interface(code: str, file_path: str) -> dict:
        """从源码中提取接口摘要（不传完整代码给LLM）"""
        import ast
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return {"file": file_path, "error": "语法错误, 无法解析"}

        classes = []
        functions = []
        imports = []

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                methods = [m.name for m in node.body
                          if isinstance(m, ast.FunctionDef)]
                classes.append({"name": node.name, "methods": methods})
            elif isinstance(node, ast.FunctionDef):
                is_method = False
                for parent in ast.walk(tree):
                    if isinstance(parent, ast.ClassDef):
                        for child in ast.walk(parent):
                            if child is node:
                                is_method = True
                                break
                if not is_method:
                    args_list = [a.arg for a in node.args.args]
                    returns = ast.unparse(node.returns) if node.returns else "None"
                    functions.append({
                        "name": node.name,
                        "args": args_list,
                        "returns": returns,
                    })
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(f"import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                names = ", ".join(a.name for a in node.names)
                imports.append(f"from {node.module} import {names}")

        return {
            "file": file_path,
            "classes": classes,
            "functions": functions,
            "imports": imports,
        }

    @staticmethod
    def extract_dependency_interfaces(ctx: PipelineContext,
                                       file_plan) -> list[dict]:
        """提取当前文件所有依赖的接口摘要"""
        interfaces = []
        for dep_path in file_plan.dependencies:
            if dep_path in ctx.interfaces:
                interfaces.append(ctx.interfaces[dep_path])
        return interfaces

    @classmethod
    def check_token_budget(cls, phase: str, estimated_tokens: int) -> bool:
        """检查是否在Token预算内"""
        budget = cls.BUDGETS.get(phase, {"input": 4000})
        return estimated_tokens <= budget["input"]
