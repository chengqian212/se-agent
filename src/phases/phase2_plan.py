"""Phase 2: 项目规划 — 确定性为主 + Agent兜底"""
from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path
import yaml


@dataclass
class FilePlan:
    path: str
    description: str
    method: str  # "template" | "spec_to_code" | "llm"
    template_name: Optional[str] = None
    dependencies: list = field(default_factory=list)
    order: int = 0


# 每种项目类型的文件清单
MANIFEST = {
    "web_api": {
        "base": [
            FilePlan("requirements.txt", "项目依赖", "template"),
            FilePlan("src/__init__.py", "包初始化", "template"),
            FilePlan("src/routers/__init__.py", "路由包初始化", "template"),
            FilePlan("src/database.py", "数据库连接", "template"),
            FilePlan("src/models.py", "数据模型", "spec_to_code",
                     dependencies=["src/database.py"]),
            FilePlan("src/auth.py", "JWT认证", "template"),
            FilePlan("src/main.py", "FastAPI入口", "template",
                     dependencies=["src/database.py", "src/models.py"]),
        ],
        "module_pattern": "src/routers/{name}.py",
        "module_deps": ["src/models.py", "src/database.py", "src/auth.py"],
    },
    "cli_tool": {
        "base": [
            FilePlan("requirements.txt", "项目依赖", "template"),
            FilePlan("README.md", "使用说明", "template"),
        ],
        "module_pattern": "src/{name}.py",
        "module_deps": [],
    },
    "library": {
        "base": [
            FilePlan("requirements.txt", "项目依赖", "template"),
            FilePlan("src/__init__.py", "包初始化", "template"),
        ],
        "module_pattern": "src/{name}.py",
        "module_deps": [],
    },
    "script": {
        "base": [
            FilePlan("README.md", "使用说明", "template"),
        ],
        "module_pattern": "{name}.py",
        "module_deps": [],
    },
}


class Phase2Plan:
    def __init__(self, templates_dir: str = None):
        if templates_dir is None:
            templates_dir = Path(__file__).parent.parent.parent / "templates"
        self.templates_dir = Path(templates_dir)

    def run(self, spec: dict) -> list[FilePlan]:
        project_type = spec.get("meta", {}).get("project_type", "script")
        config = MANIFEST.get(project_type, MANIFEST["script"])

        # 基础文件
        plans = list(config["base"])

        # 为每个module生成LLM文件
        modules = spec.get("modules", [])
        pattern = config["module_pattern"]
        deps = config["module_deps"]

        for i, module in enumerate(modules):
            name = module["name"]
            fname = "main" if (i == 0 and project_type in ("cli_tool", "script")) else name
            path = pattern.format(name=fname)
            plans.append(FilePlan(
                path=path,
                description=module.get("description", f"{name}模块"),
                method="llm",
                dependencies=list(deps),
            ))

        # 拓扑排序
        sorted_plans = self._topological_sort(plans)
        for i, p in enumerate(sorted_plans):
            p.order = i
        return sorted_plans

    def _topological_sort(self, plans: list[FilePlan]) -> list[FilePlan]:
        in_degree = {p.path: 0 for p in plans}
        for p in plans:
            for dep in p.dependencies:
                if dep in in_degree:
                    in_degree[p.path] += 1

        queue = [p for p in plans if in_degree[p.path] == 0]
        result = []
        while queue:
            cur = queue.pop(0)
            result.append(cur)
            for p in plans:
                if cur.path in p.dependencies:
                    in_degree[p.path] -= 1
                    if in_degree[p.path] == 0:
                        queue.append(p)

        for p in plans:
            if p not in result:
                result.append(p)
        return result