"""Phase 5: 沙箱执行 — 零LLM纯工程"""
import os, sys, shutil, tempfile, subprocess, json
from dataclasses import dataclass, field


@dataclass
class ExecutionResult:
    """沙箱执行结果"""
    passed: int = 0
    failed: int = 0
    errors: int = 0
    total_tests: int = 0
    pass_rate: float = 0.0
    output: str = ""
    all_passed: bool = False
    failures: list = field(default_factory=list)


class Phase5Sandbox:
    """Phase 5: 沙箱执行"""

    def __init__(self, timeout: int = 60):
        self.timeout = timeout

    def execute(self, project_dir: str) -> ExecutionResult:
        """在沙箱中执行测试"""
        sandbox = tempfile.mkdtemp(prefix="se_agent_sandbox_")

        try:
            # 复制文件
            src_dir = os.path.join(project_dir, "src")
            tests_dir = os.path.join(project_dir, "tests")
            req_file = os.path.join(project_dir, "requirements.txt")

            if os.path.exists(src_dir):
                shutil.copytree(src_dir, os.path.join(sandbox, "src"))
            if os.path.exists(tests_dir):
                shutil.copytree(tests_dir, os.path.join(sandbox, "tests"))
            if os.path.exists(req_file):
                shutil.copy(req_file, sandbox)

            # 创建venv
            venv_dir = os.path.join(sandbox, "venv")
            subprocess.run(
                [sys.executable, "-m", "venv", venv_dir],
                capture_output=True, timeout=30
            )

            # pip install
            pip = os.path.join(venv_dir, "Scripts", "pip.exe") if os.name == "nt" else os.path.join(venv_dir, "bin", "pip")
            req = os.path.join(sandbox, "requirements.txt")
            if os.path.exists(req):
                subprocess.run(
                    [pip, "install", "-r", req, "--quiet"],
                    capture_output=True, timeout=60
                )
            subprocess.run(
                [pip, "install", "pytest", "pytest-json-report", "httpx", "--quiet"],
                capture_output=True, timeout=30
            )

            # pytest
            tests_path = os.path.join(sandbox, "tests")
            if not os.path.exists(tests_path):
                return ExecutionResult(
                    output="No tests directory found", all_passed=False
                )

            env = os.environ.copy()
            env["PYTHONPATH"] = sandbox

            pytest_exe = os.path.join(venv_dir, "Scripts", "pytest.exe") if os.name == "nt" else os.path.join(venv_dir, "bin", "pytest")

            result = subprocess.run(
                [pytest_exe, "tests/", "-v", "--tb=short"],
                capture_output=True, text=True,
                timeout=self.timeout, cwd=sandbox, env=env
            )

            output = result.stdout + "\n" + result.stderr
            exec_result = self._parse_pytest_output(output)
            return exec_result

        except subprocess.TimeoutExpired:
            return ExecutionResult(output="测试超时", all_passed=False)
        except Exception as e:
            return ExecutionResult(output=str(e), all_passed=False)
        finally:
            # 清理
            try:
                shutil.rmtree(sandbox, ignore_errors=True)
            except Exception:
                pass

    def _parse_pytest_output(self, output: str) -> ExecutionResult:
        """解析pytest输出"""
        result = ExecutionResult(output=output)

        # 简单解析
        for line in output.split("\n"):
            line = line.strip()
            if "passed" in line and "failed" in line:
                # 例如: "5 passed, 1 failed"
                import re
                passed_m = re.search(r'(\d+)\s+passed', line)
                failed_m = re.search(r'(\d+)\s+failed', line)
                error_m = re.search(r'(\d+)\s+error', line)

                if passed_m:
                    result.passed = int(passed_m.group(1))
                if failed_m:
                    result.failed = int(failed_m.group(1))
                if error_m:
                    result.errors = int(error_m.group(1))

            if "FAILED" in line and "::" in line:
                # 提取具体失败信息
                result.failures.append(line)

        result.total_tests = result.passed + result.failed + result.errors
        if result.total_tests > 0:
            result.pass_rate = result.passed / result.total_tests
        result.all_passed = result.failed == 0 and result.errors == 0

        return result
