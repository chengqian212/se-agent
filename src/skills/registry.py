"""SKILL注册中心"""
import yaml
from pathlib import Path
from dataclasses import dataclass


@dataclass
class Skill:
    name: str
    description: str
    phase: str
    conditions: dict
    prompt: str
    tools: list


class SkillRegistry:
    def __init__(self, skills_dir: str = None):
        if skills_dir is None:
            skills_dir = Path(__file__).parent
        self.skills_dir = Path(skills_dir)
        self.skills: dict[str, Skill] = {}
        self._load_builtin()

    def _load_builtin(self):
        """加载内置SKILL"""
        builtins = {
            "fastapi-crud": Skill(
                name="fastapi-crud",
                description="为FastAPI生成完整CRUD路由",
                phase="codegen",
                conditions={"project_type": "web_api", "framework": "fastapi", "pattern": "crud"},
                prompt="你正在生成FastAPI CRUD路由。必须包含: Pydantic输入验证, HTTPException错误处理, 分页(skip/limit), JWT认证依赖。",
                tools=["write_file", "read_file", "parse_ast"],
            ),
            "fastapi-auth": Skill(
                name="fastapi-auth",
                description="为FastAPI生成JWT认证模块",
                phase="codegen",
                conditions={"project_type": "web_api", "framework": "fastapi"},
                prompt="你正在生成JWT认证。使用python-jose和passlib。包含: 密码哈希, Token生成/验证, OAuth2依赖。",
                tools=["write_file", "read_file"],
            ),
            "fix-import": Skill(
                name="fix-import",
                description="修复Python import错误",
                phase="fix",
                conditions={},
                prompt="分析import错误。检查文件路径、模块名拼写、以及是否存在循环导入。",
                tools=["read_file", "write_file", "search_code"],
            ),
            "fix-syntax": Skill(
                name="fix-syntax",
                description="修复Python语法错误",
                phase="fix",
                conditions={},
                prompt="分析语法错误。常见问题: 括号不匹配、缩进错误、冒号缺失、引号不匹配。",
                tools=["read_file", "write_file"],
            ),
        }
        self.skills.update(builtins)

    def match(self, spec: dict, phase: str) -> list[Skill]:
        matched = []
        for skill in self.skills.values():
            if skill.phase != phase:
                continue
            if self._conditions_met(skill, spec):
                matched.append(skill)
        return matched

    def _conditions_met(self, skill: Skill, spec: dict) -> bool:
        if not skill.conditions:
            return True
        project_type = spec.get("meta", {}).get("project_type", "")
        framework = spec.get("meta", {}).get("framework", "")
        for key, val in skill.conditions.items():
            if key == "project_type" and project_type != val:
                return False
            if key == "framework" and framework != val:
                return False
        return True

    def augment_prompt(self, skill: Skill, base_prompt: str) -> str:
        return f"{base_prompt}\n\n## 使用技能: {skill.name}\n{skill.prompt}"
