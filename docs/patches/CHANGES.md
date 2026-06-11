# SE-Agent v3.1 — 长需求正确率提升改动说明

> 生成时间: 2026-06-11 | 改动文件: 6个 | 新增文件: 1个

---

## 改动概览

| 文件 | 操作 | 改动要点 |
|------|------|---------|
| `src/phases/phase1_understand.py` | 重写 | 约束抽取 + Schema深度校验 + 歧义追问 |
| `src/phases/phase3_codegen.py` | 增强 | 语法检查升级为代码质量检查 + 分级Spec注入 + 约束注入 |
| `src/phases/phase35_review.py` | **新增** | Phase 3.5 静态代码审查门（零LLM成本） |
| `src/phases/phase4_testgen.py` | 增强 | 3次重试循环 + 语法检查 + 对话上下文累积 |
| `src/phases/phase6_fix.py` | 增强 | 内层3次重试 + 语法检查 + 行号精确定位 |
| `src/pipeline.py` | 更新 | 串联Phase 3.5 + 版本号v3.1 |

---

## 1. Phase 1 — 需求理解增强

### 新增：约束抽取
- 新增 `CONSTRAINT_EXTRACT_PROMPT`：单独一轮LLM调用提取 MUST/SHOULD/MAY 三级约束
- 新增 `_extract_constraints()` 方法
- Spec JSON 新增 `constraints` 字段
- 置信度计算加入约束权重

### 增强：Spec深度校验
- `_validate_spec()` 拆分为三个子方法：
  - `_validate_models_deep()`：字段类型校验、字段名重复检测、关系类型校验
  - `_validate_api_paths()`：路径冲突检测、HTTP方法校验
  - `_validate_constraints()`：约束结构校验
- 新增自引用关系检测

---

## 2. Phase 3 — 代码生成增强

### 升级：语法检查 → 代码质量检查
- `_check_syntax()` → `_check_code_quality()`
- 检查项：compile() 语法 + AST解析 + 裸pass反模式

### 新增：分级Spec注入
- models.py → 只注入 `spec.data_models`
- routers/*.py → 注入 `spec.apis + data_models` 摘要
- 其他 → 注入 `spec.meta` 摘要
- **不再使用 [:2000] 粗暴截断**

### 新增：约束注入
- 从 `spec.constraints.must` 提取硬约束，以 checklist 形式注入 system prompt

---

## 3. Phase 3.5 — 静态代码审查门（新增）

### 零LLM成本，纯静态分析

检查项：
1. 语法检查：compile() 验证
2. 导入存在性：检查相对导入的目标文件
3. 反模式检测：TODO占位符、裸pass、裸except
4. Spec覆盖度：路由文件是否实现了声明的API

### 失败处理
- 不通过 → 自动调用 Phase 3 的 `_agent_gen_file` 重试

---

## 4. Phase 4 — 测试生成加固

- `_gen_spec_tests()` 和 `_gen_unit_tests()` 都加入 `for attempt in range(3)` 循环
- 新增 `_check_test_syntax()`：compile() 验证测试代码
- 失败后追加反馈到 messages，LLM 能看到上下文

---

## 5. Phase 6 — 修复闭环加固

- `_attempt_fix()` 内部新增 `for attempt in range(3)` 循环
- 修复后语法检查 → 不通过则追加反馈 → 重试
- `_classify_failures()` 用正则提取 pytest 行号
- 构建 Prompt 时包含错误行附近上下文

---

## 完整链路 (v3.1)

```
用户长需求
    │
    ▼
Phase 1 (增强) ──→ 约束抽取 + Schema深度校验
    │
    ▼
Phase 2 ──→ FilePlan[]
    │
    ▼
Phase 3 (增强) ──→ 3次重试 + 代码质量检查 + 分级注入 + 约束注入
    │
    ▼
Phase 3.5 (新增) ──→ 静态审查 ──→ 失败 → 重试Phase 3
    │                     通过 ↓
    ▼
Phase 4 (增强) ──→ 3次重试 + 语法检查
    │
    ▼
Phase 5 ──→ 沙箱执行
    │
    └── 失败 → Phase 6 (增强) ──→ 外层3轮 + 内层3次重试 + 行号定位
```

---

## 部署方法

```powershell
cd "D:\Qian_Cheng\Documents\Assignment3\软工课设\agent1"
.\docs\patches\deploy.ps1
```

或手动复制6个文件：

```powershell
copy docs\patches\phase1_understand.py src\phases\phase1_understand.py
copy docs\patches\phase3_codegen.py     src\phases\phase3_codegen.py
copy docs\patches\phase35_review.py     src\phases\phase35_review.py
copy docs\patches\phase4_testgen.py     src\phases\phase4_testgen.py
copy docs\patches\phase6_fix.py         src\phases\phase6_fix.py
copy docs\patches\pipeline.py           src\pipeline.py
```

验证：
```bash
python -m src.cli check
python -m src.cli run "写一个BMI计算器" --dry-run
```
