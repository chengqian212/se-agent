"""Phase 3: 代码生成 — Agent逐文件循环"""
import os, json
from ..llm.client import LLMClient, Message
from ..tools.registry import ToolRegistry
from ..context import PipelineContext, ContextManager
from .phase2_plan import FilePlan


CODE_GEN_SYSTEM = {
    "web_api": """你是Python FastAPI工程师。根据需求生成路由代码并用write_file写入。

规则:
1. 完整的、可运行的代码，禁止 pass/.../#TODO
2. 创建 router = APIRouter(prefix="/...", tags=["..."]) 并导出
3. 所有函数有类型注解
4. 使用Pydantic模型做请求体验证
5. 处理HTTPException错误(404/409/401等)
6. 路由函数使用: db: Session = Depends(get_db), current_user: int = Depends(get_current_user)
7. 从 ..models import 所需的数据模型""",

    "cli_tool": """你是Python CLI工程师。根据需求生成命令行工具代码并用write_file写入。

规则:
1. 完整的、可运行的代码，禁止 pass/.../#TODO
2. 使用argparse处理命令行参数
3. 必须有 if __name__ == "__main__" 入口
4. 所有函数有类型注解和docstring
5. 处理异常输入(打印错误信息到stderr)
6. 输入的代码本身就可以直接 python 运行，不要用相对导入(from .)""",

    "library": """你是Python库开发者。根据需求生成库代码并用write_file写入。

规则:
1. 完整的代码，禁止 pass/.../#TODO
2. 所有公开函数有类型注解和docstring
3. 正确处理异常""",

    "script": """你是Python开发者。根据需求生成独立脚本并用write_file写入。

规则:
1. 完整的、可独立运行的代码
2. 必须有 if __name__ == "__main__" 入口
3. 所有函数有类型注解
4. 处理异常输入
5. 脚本本身可以直接 python 运行，不要用相对导入(from .)""",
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
            else:  # llm
                try:
                    code = self._agent_gen_file(plan, ctx, interfaces, workspace)
                except Exception as e:
                    print(f"  [Phase 3] ✗ {plan.path}: {e}")
                    ctx.record_error(str(e), "phase3")
                    continue

            # 写入文件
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
        framework = spec.get("meta", {}).get("framework", "argparse" if project_type in ("cli_tool","script") else "fastapi")

        # 依赖接口摘要
        dep_list = [interfaces[d] for d in plan.dependencies if d in interfaces]
        dep_text = json.dumps(dep_list, ensure_ascii=False, indent=2) if dep_list else "无"

        system = CODE_GEN_SYSTEM.get(project_type, CODE_GEN_SYSTEM["script"])
        system += f"\n\n项目需求Spec:\n{json.dumps(spec, ensure_ascii=False, indent=2)[:2000]}"
        system += f"\n\n当前文件: {plan.path}\n职责: {plan.description}"
        system += f"\n\n已有依赖接口:\n{dep_text}"

        messages = [
            Message(role="system", content=system),
            Message(role="user", content=f"请生成 {plan.path} 的完整代码, 使用write_file工具写入。"),
        ]

        for attempt in range(3):
            response = self.llm.chat_with_tools(
                messages, self.tools.list_for("codegen"),
                temperature=0.3, max_tokens=4000
            )
            ctx.record_token_usage(response.usage, "phase3")

            if response.tool_calls:
                tool_results = self.tools.execute_tool_calls(response.tool_calls)
                messages.append(Message(role="assistant", content=response.content or "",
                                        tool_calls=response.tool_calls))
                for tr in tool_results:
                    messages.append(Message(role="tool", content=tr["content"],
                                            tool_call_id=tr["tool_call_id"]))

                file_path = os.path.join(workspace, plan.path)
                if os.path.exists(file_path):
                    with open(file_path, "r", encoding="utf-8") as f:
                        code = f.read()
                    ok, err = self._check_syntax(code)
                    if ok:
                        return code
                    if attempt < 2:
                        messages.append(Message(role="user",
                            content=f"语法检查失败:\n{err}\n请修复并用write_file重新写入。"))
                    continue

                if attempt < 2:
                    messages.append(Message(role="user",
                        content=f"没有调用write_file写入 {plan.path}。请使用write_file工具。"))
            else:
                if attempt < 2:
                    messages.append(Message(role="user",
                        content="必须调用write_file工具写入代码。不要只描述。"))

        raise RuntimeError(f"无法生成 {plan.path} (3次重试)")

    def _check_syntax(self, code: str) -> tuple[bool, str]:
        try:
            compile(code, "<gen>", "exec")
            return True, ""
        except SyntaxError as e:
            return False, f"Line {e.lineno}: {e.msg}"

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