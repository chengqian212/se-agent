# SE-Agent v3.0 新开发者入职指南

> 生成时间: 2026-06-10 | 基于源码分析

---

## 1. 项目整体架构

### 一句话定位

SE-Agent 是一个 **Agent-Augmented Pipeline**：用户用自然语言描述软件需求，系统自动完成需求理解 → 任务规划 → 代码生成 → 测试生成 → 沙箱执行 → 错误修复的完整闭环。

### 目录结构

```
agent1/
├── src/                        # 核心源码（所有逻辑在此）
│   ├── __main__.py              # 入口：python -m src
│   ├── cli.py                   # CLI 入口（argparse，6个子命令）
│   ├── pipeline.py              # Pipeline 调度器，串起 6 个 Phase
│   ├── context.py               # 共享上下文 + Token预算控制
│   ├── api.py                   # FastAPI Web 服务
│   ├── mcp_server.py            # MCP 协议暴露工具
│   ├── llm/                     # LLM 抽象层
│   │   ├── client.py            #   抽象基类（Message, LLMResponse, LLMClient）
│   │   ├── deepseek.py          #   DeepSeek 实现（OpenAI SDK 兼容）
│   │   ├── openai_client.py     #   OpenAI 实现
│   │   └── factory.py           #   工厂：auto() 自动选择
│   ├── phases/                  # 6 个 Pipeline 阶段
│   │   ├── phase1_understand.py #   Phase 1: 需求理解 → Spec JSON
│   │   ├── phase2_plan.py       #   Phase 2: 项目规划 → FilePlan 列表
│   │   ├── phase3_codegen.py    #   Phase 3: 代码生成 → 逐文件写入
│   │   ├── phase4_testgen.py    #   Phase 4: 测试生成 → 双源驱动
│   │   ├── phase5_sandbox.py    #   Phase 5: 沙箱执行 → pytest
│   │   └── phase6_fix.py        #   Phase 6: 修正循环 → 失败分析+修复
│   ├── tools/                   # 工具系统（LLM Function Calling）
│   │   ├── base.py              #   Tool 抽象基类
│   │   ├── file_tools.py        #   write_file / read_file / list_directory
│   │   ├── exec_tools.py        #   run_command / run_tests / pip_install
│   │   ├── code_tools.py        #   parse_ast / search_code
│   │   └── registry.py          #   ToolRegistry + Phase→Tools 映射
│   └── skills/                  # 内置 SKILL（领域知识注入）
│       └── registry.py          #   4 个内置 SKILL + 条件匹配
├── config/
│   └── default.yaml             # 默认配置（LLM、Pipeline、输出）
├── templates/                   # 项目模板
│   ├── web_api/manifest.yaml    #   FastAPI 项目模板
│   ├── cli_tool/manifest.yaml   #   CLI 工具模板
│   └── script/manifest.yaml     #   单脚本模板
├── benchmarks/
│   ├── cases.yaml               #   5 个基准测试用例（B1-B5）
│   └── harness.py               #   基准测试框架
├── tests/                       # 项目自身测试（当前为空）
├── docs/                        # 文档目录
├── output/                      # 生成的输出项目存放处
├── .env / .env.example          # API Key 配置
├── pyproject.toml               # 项目元数据 + 依赖声明
└── requirements.txt             # 依赖清单
```

### 程序入口

| 入口 | 位置 | 用途 |
|------|------|------|
| `python -m src` | `src/__main__.py` | Python 包入口 |
| `se-agent run "..."` | `src/cli.py:main()` | CLI 主入口 |
| `python -m src.cli run "..."` | `src/cli.py:cmd_run()` | 直接调用 CLI |
| `uvicorn` / `fastapi` | `src/api.py:create_app()` | Web API 入口 |

### Agent核心 / 测试的关系

这个项目本身就是 Agent 系统，没有传统前后端分离。对外提供三种界面：

- **CLI** (`src/cli.py`)：命令行交互
- **Web API** (`src/api.py`)：HTTP REST 接口
- **MCP Server** (`src/mcp_server.py`)：JSON-RPC 协议

Agent 核心逻辑全部在 `src/phases/` 中，测试模块 `tests/` 目前为空。

