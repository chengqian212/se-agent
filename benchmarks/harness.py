"""Benchmark Harness — 基准测试框架"""
import time, json, yaml
from pathlib import Path
from dataclasses import dataclass, field


@dataclass
class CaseResult:
    case_id: str
    name: str
    status: str  # "passed" | "failed" | "error"
    metrics: dict = field(default_factory=dict)
    error: str = ""


@dataclass
class BenchmarkReport:
    results: list
    total: int = 0
    passed: int = 0
    total_tokens: int = 0
    total_cost: float = 0.0
    total_time: float = 0.0

    def __post_init__(self):
        self.total = len(self.results)
        self.passed = sum(1 for r in self.results if r.status == "passed")
        self.total_tokens = sum(r.metrics.get("tokens", 0) for r in self.results)
        self.total_cost = sum(r.metrics.get("cost", 0) for r in self.results)
        self.total_time = sum(r.metrics.get("duration", 0) for r in self.results)

    def print(self):
        print(f"\n{'='*60}")
        print(f"  SE-Agent Benchmark Report")
        print(f"{'='*60}")
        print(f"{'ID':4} {'Name':12} {'Status':8} {'Tokens':8} {'Cost':8} {'Time':8}")
        print(f"{'-'*52}")
        for r in self.results:
            status = "✅" if r.status == "passed" else ("⚠️" if r.status == "partial" else "❌")
            print(f"{r.case_id:4} {r.name:12} {status:8} "
                  f"{r.metrics.get('tokens',0):>6}  "
                  f"${r.metrics.get('cost',0):.4f}  "
                  f"{r.metrics.get('duration',0):.1f}s")
        print(f"{'-'*52}")
        print(f"Total: {self.passed}/{self.total} | {self.total_tokens} tokens | ${self.total_cost:.4f} | {self.total_time:.1f}s")


class BenchmarkHarness:
    def __init__(self, cases_path: str = None):
        if cases_path is None:
            cases_path = Path(__file__).parent / "cases.yaml"
        self.cases_path = Path(cases_path)
        self.cases = self._load_cases()

    def _load_cases(self) -> list:
        if self.cases_path.exists():
            with open(self.cases_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
                return data.get("cases", [])
        return self._default_cases()

    def _default_cases(self) -> list:
        return [
            {"id": "B1", "name": "BMI计算器", "difficulty": "easy",
             "input": "写一个BMI计算器CLI工具，输入身高和体重，输出BMI值和分类"},
            {"id": "B2", "name": "除法函数", "difficulty": "easy",
             "input": "写一个安全除法函数，处理除数为零和非数字输入"},
            {"id": "B3", "name": "TODO API", "difficulty": "medium",
             "input": "写一个TODO列表API，支持创建查看更新删除任务"},
        ]

    def run_all(self, pipeline) -> BenchmarkReport:
        results = []
        for case in self.cases:
            result = self._run_single(case, pipeline)
            results.append(result)
        return BenchmarkReport(results=results)

    def _run_single(self, case: dict, pipeline) -> CaseResult:
        start = time.time()
        try:
            output = pipeline.run(case["input"], no_fix=False)
            duration = time.time() - start
            exec_result = output.get("execution_result", {})
            return CaseResult(
                case_id=case["id"], name=case["name"],
                status=output.get("status", "error"),
                metrics={
                    "duration": round(duration, 1),
                    "tokens": output.get("total_tokens", 0),
                    "cost": output.get("total_cost", 0),
                    "pass_rate": exec_result.get("pass_rate", 0),
                    "fix_rounds": output.get("fix_rounds", 0),
                }
            )
        except Exception as e:
            return CaseResult(
                case_id=case["id"], name=case["name"],
                status="error", error=str(e),
                metrics={"duration": round(time.time()-start, 1)}
            )
