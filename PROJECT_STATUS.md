# SE-Agent v3.0 — 项目完成文档

> 生成时间: 2026-05-28
> 项目: 基于大语言模型的软件工程智能体 — 组合B（实现+测试）
> 位置: `E:\aagjmbzd\rjgc\se-agent-v3\`

---

## 项目概况

| 指标 | 数值 |
|------|------|
| Python文件 | 29个 |
| 代码总量 | 115.1KB |
| 架构模式 | Agent-Augmented Pipeline |
| LLM后端 | DeepSeek (OpenAI SDK兼容) |
| API Key | 已配置 `config/.env` |

## 模块清单

| # | 模块 | 文件 | 行数 | 核心功能 |
|---|------|------|------|---------|
| 1 | LLM适配层 | `src/llm/` (4文件) | ~300行 | 模型无关接口+DeepSeek/OpenAI实现+LLMFactory |
| 2 | Tool系统 | `src/tools/` (5文件) | ~450行 | 13个Tool+ToolRegistry+Phase工具分配 |
| 3 | 上下文管理 | `src/context.py` | ~120行 | PipelineContext+Token预算+接口摘要 |
| 4 | Phase 1 | `phase1_understand.py` | ~230行 | 两段式Agent循环→Spec JSON |
| 5 | Phase 2 | `phase2_plan.py` | ~130行 | 模板匹配+依赖拓扑排序 |
| 6 | Phase 3 | `phase3_codegen.py` | ~280行 | Agent逐文件循环+3种生成方式 |
| 7 | Phase 4 | `phase4_testgen.py` | ~130行 | 双源Agent循环(Spec+代码) |
| 8 | Phase 5 | `phase5_sandbox.py` | ~100行 | venv+subprocess隔离执行 |
| 9 | Phase 6 | `phase6_fix.py` | ~180行 | 分类修复+快照回退+Agent自主决策 |
| 10 | Pipeline | `src/pipeline.py` | ~160行 | 整合6Phase+报告生成 |
| 11 | CLI | `src/cli.py` | ~200行 | 6子命令(run/spec/benchmark/setup/check/serve) |
| 12 | Web API | `src/api.py` | ~100行 | FastAPI+/generate+/spec+/estimate |
| 13 | MCP Server | `src/mcp_server.py` | ~100行 | JSON-RPC MCP协议 |
| 14 | SKILL | `src/skills/registry.py` | ~80行 | 4个内置SKILL+条件匹配 |
| 15 | Harness | `benchmarks/harness.py` | ~100行 | 5用例+报告输出 |

## 快速启动

```bash
cd E:\aagjmbzd\rjgc\se-agent-v3

# 1. 安装依赖
pip install openai pyyaml loguru rich pytest jinja2 fastapi uvicorn httpx

# 2. 配置API Key (已配置在config/.env)
$env:DEEPSEEK_API_KEY = "sk-c1ed5a5e4bdc4a0ba5541fca89e33768"

# 3. 环境检查
python -m src.cli check

# 4. 运行!
python -m src.cli run "写一个BMI计算器，输入身高和体重，输出BMI和分类"

# 5. 基准测试
python -m src.cli benchmark

# 6. Web API
python -m src.cli serve
```

## 设计文档

- 完整设计方案: `E:\aagjmbzd\rjgc\组合B系统设计方案_终极版.md` (1493行, 54KB)

## 下一步

1. 安装Python依赖: `pip install openai pyyaml loguru rich pytest jinja2 fastapi uvicorn httpx`
2. 激活API Key环境变量
3. 运行 `python -m src.cli check` 验证环境
4. 运行 `python -m src.cli run "写一个计算器"` 测试Pipeline