---

## 2. Agent 主流程

### 完整链路

```
用户输入 (自然语言)
    │
    ▼
┌──────────────────────────────┐
│ Phase 1: 需求理解              │  输出: SPEC.json
│ 形态识别→意图分类→事实提取      │
│ →完整性检查→补全推理→校验       │
└──────────────┬───────────────┘
               │
               ▼
┌──────────────────────────────┐
│ Phase 2: 项目规划              │  输出: FilePlan[]
│ 模板匹配→文件清单→拓扑排序      │
└──────────────┬───────────────┘
               │
               ▼
┌──────────────────────────────┐
│ Phase 3: 代码生成              │  输出: generated_files
│ template/spec_to_code/llm     │  逐文件Agent循环
│ 三种方式→write_file写入         │  依赖接口摘要注入
└──────────────┬───────────────┘
               │
               ▼
┌──────────────────────────────┐
│ Phase 4: 测试生成              │  输出: test_files
│ 源A: Spec→API集成测试          │  双源驱动
│ 源B: AST→代码单元测试          │  AST提取函数签名
└──────────────┬───────────────┘
               │
               ▼
┌──────────────────────────────┐
│ Phase 5: 沙箱执行              │  输出: ExecutionResult
│ venv隔离→pip install           │  (passed/failed/errors)
│ →pytest→解析输出               │  零LLM，纯工程
└──────────────┬───────────────┘
               │
          ┌────┴────┐
          │ 全部通过? │
          └────┬────┘
          Yes   │   No
           │    │
           ▼    ▼
        ✅结束  ┌──────────────────────────────┐
               │ Phase 6: 修正循环 (max 3轮)    │
               │ 分类失败→优先级排序→Agent修复   │
               │ →快照回退→重新测试             │
               └──────────────────────────────┘
```

### 中间数据传递

所有 Phase 通过 `PipelineContext` (`src/context.py`) 共享数据：

| 字段 | 产出Phase | 消费Phase |
|------|-----------|-----------|
| `ctx.spec` | Phase 1 | Phase 2,3,4,6 |
| `ctx.file_plans` | Phase 2 | Phase 3 |
| `ctx.generated_files` | Phase 3 | Phase 4 |
| `ctx.interfaces` | Phase 3 | Phase 4 |
| `ctx.test_files` | Phase 4 | Phase 5 |
| `ctx.execution_results` | Phase 5,6 | Phase 6,报告 |
| `ctx.fix_round` | Phase 6 | 报告 |
| `ctx.errors` | 各Phase | 报告 |

### 角色分工

系统采用 **Phase分工** 而非独立Agent角色：

- **需求分析** → Phase 1：两段式Prompt（事实提取+补全推理）
- **规划** → Phase 2：确定性模板匹配+拓扑排序（不调LLM）
- **编码** → Phase 3：LLM+Function Calling，逐文件Agent循环
- **测试** → Phase 4：LLM+Function Calling，双源Agent循环
- **执行** → Phase 5：subprocess隔离（不调LLM）
- **修复** → Phase 6：分类+Agent决策+快照回退

---

## 3. 代码生成与修改链路

### 三种生成方式

Phase 3 (`src/phases/phase3_codegen.py`) 由 `FilePlan.method` 决定：

| 方式 | method值 | 说明 | 适用场景 |
|------|----------|------|---------|
| 模板生成 | `"template"` | 内置函数硬编码生成 | auth.py, database.py, requirements.txt |
| Spec→代码 | `"spec_to_code"` | 从data_models确定性生成SQLAlchemy | models.py |
| LLM生成 | `"llm"` | Agent循环+Function Calling | 业务模块路由、CLI脚本 |

`_gen_models()` 是核心规则引擎：
```
Spec.data_models[*].fields[*] → Column(Type, constraints...)
Spec.data_models[*].relationships[*] → relationship()
```

### 文件写入

所有文件写入通过 `WriteFileTool` (`src/tools/file_tools.py`)：
- LLM 调用 `write_file(path, content)`
- 自动创建父目录
- **路径安全检查**：确保在workspace内

### 如何决定修改哪些文件

