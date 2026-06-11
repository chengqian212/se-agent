"""Pipeline调度器 — 整合6个Phase"""
import os, json, time, shutil
from datetime import datetime
from .llm.client import LLMClient
from .llm.factory import LLMFactory
from .tools.registry import ToolRegistry
from .context import PipelineContext
from .phases.phase1_understand import Phase1Understand
from .phases.phase2_plan import Phase2Plan, FilePlan
from .phases.phase3_codegen import Phase3CodeGen
from .phases.phase35_review import Phase35Review
from .phases.phase4_testgen import Phase4TestGen
from .phases.phase5_sandbox import Phase5Sandbox
from .phases.phase6_fix import Phase6Fix


class Pipeline:
    """Agent-Augmented Pipeline 调度器"""

    def __init__(self, llm: LLMClient = None, output_base: str = "./output",
                 max_fix_rounds: int = 3, total_timeout: int = 300):
        self.llm = llm or LLMFactory.auto()
        self.output_base = output_base
        self.max_fix_rounds = max_fix_rounds
        self.total_timeout = total_timeout

    def run(self, user_input: str, interactive: bool = False,
            no_fix: bool = False, dry_run: bool = False,
            output_dir: str = None) -> dict:
        """完整Pipeline运行"""
        start_time = time.time()
        task_id = f"task_{int(start_time)}"

        # 创建输出目录
        if output_dir is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_dir = os.path.join(self.output_base, timestamp)
        os.makedirs(output_dir, exist_ok=True)

        workspace = output_dir
        tools = ToolRegistry(workspace)

        # 初始化上下文
        ctx = PipelineContext(
            task_id=task_id,
            original_input=user_input,
            start_time=start_time,
        )
        tools.set_spec_getter(lambda: ctx.spec)

        print("=" * 50)
        print(f"  SE-Agent Pipeline | Task: {task_id}")
        print(f"  输入: {user_input[:80]}...")
        print("=" * 50)

        try:
            # Phase 1: 需求理解
            print("\n[Phase 1/6] 需求理解...")
            phase1 = Phase1Understand(self.llm, tools)
            spec = phase1.run(ctx, interactive=interactive)
            self._save_json(os.path.join(output_dir, "SPEC.json"), spec)

            if dry_run:
                return self._build_result(ctx, output_dir, time.time() - start_time)

            # Phase 2: 项目规划
            print("\n[Phase 2/6] 项目规划...")
            phase2 = Phase2Plan()
            file_plans = phase2.run(spec)
            ctx.file_plans = file_plans
            print(f"  规划了 {len(file_plans)} 个文件")

            # Phase 3: 代码生成
            print(f"\n[Phase 3/6] 代码生成...")
            phase3 = Phase3CodeGen(self.llm, tools)
            generated = phase3.run(ctx, file_plans, workspace)
            print(f"  生成了 {len(generated)} 个文件")

            # Phase 4: 测试生成
            print(f"\n[Phase 4/7] 测试生成...")
            phase4 = Phase4TestGen(self.llm, tools)
            tests = phase4.run(ctx, workspace)
            print(f"  生成了 {len(tests)} 个测试文件")

            # 写入README
            self._write_readme(workspace, ctx)

            # Phase 5: 沙箱执行
            print(f"\n[Phase 5/7] 沙箱执行...")
            phase5 = Phase5Sandbox()
            result = phase5.execute(workspace)
            ctx.execution_results.append(result)
            print(f"  结果: {result.passed}/{result.total_tests} 通过 ({result.pass_rate:.1%})")

            if result.all_passed:
                print(f"\n  ✅ 全部通过!")
                ctx.status = "success"
            elif not no_fix:
                # Phase 6: 修正循环
                print(f"\n[Phase 6/7] 修正循环...")
                phase6 = Phase6Fix(self.llm, tools, self.max_fix_rounds)
                fix_result = phase6.run(ctx, workspace)
                print(f"  修正结果: {fix_result['status']}")

                if fix_result["status"] == "success":
                    ctx.status = "success"
                else:
                    ctx.status = "partial"
            else:
                ctx.status = "tests_failed"

            # 生成报告
            self._generate_report(workspace, ctx)

            elapsed = time.time() - start_time
            print(f"\n  ⏱ 总耗时: {elapsed:.1f}s")
            print(f"  💰 Token: {ctx.total_tokens()} | Cost: ${ctx.total_cost():.4f}")
            print(f"  📂 输出: {output_dir}")

            return self._build_result(ctx, output_dir, elapsed)

        except Exception as e:
            ctx.status = "error"
            ctx.record_error(str(e), "pipeline")
            print(f"\n  ✗ Pipeline失败: {e}")
            import traceback
            traceback.print_exc()
            return self._build_result(ctx, output_dir, time.time() - start_time)

    def _build_result(self, ctx: PipelineContext, output_dir: str,
                      elapsed: float) -> dict:
        """构建结果"""
        last_result = ctx.execution_results[-1] if ctx.execution_results else None
        return {
            "task_id": ctx.task_id,
            "status": ctx.status,
            "output_dir": output_dir,
            "spec": ctx.spec,
            "files": list(ctx.generated_files.keys()),
            "test_files": list(ctx.test_files.keys()),
            "token_usage": ctx.token_usage,
            "total_tokens": ctx.total_tokens(),
            "total_cost": ctx.total_cost(),
            "fix_rounds": ctx.fix_round,
            "duration_seconds": round(elapsed, 1),
            "execution_result": {
                "passed": last_result.passed if last_result else 0,
                "failed": last_result.failed if last_result else 0,
                "total": last_result.total_tests if last_result else 0,
                "pass_rate": last_result.pass_rate if last_result else 0,
            } if last_result else None,
            "errors": ctx.errors,
        }

    def _generate_report(self, output_dir: str, ctx: PipelineContext):
        """生成Markdown报告"""
        last = ctx.execution_results[-1] if ctx.execution_results else None
        lines = [
            f"# SE-Agent 生成报告",
            f"",
            f"- **任务ID**: {ctx.task_id}",
            f"- **状态**: {ctx.status}",
            f"- **生成文件**: {len(ctx.generated_files)} 个",
            f"- **测试文件**: {len(ctx.test_files)} 个",
            f"- **Token消耗**: {ctx.total_tokens()}",
            f"- **估计成本**: ${ctx.total_cost():.4f}",
            f"- **修正轮次**: {ctx.fix_round}",
        ]
        if last:
            lines.append(f"- **测试结果**: {last.passed}/{last.total_tests} "
                         f"通过 ({last.pass_rate:.1%})")
        if ctx.spec:
            lines.append(f"\n## 需求理解\n")
            lines.append(f"- 项目: {ctx.spec.get('meta', {}).get('project_name', '')}")
            lines.append(f"- 类型: {ctx.spec.get('meta', {}).get('project_type', '')}")
            lines.append(f"- 置信度: {ctx.spec.get('meta', {}).get('confidence_score', 0):.0%}")

        with open(os.path.join(output_dir, "REPORT.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

    def _write_readme(self, output_dir: str, ctx: PipelineContext):
        """生成README"""
        spec = ctx.spec or {}
        project_name = spec.get("meta", {}).get("project_name", "Project")
        readme = f"""# {project_name}

自动生成的项目 (SE-Agent v3.1)

## 运行

```bash
pip install -r requirements.txt
python src/main.py
```

## 运行测试

```bash
pip install pytest pytest-json-report httpx
pytest tests/ -v
```
"""
        with open(os.path.join(output_dir, "README.md"), "w", encoding="utf-8") as f:
            f.write(readme)

    @staticmethod
    def _save_json(path: str, data: dict):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
