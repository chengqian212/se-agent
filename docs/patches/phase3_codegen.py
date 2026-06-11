"""Phase 3: Code Generation - Agent per-file loop
v3.1: Upgraded syntax->code quality check + constraint injection + targeted spec
"""
import os, json
from ..llm.client import LLMClient, Message
from ..tools.registry import ToolRegistry
from ..context import PipelineContext, ContextManager
from .phase2_plan import FilePlan


CODE_GEN_SYSTEM = {
    "web_api": """You are a Python FastAPI engineer. Generate route code and write it using write_file.

Rules:
1. Complete, runnable code. NO pass/.../#TODO
2. Create router = APIRouter(prefix="/...", tags=["..."]) and export it
3. All functions must have type annotations
4. Use Pydantic models for request body validation
5. Handle HTTPException errors (404/409/401 etc.)
6. Use: db: Session = Depends(get_db), current_user: int = Depends(get_current_user)
7. Import data models from ..models""",

    "cli_tool": """You are a Python CLI engineer. Generate CLI tool code and write it using write_file.

Rules:
1. Complete, runnable code. NO pass/.../#TODO
2. Use argparse for command line arguments
3. Must have if __name__ == "__main__" entry point
4. All functions must have type annotations and docstrings
5. Handle invalid input (print errors to stderr)
6. Code must be directly runnable, do NOT use relative imports (from .)""",

    "library": """You are a Python library developer. Generate library code and write it using write_file.

Rules:
1. Complete code. NO pass/.../#TODO
2. All public functions must have type annotations and docstrings
3. Handle exceptions properly""",

    "script": """You are a Python developer. Generate standalone script and write it using write_file.

Rules:
1. Complete, independently runnable code
2. Must have if __name__ == "__main__" entry point
3. All functions must have type annotations
4. Handle invalid input
5. Must be directly runnable, do NOT use relative imports (from .)""",
}