1. **Phase 2** 根据 `project_type` 从 `MANIFEST` 字典匹配文件清单
2. 每个 module 生成一个 LLM 文件
3. `_topological_sort()` 按依赖排序
4. **Phase 6** 从 pytest 输出正则提取失败文件 `r'(src/\\S+\\.py)'`

### 沙箱/回退机制

- **沙箱执行**(Phase 5): `tempfile.mkdtemp()` + venv + pytest，执行后自动清理
- **快照回退**(Phase 6): `_save_snapshot()` 复制 src，修复变差则 `_restore_snapshot()` 回退
- **无 diff/patch**：当前直接重写整个文件

---

## 4. 测试与自我修复链路

### 测试生成 (Phase 4)

双源驱动：
- **源A (Spec→行为测试)**：遍历 `spec.modules[*].apis[*]`，生成 httpx 集成测试
- **源B (代码→单元测试)**：AST 提取函数签名，每函数生成3类测试（正常/边界/异常）

### 测试执行 (Phase 5)

```python
sandbox = tempfile.mkdtemp()        # 创建沙箱
shutil.copytree(src, sandbox/src)   # 复制代码
subprocess.run(python -m venv venv) # 虚拟环境
pip install -r requirements.txt     # 安装依赖
pip install pytest httpx            # 安装测试工具
pytest tests/ -v --tb=short         # 运行测试
shutil.rmtree(sandbox)              # 清理
```

### 失败信息提取

`_parse_pytest_output()` 用正则解析：
- `passed/failed/errors` 计数
- 收集所有 `FAILED` 行到 `failures[]`

### 修复循环 (Phase 6)

```
for round in 1..max_fix_rounds (默认3):
    1. 保存快照
    2. 执行测试
    3. 全部通过 → 成功退出
    4. 否则:
       a. _classify_failures(): 分类
          syntax > import > type/attribute > assertion > other
       b. _prioritize(): 优先级排序
       c. 逐失败修复:
          - 提取文件路径（正则）
          - 构建 FIX_PROMPT（错误+代码+上下文）
          - LLM tool_call write_file 修复
       d. 检查是否更差（pass_rate下降>10%）
          → 回退快照，终止
```

### 终止条件

| 条件 | 结果 |
|------|------|
| `all_passed == True` | `status="success"` |
| 达到 max_fix_rounds | `status="partial"` |
| 修复后通过率下降>10% | 回退, `status="fix_exhausted"` |
| 无法解析失败 | `status="fix_exhausted"` |
| `--no-fix` | `status="tests_failed"` |

---

## 5. LLM 与工具调用

### 调用的大模型

| 模型 | 客户端类 | 配置 |
|------|---------|------|
| DeepSeek | `DeepSeekClient` | `DEEPSEEK_API_KEY` 环境变量 |
| OpenAI | `OpenAIClient` | `OPENAI_API_KEY` 环境变量 |

