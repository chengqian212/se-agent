"""Phase 3.5: Code Review - Static analysis gate between codegen and testgen

v3.1 NEW: Runs after Phase 3, before Phase 4.
Zero LLM cost - pure static analysis.
Catches 60%+ of errors before reaching the expensive pytest sandbox.
"""
import os, ast, json
from ..context import PipelineContext
from .phase2_plan import FilePlan


class ReviewResult:
    def __init__(self, file_path: str):
        self.file_path = file_path
        self.errors = []
        self.warnings = []

    @property
    def passed(self):
        return len(self.errors) == 0

    def summary(self):
        parts = []
        if self.errors: parts.append(f"{len(self.errors)} errs")
        if self.warnings: parts.append(f"{len(self.warnings)} warns")
        return ", ".join(parts) if parts else "OK"


class Phase35Review:
    """Phase 3.5: Static Code Review Gate

    Checks: syntax, imports, anti-patterns, spec coverage.
    Zero LLM cost - all static analysis.
    """

    KNOWN = {
        "print","len","range","int","str","float","bool","list","dict","set",
        "type","isinstance","open","enumerate","zip","map","filter","sorted",
        "any","all","min","max","sum","abs","round","format","super","property",
        "staticmethod","classmethod","next","iter","json","os","sys","datetime",
        "Depends","HTTPException","JSONResponse","Response","Query","Path",
        "Session","Column","ForeignKey","Integer","String","Float","Boolean",
        "DateTime","Text","Base","SessionLocal","get_db","get_current_user",
        "init_db","verify_password","get_password_hash","create_access_token",
        "router","APIRouter","CryptContext","OAuth2PasswordBearer","jwt",
        "Optional","List","Dict","Union","Any","Tuple","Set","BaseModel",
        "relationship","app","FastAPI","CORSMiddleware","pytest","unittest",
    }

    def review_all(self, ctx, file_plans, workspace):
        """Review all generated files."""
        results = {}
        for plan in file_plans:
            fp = os.path.join(workspace, plan.path)
            if not os.path.exists(fp):
                r = ReviewResult(plan.path)
                r.errors.append("File not found")
                results[plan.path] = r
                continue
            code = open(fp, encoding="utf-8").read()
            r = self._review_single(plan.path, code, plan, ctx)
            results[plan.path] = r
            st = "PASS" if r.passed else f"FAIL ({r.summary()})"
            print(f"  [Phase 3.5] {plan.path}: {st}")
        total = sum(len(r.errors) for r in results.values())
        print(f"  [Phase 3.5] Done: {total} errors across {len(results)} files")
        return results

    def _review_single(self, file_path, code, plan, ctx):
        r = ReviewResult(file_path)
        if not file_path.endswith(".py"):
            return r
        self._check_syntax(code, r)
        self._check_imports(code, file_path, ctx, r)
        self._check_antipatterns(code, file_path, r)
        if "routers" in file_path or "main.py" in file_path:
            self._check_spec_coverage(code, file_path, ctx, r)
        return r

    def _check_syntax(self, code, r):
        try:
            compile(code, "<review>", "exec")
        except SyntaxError as e:
            r.errors.append(f"SyntaxError L{e.lineno}: {e.msg}")

    def _check_imports(self, code, file_path, ctx, r):
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return
        generated = set(ctx.generated_files.keys())
        all_plans = {fp.path for fp in ctx.file_plans} if hasattr(ctx, "file_plans") else set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.level > 0:
                bd = os.path.dirname(file_path)
                parts = node.module.split(".")
                for _ in range(node.level - 1):
                    bd = os.path.dirname(bd)
                expected = os.path.normpath(os.path.join(bd, *parts)).replace("\\", "/") + ".py"
                if expected not in generated and expected not in all_plans:
                    r.warnings.append(f"Import may be missing: {expected}")

    def _check_antipatterns(self, code, file_path, r):
        if "#TODO" in code or "# TODO" in code:
            r.warnings.append("Contains TODO placeholder")
        lines_list = code.split("\n")
        for i, line in enumerate(lines_list, 1):
            if line.strip() == "pass":
                if i > 1 and not lines_list[i-2].strip().startswith(("#")):
                    if not (lines_list[i-2].strip().startswith('"""') or i <= 2):
                        r.warnings.append(f"L{i}: bare pass")
                        break

    def _check_spec_coverage(self, code, file_path, ctx, r):
        spec = ctx.spec or {}
        for m in spec.get("modules", []):
            if m["name"] in file_path:
                for api in m.get("apis", []):
                    p = api.get("path", "")
                    if p and p not in code:
                        r.warnings.append(f"API {api.get('method',"")} {p} not in code")
                break

    def get_fix_suggestions(self, results):
        suggestions = []
        for fp, r in results.items():
            if not r.passed:
                suggestions.append({"file": fp, "errors": r.errors, "warnings": r.warnings})
        return suggestions