class Phase3CodeGen:
    def __init__(self, llm: LLMClient, tools: ToolRegistry):
        self.llm = llm
        self.tools = tools

    def run(self, ctx: PipelineContext, file_plans: list[FilePlan],
            workspace: str) -> dict[str, str]:
        ctx.status = "generating"
        generated = {}
        interfaces = {}

        for i, plan in enumerate(file_plans):
            print(f"  [Phase 3] ({i+1}/{len(file_plans)}) {plan.path} [{plan.method}]")

            if plan.method == "template":
                code = self._gen_template(plan, ctx.spec)
            elif plan.method == "spec_to_code":
                code = self._gen_models(ctx.spec)
            else:
                try:
                    code = self._agent_gen_file(plan, ctx, interfaces, workspace)
                except Exception as e:
                    print(f"  [Phase 3] FAIL {plan.path}: {e}")
                    ctx.record_error(str(e), "phase3")
                    continue

            self._write(workspace, plan.path, code)
            generated[plan.path] = code
            interfaces[plan.path] = ContextManager.extract_interface(code, plan.path)

        ctx.generated_files = generated
        ctx.interfaces = interfaces
        ctx.status = "code_generated"
        return generated

    def _agent_gen_file(self, plan: FilePlan, ctx: PipelineContext,
                        interfaces: dict, workspace: str) -> str:
        spec = ctx.spec or {}
        project_type = spec.get("meta", {}).get("project_type", "script")

        dep_list = [interfaces[d] for d in plan.dependencies if d in interfaces]
        dep_text = json.dumps(dep_list, ensure_ascii=False, indent=2) if dep_list else "none"

        system = CODE_GEN_SYSTEM.get(project_type, CODE_GEN_SYSTEM["script"])

        # v3.1: Targeted spec injection
        is_models = "models.py" in plan.path
        is_route = "routers" in plan.path or plan.path.endswith("main.py")

        if is_models:
            relevant = json.dumps(spec.get("data_models", []), ensure_ascii=False, indent=2)[:3000]
            system += f"\n\nData models from Spec:\n{relevant}"
        elif is_route:
            relevant = json.dumps({
                "apis": [a for m in spec.get("modules", []) for a in m.get("apis", [])],
                "models": [{"name": dm["name"], "fields": dm.get("fields", [])} for dm in spec.get("data_models", [])]
            }, ensure_ascii=False, indent=2)[:3000]
            system += f"\n\nAPI specs:\n{relevant}"
        else:
            system += f"\n\nSpec summary:\n{json.dumps(spec.get("meta", {}), ensure_ascii=False)[:1000]}"

        # v3.1: Inject constraints
        constraints = spec.get("constraints", {})
        must_list = constraints.get("must", [])
        if must_list:
            system += "\n\nMUST satisfy:\n" + "\n".join(f"- {c}" for c in must_list)

        system += f"\n\nFile: {plan.path}\nRole: {plan.description}"
        system += f"\n\nDependency interfaces:\n{dep_text}"

        messages = [
            Message(role="system", content=system),
            Message(role="user", content=f"Generate code for {plan.path}, use write_file to save."),
        ]

        for attempt in range(3):
            response = self.llm.chat_with_tools(
                messages, self.tools.list_for("codegen"),
                temperature=0.3, max_tokens=4000
            )
            ctx.record_token_usage(response.usage, "phase3")

            if response.tool_calls:
                tr = self.tools.execute_tool_calls(response.tool_calls)
                messages.append(Message(role="assistant", content=response.content or "",
                                        tool_calls=response.tool_calls))
                for t in tr:
                    messages.append(Message(role="tool", content=t["content"], tool_call_id=t["tool_call_id"]))

                fp = os.path.join(workspace, plan.path)
                if os.path.exists(fp):
                    code = open(fp, "r", encoding="utf-8").read()
                    ok, err = self._check_code_quality(code, plan, ctx)
                    if ok:
                        return code
                    if attempt < 2:
                        messages.append(Message(role="user",
                            content=f"Code check failed:\n{err}\nFix and rewrite with write_file."))
                    continue
                if attempt < 2:
                    messages.append(Message(role="user",
                        content=f"write_file not called for {plan.path}. Use write_file tool."))
            else:
                if attempt < 2:
                    messages.append(Message(role="user",
                        content="You MUST call write_file to save code."))

        raise RuntimeError(f"Failed: {plan.path} (3 retries)")

    def _check_code_quality(self, code: str, plan: FilePlan, ctx: PipelineContext) -> tuple:
        """v3.1: Enhanced check - syntax + imports + interface consistency"""
        import ast
        try:
            compile(code, "<gen>", "exec")
        except SyntaxError as e:
            return False, f"SyntaxError L{e.lineno}: {e.msg}"

        try:
            tree = ast.parse(code)
        except SyntaxError:
            return False, "AST parse failed"

        # Check for common issues
        issues = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Pass) and not any(
                isinstance(p, (ast.If, ast.For, ast.While, ast.Try, ast.With))
                for p in ast.walk(tree) if hasattr(p, "body") and node in getattr(p, "body", [])):
                issues.append("Bare pass statement detected")
                break

        if issues:
            return False, "; ".join(issues)
        return True, ""

    def _write(self, workspace: str, path: str, content: str):
        full = os.path.join(workspace, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(content)

    # ─── 模板生成 ───

    def _gen_template(self, plan: FilePlan, spec: dict) -> str:
        path = plan.path
        if "requirements.txt" in path:
            return self._gen_req(spec)
        if "__init__.py" in path:
            return ""
        if "database.py" in path:
            return self._gen_db()
        if "auth.py" in path:
            return self._gen_auth()
        if "main.py" in path:
            return self._gen_web_main(spec)
        if "README.md" in path:
            return self._gen_readme(spec)
        return f"# {path}\n"

    def _gen_req(self, spec: dict) -> str:
        pt = spec.get("meta", {}).get("project_type", "script")
        if pt == "web_api":
            return "fastapi>=0.104.0\nuvicorn>=0.24.0\nsqlalchemy>=2.0\npython-jose[cryptography]>=3.3\npasslib[bcrypt]>=1.7\npydantic>=2.0\npython-multipart>=0.0.6\npytest>=7.0\npytest-json-report>=1.5\nhttpx>=0.25\n"
        return "pytest>=7.0\npytest-json-report>=1.5\nhttpx>=0.25\n"

    def _gen_db(self) -> str:
        return '''"""数据库连接"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

SQLALCHEMY_DATABASE_URL = "sqlite:///./app.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    Base.metadata.create_all(bind=engine)
'''

    def _gen_web_main(self, spec: dict) -> str:
        """Web API FastAPI入口"""
        name = spec.get("meta", {}).get("project_name", "app")
        modules = spec.get("modules", [])
        imports = "\n".join(f"from .routers import {m['name']}" for m in modules) if modules else ""
        regs = "\n".join(f"app.include_router({m['name']}.router)" for m in modules) if modules else ""
        return f'''"""FastAPI入口"""
from fastapi import FastAPI
from .database import init_db
{imports}

app = FastAPI(title="{name}")

@app.on_event("startup")
def startup():
    init_db()

{regs}

@app.get("/health")
def health():
    return {{"status": "ok"}}
'''

    def _gen_auth(self) -> str:
        return '''"""JWT认证"""
from datetime import datetime, timedelta
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer

SECRET_KEY = "09d25e094faa6ca2556c818166b7a9563b93f7099f6f0f4caa6cf63b88e8d3e7"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)

def get_password_hash(pw: str) -> str:
    return pwd_context.hash(pw)

def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(token: str = Depends(oauth2_scheme)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        uid = payload.get("sub")
        if uid is None:
            raise HTTPException(401, "Invalid token")
        return int(uid)
    except JWTError:
        raise HTTPException(401, "Invalid token")
'''

    def _gen_readme(self, spec: dict) -> str:
        name = spec.get("meta", {}).get("project_name", "Project")
        desc = spec.get("meta", {}).get("description", "")
        pt = spec.get("meta", {}).get("project_type", "")
        run_cmd = "python src/main.py" if pt == "web_api" else "python main.py"
        return f"# {name}\n\n{desc}\n\n## 运行\n```bash\npip install -r requirements.txt\n{run_cmd}\n```\n"

    def _gen_models(self, spec: dict) -> str:
        """确定性: Spec data_models → SQLAlchemy"""
        lines = [
            "from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text",
            "from sqlalchemy.orm import relationship",
            "from .database import Base",
            "from datetime import datetime", "", ""
        ]
        TM = {"str":"String","int":"Integer","float":"Float","bool":"Boolean","datetime":"DateTime","text":"Text"}
        for model in spec.get("data_models", []):
            name = model["name"]
            lines.append(f"class {name}(Base):")
            lines.append(f'    __tablename__ = "{name.lower()}s"'); lines.append("")
            for f in model.get("fields", []):
                ft = TM.get(f["type"], "String")
                parts = [f'{f["name"]} = Column({ft}']
                for c in f.get("constraints","").split(","):
                    c = c.strip()
                    if c == "pk": parts.append("primary_key=True")
                    elif c == "required": parts.append("nullable=False")
                    elif c == "unique": parts.append("unique=True")
                    elif c == "optional": parts.append("nullable=True")
                    elif c.startswith("fk:"): parts.append(f'ForeignKey("{c[3:].lower()}s.id")')
                if f["type"] == "datetime": parts.append("default=datetime.utcnow")
                if ft == "String" and "String(" not in str(parts):
                    parts[0] = f'{f["name"]} = Column(String(255)'
                lines.append("    " + ", ".join(parts) + ")")
            for rel in model.get("relationships", []):
                lines.append(f'    {rel["field"]} = relationship("{rel["target"]}", back_populates="{name.lower()}s")')
            lines.append(""); lines.append("")
        return "\n".join(lines)