`LLMFactory.auto()` 优先级: `DEEPSEEK_API_KEY > OPENAI_API_KEY > 报错`
默认模型 deepseek-chat，可通过 config/default.yaml 或 .env 覆盖。
DeepSeek 通过 OpenAI SDK 调用 (base_url=https://api.deepseek.com)。

### Prompt模板位置

| Prompt | 位置 | 用途 |
|--------|------|------|
| `FACT_EXTRACT_PROMPT` | `phase1_understand.py` | 事实提取（只提取不编造） |
| `INFER_PROMPT` | `phase1_understand.py` | 补全推理（生成完整Spec） |
| `CODE_GEN_SYSTEM` | `phase3_codegen.py` | 代码生成系统指令（4种项目类型） |
| `TEST_GEN_PROMPT` | `phase4_testgen.py` | 测试生成系统指令 |
| `FIX_PROMPT` | `phase6_fix.py` | 错误修复指令 |

### Function Calling 组织

ToolRegistry (`src/tools/registry.py`) 管理9个Tool:
- **文件**: WriteFileTool, ReadFileTool, ListDirectoryTool
- **执行**: RunCommandTool, RunTestsTool, PipInstallTool
- **分析**: ParseASTTool, SearchCodeTool
- **交互**: AskUserTool, GetSpecTool

Phase→工具白名单:
```
understand: [read_file, ask_user, get_spec]
codegen:    [write_file, read_file, run_command, parse_ast, get_spec]
testgen:    [write_file, read_file, parse_ast, get_spec]
fix:        [read_file, write_file, search_code, run_command, run_tests, parse_ast, get_spec]
```

调用流程: `chat_with_tools()` → 执行 tool_calls → 追加结果到messages (当前仅1轮)

### 配置管理

| 层级 | 路径 | 内容 |
|------|------|------|
| 环境变量 | `.env` | API Key, Model |
| YAML配置 | `config/default.yaml` | llm, pipeline, output, logging |
| CLI缓存 | `~/.se-agent/config.json` | 用户配置 |

优先级: 环境变量 > 配置文件 > 默认值

---

## 6. 状态、记忆和日志

### 状态保存

- **PipelineContext** (`src/context.py`) — 内存对象，进程结束后丢失
- **SPEC.json** — 持久化到 `output/<timestamp>/SPEC.json`
- **REPORT.md** — 持久化到 `output/<timestamp>/REPORT.md`
- **CLI历史** — `~/.se-agent/history/` (JSON文件)
- **快照** — `output/<timestamp>/.snapshots/<id>/`

### 日志

- 配置文件声明 `logging.file: logs/se-agent.log`，但代码中未实际使用
- 实际输出通过 `print()` 到 stdout
- 错误记录到 `ctx.errors[]`

### Token追踪

每次LLM调用通过 `ctx.record_token_usage(usage, phase)` 记录。
成本估算按DeepSeek价格: 输入 $0.27/M tokens, 输出 $1.10/M tokens。

### 缺失机制

- **无上下文压缩**: 每次传完整Spec+源码
- **无memory/checkpoint**: 进程重启无法恢复
- **无trace系统**: 调试靠print

---

## 7. 运行方式

### 环境配置

```powershell
# 安装Python >= 3.10
python -m venv venv
.\\venv\\Scripts\\activate
pip install openai pyyaml loguru rich pytest pytest-json-report jinja2 fastapi uvicorn httpx

# 配置API Key
copy .env.example .env
# 编辑 .env 填入 DEEPSEEK_API_KEY
# 或: $env:DEEPSEEK_API_KEY = "sk-your-key"
```

### 常用命令

```bash
# 环境自检
python -m src.cli check

# 核心: 一键生成代码+测试
python -m src.cli run "写一个计算器"
python -m src.cli run "写一个TODO API" -v
python -m src.cli run "..." --dry-run       # 只生成Spec
python -m src.cli run "..." --no-fix        # 禁止修复
python -m src.cli run "..." --max-rounds 5  # 最大5轮修复
python -m src.cli run "..." --json          # JSON输出

# 只生成Spec
python -m src.cli spec "写一个博客系统" -o myspec.json

# 修复已有项目
python -m src.cli fix ./output/20260528_090851

# 基准测试
python -m src.cli benchmark --all
python -m src.cli benchmark -c B1
python -m src.cli benchmark --all --report

# Web API
python -m src.cli serve
python -m src.cli serve --port 3000

# 配置/历史
python -m src.cli config show
python -m src.cli history
python -m src.cli estimate "写一个电商系统"
```

### 完整Demo

```bash
# 1. 确保 .env 配置了 API Key
# 2. 运行简单用例
python -m src.cli run "写一个BMI计算器，输入身高(cm)和体重(kg)，输出BMI值和分类"
# 3. 查看输出
ls ./output/
cat ./output/<latest>/SPEC.json
cat ./output/<latest>/REPORT.md
# 4. 基准测试
python -m src.cli benchmark --all
```

---

## 8. 推荐阅读顺序

| # | 文件 | 重要性 |
|---|------|--------|
| 1 | `src/pipeline.py` | **必读第一文件**。Pipeline调度器，`Pipeline.run()` 是最清晰入口 |
| 2 | `src/context.py` | **必读第二文件**。PipelineContext是Phase间数据总线 |
| 3 | `src/phases/phase1_understand.py` | 需求理解核心。两段式Prompt+Spec校验 |
| 4 | `src/phases/phase2_plan.py` | 规划阶段。MANIFEST字典定义文件布局 |
| 5 | `src/phases/phase3_codegen.py` | 代码生成核心。三种方式+Agent循环 |
| 6 | `src/tools/registry.py` | 工具系统总线。PHASE_TOOLS映射是灵魂 |
| 7 | `src/llm/client.py` + `src/llm/deepseek.py` | LLM抽象层 |
| 8 | `src/phases/phase6_fix.py` | 修复循环。分类→修复→回退 |
| 9 | `src/phases/phase5_sandbox.py` | 沙箱执行。纯工程代码 |
| 10 | `src/phases/phase4_testgen.py` | 测试生成。双源驱动 |
| 11 | `src/cli.py` | CLI入口。对外接口组装 |
| 12 | `config/default.yaml` + `.env.example` | 配置体系 |

辅助: `src/tools/file_tools.py`, `src/api.py`, `src/skills/registry.py`, `benchmarks/cases.yaml`

---

## 9. 风险点和后续开发建议

### 易出Bug的7个风险点

| 风险点 | 位置 | 问题 |
|--------|------|------|
| LLM JSON解析失败 | `phase1_understand.py:_parse_json()` | LLM可能返回非JSON，重试不够鲁棒 |
| Spec校验不完整 | `phase1_understand.py:_validate_spec()` | 只检查顶层字段/实体引用/HTTP方法 |
| 代码生成质量不稳定 | `phase3_codegen.py:_agent_gen_file()` | 无代码审查，可能语法错误/导入缺失 |
| 测试覆盖不足 | `phase4_testgen.py` | AST忽略类方法，Spec测试只覆盖API |
| 修复循环可能退化 | `phase6_fix.py` | 快照阈值启发式，LLM可能反复改错 |
| 路径越界风险 | `file_tools.py` | workspace检查可能被符号链接绕过 |
| 沙箱清理残留 | `phase5_sandbox.py` | finally块可能留下临时文件 |

### 测试链路问题

- **隔离性**: 无法检测网络/文件系统副作用
- **超时**: 默认60s可能不够
- **质量**: 测试通过但不验证正确性
- **无回归**: 修复后不验证是否引入新bug

### 优化优先级

| 优先级 | 方向 | 理由 |
|--------|------|------|
| **P0** | 增加代码审查Phase | AST检查语法/导入/类型，避免Phase5才发现 |
| **P0** | 多轮Agent对话 | 改为循环直到LLM不再调工具 |
| **P1** | Spec校验增强 | JSON Schema/pydantic验证 |
| **P1** | 上下文压缩 | 自动摘要/截断避免丢失信息 |
| **P1** | 结构化日志 | loguru替换print |
| **P2** | Diff-based修复 | 减少token消耗和误改风险 |
| **P2** | Checkpoint/Resume | 支持中断恢复 |
| **P2** | 项目自身测试 | tests/目录为空 |
| **P3** | 多模型扩展 | Gemini/Claude客户端 |

---

## 附录：关键数据流图

```
┌─────────────────────────────────────────────────────────┐
│                  Pipeline.run(user_input)                │
│                                                          │
│  user_input ──→ Phase1 ──→ spec ──→ Phase2 ──→ plans   │
│                     │               │                    │
│                     │               ▼                    │
│                     │         ┌──────────┐               │
│                     │         │ FilePlan │               │
│                     │         │ .method  │── template    │
│                     │         │ .deps    │── spec2code   │
│                     │         └──────────┘── llm         │
│                     │               │                    │
│                     └──────→ Phase3 ──→ generated_files │
│                                  │                      │
│                                  ▼                      │
│                              Phase4 ──→ test_files      │
│                                  │                      │
│                                  ▼                      │
│                              Phase5 ──→ ExecResult      │
│                                  │                      │
│                             ┌────┴────┐                 │
│                             │ passed?  │                 │
│                             └────┬────┘                 │
│                             Yes   No                    │
│                              │    │                     │
│                              │    ▼                     │
│                              │  Phase6 ──→ fix x3       │
│                              │         │                │
│                              ▼         ▼                │
│                        ┌─────────────────┐              │
│                        │  REPORT.md + 结果│              │
│                        └─────────────────┘              │
└─────────────────────────────────────────────────────────┘
```
