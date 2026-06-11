"""Phase 1: Requirement Understanding - Agent Loop

v3.1: Deep Schema validation + Constraint extraction
"""
import json
import re
from ..llm.client import LLMClient, Message, LLMResponse
from ..tools.registry import ToolRegistry
from ..context import PipelineContext


CONSTRAINT_EXTRACT_PROMPT = """Extract all constraints from the user input.
Input: {user_input}
Output JSON: {{"must": [...], "should": [...], "may": [...]}}
Rules: Only extract explicit constraints. Strict JSON."""

FACT_EXTRACT_PROMPT = """你是一个需求分析师。请从用户输入中提取明确提到的信息。
只提取，不推理，不补全。

输入:
{user_input}

输出JSON（严格遵守格式）:
{{
  "entities": [
    {{"name": "实体名", "mentioned_fields": ["字段1"], "mentioned_relationships": []}}
  ],
  "operations": [
    {{"verb": "创建|读取|更新|删除|登录|注册|搜索", "target": "操作对象", "details": "原文"}}
  ],
  "rules": [{{"rule": "业务规则原文"}}],
  "tech_preferences": {{"language": "", "framework": "", "database": "", "other": ""}},
  "raw_clues": ["片段"]
}}

规则:
1. 某类别完全无信息→空数组/空对象
2. 不要编造任何信息
3. 严格JSON，不要Markdown包裹"""


INFER_PROMPT = """你是资深系统架构师。基于已提取的事实，补全缺失细节，生成完整项目规格。

已提取事实: {facts}
原始需求: {user_input}
项目类型: {intent}

输出完整Spec JSON:
{{
  "meta": {{
    "project_type": "web_api|cli_tool|library|fullstack|script",
    "language": "python", "framework": "fastapi|flask|argparse|click",
    "project_name": "自动生成", "description": "一句话"
  }},
  "data_models": [{{
    "name": "实体名",
    "fields": [{{"name": "字段", "type": "str|int|float|bool|datetime",
                  "constraints": "pk|required|unique|optional|fk:实体",
                  "source": "explicit|inferred"}}],
    "relationships": [{{"target": "关联实体", "type": "one_to_one|one_to_many|many_to_many",
                         "field": "外键字段", "source": "explicit|inferred"}}]
  }}],
  "modules": [{{
    "name": "模块名", "description": "功能",
    "apis": [{{"method": "GET|POST|PUT|DELETE", "path": "/路径",
               "summary": "描述", "request_body": {{}},
               "responses": {{"200|201|400|404|409": {{"body": {{}}, "condition": ""}}}},
               "auth_required": true|false, "source": "explicit|inferred"}}]
  }}],
  "business_rules": [{{"rule": "规则", "source": "explicit|inferred"}}],
  "assumptions": ["假设1"],
  "ambiguities": ["不确定的点"]
}}

补全指南:
1. 缺失字段: 实体需要id,created_at; 用户实体需要email; 标注inferred
2. 关系: 从动词推断("发布文章"→User:Article=1:N)
3. CRUD: 提到实体通常需要全套
4. 默认技术: CLI→argparse, Web→FastAPI+SQLite
5. 列出所有假设
6. 严格JSON，不要Markdown包裹"""



