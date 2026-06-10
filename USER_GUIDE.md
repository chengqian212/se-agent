# SE-Agent v3.0 使用手册

> 基于大语言模型的软件工程智能体 — 组合B（实现+测试）
> 文档版本: 1.0 | 日期: 2026-05-28

---

## 目录

1. [项目简介](#1-项目简介)
2. [环境要求](#2-环境要求)
3. [安装部署](#3-安装部署)
4. [API Key 配置](#4-api-key-配置)
5. [命令速查](#5-命令速查)
6. [快速开始](#6-快速开始)
7. [详细命令说明](#7-详细命令说明)
8. [常见场景](#8-常见场景)
9. [输出产物说明](#9-输出产物说明)
10. [故障排除](#10-故障排除)
11. [开发与扩展](#11-开发与扩展)

---

## 1. 项目简介

SE-Agent 是一个 **Agent-Augmented Pipeline**：外层 Pipeline 保证流程不跑偏（6个Phase固定流转），内层 Agent 循环保证灵活决策（LLM自主观察→思考→工具调用→验证）。

**核心能力**：用户用自然语言描述需求 → Agent 自动理解 → 生成代码 → 生成测试 → 沙箱执行 → 验证 → 输出可运行的代码+测试报告。

```
用户: "写一个博客API"
  ↓
Phase 1: 需求理解 → 结构化Spec
Phase 2: 项目规划 → 文件清单
Phase 3: 代码生成 → 可运行代码
Phase 4: 测试生成 → pytest测试
Phase 5: 沙箱执行 → 测试结果
Phase 6: 修正循环 → 自动修复
  ↓
输出: src/ + tests/ + REPORT.md
```

---

## 2. 环境要求

| 依赖 | 最低版本 | 说明 |
|------|---------|------|
| Python | 3.10+ | 推荐 3.10 或 3.12 |
| pip | 23.0+ | Python包管理器 |
| 磁盘空间 | 2GB+ | 用于venv和缓存 |
| 网络 | 需访问 api.deepseek.com | LLM API调用 |
| DeepSeek API Key | — | 注册获取: https://platform.deepseek.com/api_keys |

**Python包依赖**（自动安装）：
```
openai>=1.0.0          # DeepSeek API调用（OpenAI SDK兼容）
pyyaml>=6.0            # 配置文件解析
loguru>=0.7            # 日志
rich>=13.0             # 终端美化（可选）
pytest>=7.0            # 测试框架
pytest-json-report     # 测试JSON报告
httpx>=0.25            # HTTP测试客户端
jinja2>=3.0            # 模板引擎（可选）
fastapi>=0.104         # Web API（serve命令）
uvicorn>=0.24          # ASGI服务器（serve命令）
```

---

## 3. 安装部署

### 3.1 克隆项目

```powershell
# PowerShell
cd E:\aagjmbzd\rjgc\se-agent-v3
```

### 3.2 创建虚拟环境（推荐）

```powershell
python -m venv venv
.\venv\Scripts\activate
```

### 3.3 安装依赖

```powershell
pip install openai pyyaml loguru rich pytest pytest-json-report httpx jinja2

# 如果需要 Web API
pip install fastapi uvicorn
```

### 3.4 验证安装

```powershell
python -m src.cli check
```

期望输出：
```
SE-Agent 环境检查

  ✅ Python版本: 3.10.11
  ✅ openai包: 2.38.0
  ✅ pyyaml包: 已安装
  ✅ pytest包: 9.0.3
  ✅ DEEPSEEK_API_KEY: sk-c1ed5...3768
  ✅ 磁盘空间: 118.0GB可用

✅ 环境就绪!
```

---

## 4. API Key 配置

### 方式A：环境变量（推荐，本会话有效）

```powershell
# PowerShell
$env:DEEPSEEK_API_KEY = "sk-c1ed5a5e4bdc4a0ba5541fca89e33768"

# 验证
python -m src.cli check
```

### 方式B：setup 向导（永久保存）

```powershell
python -m src.cli setup
```

交互流程：
```
SE-Agent 配置向导

DeepSeek API Key (回车跳过): sk-xxx
✅ API Key已保存

默认模型 (回车=deepseek-chat): [回车]
✅ 模型设为: deepseek-chat

测试API连接...
✅ 连接成功! 模型: deepseek-chat
```

配置保存位置：`~/.se-agent/config.json`

### 方式C：.env 文件

在项目根目录创建 `.env`：
```ini
DEEPSEEK_API_KEY=sk-c1ed5a5e4bdc4a0ba5541fca89e33768
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
```

### 方式D：config 命令

```powershell
python -m src.cli config set deepseek_api_key "sk-xxx"
python -m src.cli config set model "deepseek-chat"
python -m src.cli config show
```

### 已有配置

项目 `config/.env` 已预配置 API Key：
```
DEEPSEEK_API_KEY=sk-c1ed5a5e4bdc4a0ba5541fca89e33768
```

---

## 5. 命令速查

```
se-agent (python -m src.cli)

子命令:
  run         一键生成代码+测试 [★ 核心命令]
  spec        只生成需求Spec
  fix         修复已有项目
  benchmark   基准测试
  serve       启动Web API服务
  setup       首次配置向导
  config      配置管理 (show/get/set/reset)
  history     历史记录 (ls/show/retry/clean)
  check       环境诊断
  estimate    估算Token消耗
```

`run` 命令选项：
```
  -o, --output    输出目录
  -m, --model     指定模型
  -l, --language  语言 (默认python)
  -f, --framework 框架 (fastapi/flask/argparse)
  --no-fix        禁止自动修复
  --max-rounds    最大修复轮数 (默认3)
  --timeout       总超时秒数 (默认300)
  --dry-run       只生成Spec，不写代码
  -v, --verbose   详细输出 (-v/-vv)
  -q, --quiet     静默模式
  --json          JSON格式输出
```

---

## 6. 快速开始

### 6.1 最简单的用法

```powershell
# 1. 设置API Key（如果还没设置）
$env:DEEPSEEK_API_KEY = "sk-c1ed5a5e4bdc4a0ba5541fca89e33768"

# 2. 环境检查
python -m src.cli check

# 3. 生成你的第一个项目！
python -m src.cli run "写一个BMI计算器"
```

### 6.2 运行生成的代码

```powershell
# 查看输出目录
cd output\20260528_XXXXXX\

# CLI工具：直接运行
python src\main.py

# Web API：安装依赖后运行
pip install -r requirements.txt
python src\main.py
# 浏览器打开 http://localhost:8000/docs
```

### 6.3 运行测试

```powershell
cd output\20260528_XXXXXX\
pip install -r requirements.txt
pytest tests\ -v
```

---

## 7. 详细命令说明

### 7.1 `run` — 一键生成

```powershell
# 基础用法
python -m src.cli run "写一个计算器"

# 指定输出目录
python -m src.cli run "博客API" -o ./my-blog

# 指定框架
python -m src.cli run "TODO应用" -f fastapi

# 先看Spec再决定是否生成
python -m src.cli run "复杂需求" --dry-run

# 不要自动修复（快速原型）
python -m src.cli run "计算器" --no-fix

# JSON输出（给脚本用）
python -m src.cli run "计算器" --json

# 从文件读需求
python -m src.cli run "$(Get-Content requirements.md -Raw)"
```

### 7.2 `spec` — 只生成需求规格

```powershell
# 输出到终端
python -m src.cli spec "写一个博客API"

# 保存到文件
python -m src.cli spec "写一个博客API" -o blog_spec.json
```

### 7.3 `fix` — 修复已有项目

```powershell
# 修复生成的项目
python -m src.cli fix ./output/20260528_091551

# 指定修复轮数
python -m src.cli fix ./output/20260528_091551 --max-rounds 5
```

### 7.4 `benchmark` — 基准测试

```powershell
# 跑全部5个用例
python -m src.cli benchmark

# 只跑一个
python -m src.cli benchmark -c B1

# 输出报告文件
python -m src.cli benchmark --report
```

5个基准用例：
| ID | 名称 | 难度 | 类型 |
|----|------|------|------|
| B1 | BMI计算器 | 简单 | CLI工具 |
| B2 | 安全除法 | 简单 | 函数库 |
| B3 | TODO API | 中等 | Web API |
| B4 | 博客API | 中等 | Web API |
| B5 | 错误恢复 | 困难 | 文件处理 |

### 7.5 `serve` — Web API

```powershell
# 启动（默认 http://127.0.0.1:8000）
python -m src.cli serve

# 自定义端口
python -m src.cli serve -p 3000

# 访问API文档
# 浏览器打开 http://127.0.0.1:8000/docs
```

API端点：
```
GET  /health               健康检查
POST /api/v1/generate      代码生成 {"input": "需求描述"}
POST /api/v1/spec          只生成Spec {"input": "需求描述"}
POST /api/v1/estimate      估算Token  {"input": "需求描述"}
```

### 7.6 `setup` — 配置向导

```powershell
python -m src.cli setup
```

### 7.7 `config` — 配置管理

```powershell
# 查看所有配置
python -m src.cli config show

# 获取单项
python -m src.cli config get model

# 设置
python -m src.cli config set model "deepseek-chat"

# 重置
python -m src.cli config reset
```

### 7.8 `history` — 历史记录

```powershell
# 列出最近20条
python -m src.cli history ls

# 最近10条
python -m src.cli history ls -n 10

# 查看详情
python -m src.cli history show 1

# 清理所有记录
python -m src.cli history clean
```

### 7.9 `check` — 环境诊断

```powershell
python -m src.cli check
# 或
python -m src.cli doctor
```

### 7.10 `estimate` — 估算费用

```powershell
python -m src.cli estimate "写一个博客系统，支持用户注册登录和文章管理"
```

---

## 8. 常见场景

### 场景1：快速原型

```powershell
# 一条命令出结果
python -m src.cli run "写一个随机密码生成器，支持指定长度和字符类型" --no-fix

# 5-15秒后拿到可运行代码
cd output\[最新的]\
python src\main.py
```

### 场景2：Web API 开发

```powershell
python -m src.cli run "学生管理系统API：学生CRUD、课程CRUD、选课功能" -o ./student-api

cd student-api
pip install -r requirements.txt
python src\main.py
# 打开 http://localhost:8000/docs 查看和测试API
```

### 场景3：生成+修改+重新生成

```powershell
# 第一版
python -m src.cli run "博客API" -o ./blog

# 查看Spec
cat ./blog/SPEC.json

# 手动修改代码...
# 让Agent修复
python -m src.cli fix ./blog
```

### 场景4：对比不同模型

```powershell
# 用默认模型
python -m src.cli run "计算器" -o ./output_deepseek

# 用推理模型（如果配置了）
python -m src.cli run "计算器" -m deepseek-reasoner -o ./output_r1
```

### 场景5：批量基准测试

```powershell
# 跑全部用例，输出报告
python -m src.cli benchmark --report

# 报告保存为 benchmark_report_YYYYMMDD_HHMMSS.md
```

---

## 9. 输出产物说明

每次 `run` 命令会在 `output/` 下创建时间戳目录：

```
output/20260528_143001_blog_api/
├── SPEC.json                # Phase 1 产出的结构化需求规格
├── REPORT.md                # 自动生成的测试报告
├── README.md                # 项目使用说明
├── requirements.txt         # Python依赖
├── src/                     # 生成的源代码
│   ├── __init__.py
│   ├── main.py              # 入口文件
│   ├── database.py          # 数据库（Web API）
│   ├── models.py            # 数据模型
│   ├── auth.py              # 认证（Web API）
│   └── routers/             # API路由（Web API）
│       └── auth.py
├── tests/                   # 生成的测试
│   └── test_*.py
└── .snapshots/              # Phase 6 修正快照
```

### 产物说明

| 文件 | 何时生成 | 说明 |
|------|---------|------|
| `SPEC.json` | 总是 | 结构化的需求理解结果 |
| `REPORT.md` | 总是 | 包含Token/成本/测试结果 |
| `README.md` | 总是 | 项目运行说明 |
| `src/` | run + !dry-run | 源代码 |
| `tests/` | run + !dry-run | pytest测试 |
| `.snapshots/` | Phase 6 | 每次修复前的代码快照 |

---

## 10. 故障排除

### 10.1 API 连接失败

```
❌ API连接失败
```

**解决**：
```powershell
# 1. 检查Key是否设置
python -m src.cli check

# 2. 手动测试连接
$env:DEEPSEEK_API_KEY = "sk-xxx"
python -c "from src.llm.deepseek import DeepSeekClient; c=DeepSeekClient(); print(c.chat([type('M',(),{'role':'user','content':'hi'})()],max_tokens=10))"

# 3. 检查网络（需要能访问 api.deepseek.com）
curl https://api.deepseek.com/v1/models -H "Authorization: Bearer $env:DEEPSEEK_API_KEY"
```

### 10.2 生成的代码不能运行

**常见原因**：
1. 依赖未安装：`pip install -r requirements.txt`
2. 相对导入问题：CLI工具应该用 `python src/main.py`（不是 `python -m src.main`）
3. Web API需要先安装FastAPI等依赖

```powershell
# 在输出目录中
pip install -r requirements.txt
python src/main.py    # CLI工具
# 或
uvicorn src.main:app  # Web API
```

### 10.3 测试不通过

```powershell
# 1. 安装测试依赖
pip install -r requirements.txt

# 2. 手动运行测试
pytest tests/ -v

# 3. 让Agent修复
cd ../../
python -m src.cli fix ./output/[项目目录]
```

### 10.4 Token不足/超时

```powershell
# 增加超时
python -m src.cli run "需求" --timeout 600

# 减少修复轮数（更快）
python -m src.cli run "需求" --max-rounds 1

# 不修复（最快）
python -m src.cli run "需求" --no-fix
```

### 10.5 Python包缺失

```powershell
# 一次性安装所有依赖
pip install openai pyyaml loguru rich pytest pytest-json-report httpx jinja2 fastapi uvicorn
```

---

## 11. 开发与扩展

### 11.1 项目结构

```
se-agent-v3/
├── src/
│   ├── cli.py                 # CLI入口
│   ├── api.py                 # Web API (FastAPI)
│   ├── pipeline.py            # Pipeline调度器
│   ├── context.py             # 上下文管理
│   ├── mcp_server.py          # MCP协议Server
│   ├── phases/                # 6个Phase实现
│   │   ├── phase1_understand.py  # 需求理解
│   │   ├── phase2_plan.py        # 项目规划
│   │   ├── phase3_codegen.py     # 代码生成
│   │   ├── phase4_testgen.py     # 测试生成
│   │   ├── phase5_sandbox.py     # 沙箱执行
│   │   └── phase6_fix.py         # 修正循环
│   ├── llm/                   # LLM适配层
│   │   ├── client.py             # 抽象接口
│   │   ├── deepseek.py           # DeepSeek实现
│   │   ├── openai_client.py      # OpenAI实现
│   │   └── factory.py            # 工厂
│   ├── tools/                 # Tool系统
│   │   ├── base.py, file_tools.py, exec_tools.py, code_tools.py, registry.py
│   └── skills/                # SKILL系统
├── config/                    # 配置
├── benchmarks/                # 基准测试
├── templates/                 # 项目模板
└── output/                    # 生成产物
```

### 11.2 切换模型

```python
# 在代码中更换模型
from src.llm.deepseek import DeepSeekClient
client = DeepSeekClient(model="deepseek-chat")  # 或 deepseek-reasoner

# 或用OpenAI
from src.llm.openai_client import OpenAIClient
client = OpenAIClient(model="gpt-4o")
```

### 11.3 添加新工具

```python
# 1. 创建Tool子类
from src.tools.base import Tool

class MyTool(Tool):
    @property
    def name(self): return "my_tool"
    @property
    def description(self): return "我的工具"
    @property
    def schema(self): return {...}
    def execute(self, args): return "result"

# 2. 注册
from src.tools.registry import ToolRegistry
registry = ToolRegistry("./workspace")
registry.register(MyTool())
```

### 11.4 添加新项目模板

在 `src/phases/phase2_plan.py` 的 `MANIFEST` 中添加新类型：

```python
"my_type": {
    "base": [
        FilePlan("main.py", "入口", "llm"),
    ],
    "module_pattern": "{name}.py",
    "module_deps": [],
},
```

---

> **快速开始三步骤**：
> ```powershell
> $env:DEEPSEEK_API_KEY = "sk-c1ed5a5e4bdc4a0ba5541fca89e33768"
> python -m src.cli check
> python -m src.cli run "写一个计算器"
> ```