class Phase1Understand:

    """Phase 1: 需求理解Agent循环"""

    def __init__(self, llm: LLMClient, tools: ToolRegistry):
        self.llm = llm
        self.tools = tools

    def run(self, ctx: PipelineContext, interactive: bool = False) -> dict:
        """主入口: 用户输入→Spec JSON"""
        raw_text = ctx.original_input
        ctx.status = "understanding"

        # Step 1-2: 形态识别+意图分类（一次LLM调用）
        intent, project_type = self._classify(raw_text)
        print(f"  [Phase 1] 意图: {intent}, 类型: {project_type}")

        # Step 3: 事实提取（只提取不编造）
        facts = self._extract_facts(raw_text)
        print(f"  [Phase 1] 提取到 {len(facts.get('entities', []))} 个实体, "
              f"{len(facts.get('operations', []))} 个操作")

        # Step 3.5: Constraint extraction (v3.1)
        constraints = self._extract_constraints(raw_text)
        facts["constraints"] = constraints
        print(f"  [Phase 1] Extracted {len(constraints.get(chr(39)+chr(39)+chr(109)+chr(117)+chr(115)+chr(116)+chr(39)+chr(39)+chr(44)+chr(91)+chr(93)))} hard, {len(constraints.get(chr(39)+chr(39)+chr(115)+chr(104)+chr(111)+chr(117)+chr(108)+chr(100)+chr(39)+chr(39)+chr(44)+chr(91)+chr(93)))} soft constraints")

        # Step 4: 完整性检查
        issues = self._check_completeness(facts, intent)
        if issues["blocking"]:
            if interactive:
                questions = [i["question"] for i in issues["blocking"]]
                print(f"  [Phase 1] 信息不足，需要追问: {questions}")
                # 非交互模式下标记低置信度
                facts["_low_confidence"] = True
            else:
                facts["_low_confidence"] = True
                for issue in issues["blocking"]:
                    print(f"  [Phase 1] ⚠ {issue['question']}")

        # Step 5: 补全推理
        spec = self._infer_and_complete(facts, raw_text, intent)
        print(f"  [Phase 1] 生成Spec: {spec.get('meta', {}).get('project_name', '')}")

        # Step 6-8: Spec校验+修正
        spec = self._validate_and_fix(spec)

        # 计算置信度
        spec["meta"]["confidence_score"] = self._calculate_confidence(facts, spec)

        ctx.spec = spec
        ctx.status = "understood"
        return spec

    def _classify(self, text: str) -> tuple[str, str]:
        """形态识别+意图分类"""
        prompt = f"""分析以下用户输入, 判断项目意图和类型。

输入: {text}

返回JSON:
{{"intent": "web_api|cli_tool|library|script|unclear",
  "project_type": "web_api|cli_tool|library|script",
  "reason": "一句话理由"}}

只输出JSON。"""

        response = self.llm.chat(
            [Message(role="user", content=prompt)],
            temperature=0.1, max_tokens=200
        )
        try:
            result = self._parse_json(response.content)
            return result.get("intent", "web_api"), result.get("project_type", "web_api")
        except (json.JSONDecodeError, KeyError):
            return "web_api", "web_api"

    def _extract_facts(self, text: str) -> dict:
        """事实提取（只提取不编造）"""
        prompt = FACT_EXTRACT_PROMPT.format(user_input=text[:6000])
        response = self.llm.chat(
            [Message(role="user", content=prompt)],
            temperature=0.1, max_tokens=2000
        )
        try:
            return self._parse_json(response.content)
        except json.JSONDecodeError:
            return {"entities": [], "operations": [], "rules": [],
                    "tech_preferences": {}, "raw_clues": []}


    def _extract_constraints(self, text: str) -> dict:
        prompt = CONSTRAINT_EXTRACT_PROMPT.format(user_input=text[:4000])
        response = self.llm.chat(
            [Message(role="user", content=prompt)], temperature=0.2, max_tokens=2000
        )
        try:
            r = self._parse_json(response.content)
            return {"must": r.get("must",[]), "should": r.get("should",[]), "may": r.get("may",[])}
        except:
            return {"must": [], "should": [], "may": []}

    def _check_completeness(self, facts: dict, intent: str) -> dict:
        """完整性检查"""
        blocking = []
        warnings = []

        # 意图不清
        if intent == "unclear":
            blocking.append({
                "severity": "blocking",
                "question": "你想做什么类型的项目？命令行工具、Web API还是代码库？"
            })

        # 零功能
        if len(facts.get("operations", [])) == 0:
            blocking.append({
                "severity": "blocking",
                "question": "请至少描述一个具体功能。例如'用户注册和登录'或'计算BMI'"
            })

        # 极简输入
        text_len = len(facts.get("raw_clues", []))
        if text_len < 30:
            warnings.append({
                "severity": "warning",
                "message": "需求非常简短，大量细节将被自动推断"
            })

        return {"blocking": blocking, "warnings": warnings}

    def _infer_and_complete(self, facts: dict, text: str, intent: str) -> dict:
        """补全推理"""
        prompt = INFER_PROMPT.format(
            facts=json.dumps(facts, ensure_ascii=False, indent=2),
            user_input=text[:3000],
            intent=intent
        )
        response = self.llm.chat(
            [Message(role="user", content=prompt)],
            temperature=0.3, max_tokens=4000
        )
        try:
            return self._parse_json(response.content)
        except json.JSONDecodeError:
            # 重试一次
            retry_prompt = f"你的上一次回复不是合法JSON。请重新输出严格JSON:\n{prompt}"
            response2 = self.llm.chat(
                [Message(role="user", content=retry_prompt)],
                temperature=0.1, max_tokens=4000
            )
            try:
                return self._parse_json(response2.content)
            except json.JSONDecodeError:
                return self._make_minimal_spec(text, intent)

    def _validate_and_fix(self, spec: dict, max_attempts: int = 3) -> dict:
        """Spec校验+修正循环"""
        for attempt in range(max_attempts):
            errors = self._validate_spec(spec)
            if not errors:
                return spec

            print(f"  [Phase 1] Spec校验失败 (attempt {attempt+1}): {errors}")
            fix_prompt = f"""你的Spec有错误，请修复:

错误: {json.dumps(errors, ensure_ascii=False)}
当前Spec: {json.dumps(spec, ensure_ascii=False, indent=2)}

请输出修复后的完整Spec JSON。"""

            response = self.llm.chat(
                [Message(role="user", content=fix_prompt)],
                temperature=0.1, max_tokens=4000
            )
            try:
                spec = self._parse_json(response.content)
            except json.JSONDecodeError:
                continue

        return spec


    def _validate_spec(self, spec: dict) -> list[str]:
        errors = []
        for f in ("meta", "data_models", "modules"):
            if f not in spec: errors.append(f"Missing: {f}")
        errors.extend(self._validate_models_deep(spec))
        errors.extend(self._validate_api_paths(spec))
        errors.extend(self._validate_constraints(spec))
        return errors

    def _validate_models_deep(self, spec: dict) -> list[str]:
        errors = []
        if "data_models" not in spec: return errors
        names = {m["name"] for m in spec["data_models"]}
        valid = {"str","int","float","bool","datetime","text","json"}
        for m in spec.get("data_models",[]):
            mn = m.get("name","?")
            fnames = set()
            for f in m.get("fields",[]):
                fn, ft = f.get("name","?"), f.get("type","")
                if ft and ft not in valid: errors.append(f"{mn}.{fn}: bad type {ft}")
                if fn in fnames: errors.append(f"{mn}.{fn}: duplicate")
                fnames.add(fn)
            for rel in m.get("relationships",[]):
                tgt = rel.get("target","")
                if tgt not in names: errors.append(f"{mn}.refs unknown {tgt}")
                rt = rel.get("type","")
                if rt not in ("one_to_one","one_to_many","many_to_many"): errors.append(f"{mn}: bad rel type {rt}")
        for m in spec.get("data_models",[]):
            for rel in m.get("relationships",[]):
                if rel.get("target") == m.get("name"): errors.append(f"{m['name']}: self-ref")
        return errors

    def _validate_api_paths(self, spec: dict) -> list[str]:
        errors = []
        valid = {"GET","POST","PUT","DELETE","PATCH","OPTIONS","HEAD"}
        seen = {}
        for mod in spec.get("modules",[]):
            for api in mod.get("apis",[]):
                m, p = api.get("method",""), api.get("path","")
                if m not in valid: errors.append(f"{mod.get('name','?')}: bad method {m}")
                if p:
                    k = (m,p)
                    if k in seen: errors.append(f"Conflict: {m} {p}")
                    seen[k] = mod.get("name","?")
        return errors

    def _validate_constraints(self, spec: dict) -> list[str]:
        errors = []
        c = spec.get("constraints",{})
        if not isinstance(c,dict): errors.append("constraints must be object")
        else:
            for k in ("must","should","may"):
                if k in c and not isinstance(c[k],list): errors.append(f"constraints.{k} must be array")
        return errors

    def _calculate_confidence(self, facts: dict, spec: dict) -> float:
        """计算置信度"""
        score = 0.5
        if facts.get("_low_confidence"):
            score -= 0.2
        if len(facts.get("entities", [])) > 0:
            score += 0.15
        if len(facts.get("operations", [])) > 0:
            score += 0.15
        if len(spec.get("constraints", {}).get("must", [])) > 0:
            score += 0.05
        if len(spec.get("data_models", [])) > 0:
            score += 0.1
        if len(spec.get("ambiguities", [])) == 0:
            score += 0.1
        return min(max(score, 0.1), 1.0)

    def _make_minimal_spec(self, text: str, intent: str) -> dict:
        """最小化Spec（LLM失败时的兜底）"""
        return {
            "meta": {
                "project_type": intent or "script",
                "language": "python",
                "framework": "argparse" if intent == "cli_tool" else "fastapi",
                "project_name": "generated_project",
                "confidence_score": 0.3,
                "description": text[:100],
                "confidence_score": 0.3,
            },
            "constraints": {"must":[],"should":[],"may":[]},
            "data_models": [],
            "modules": [{"name": "main", "description": text, "apis": []}],
            "business_rules": [],
            "assumptions": ["自动生成的最小化Spec（LLM解析失败后的兜底）"],
            "ambiguities": ["需要重新描述需求"],
        }

    @staticmethod
    def _parse_json(text: str) -> dict:
        """从LLM回复中提取JSON"""
        text = text.strip()
        # 移除Markdown代码块
        if text.startswith("```"):
            text = re.sub(r"^```\w*\n?", "", text)
            text = re.sub(r"\n?```$", "", text)
        return json.loads(text)
