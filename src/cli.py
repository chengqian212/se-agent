"""SE-Agent CLI — 命令行入口 (v3.0 完整版)"""
import sys, os, json, argparse, shutil, glob, time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

HISTORY_DIR = os.path.join(str(Path.home()), ".se-agent", "history")
CONFIG_DIR = os.path.join(str(Path.home()), ".se-agent")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")


# ═══════════════════════════════════════════
# 辅助函数
# ═══════════════════════════════════════════

def _load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def _save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

def _save_history(result):
    os.makedirs(HISTORY_DIR, exist_ok=True)
    entry = {
        "timestamp": datetime.now().isoformat(),
        "status": result.get("status"),
        "task_id": result.get("task_id"),
        "output_dir": result.get("output_dir"),
        "total_tokens": result.get("total_tokens", 0),
        "total_cost": result.get("total_cost", 0),
        "duration_seconds": result.get("duration_seconds", 0),
        "errors": result.get("errors", []),
    }
    fname = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{result.get('task_id','')}.json"
    with open(os.path.join(HISTORY_DIR, fname), "w", encoding="utf-8") as f:
        json.dump(entry, f, ensure_ascii=False, indent=2)
    return fname


# ═══════════════════════════════════════════
# 命令实现
# ═══════════════════════════════════════════

def cmd_run(args):
    """核心: 一键生成代码+测试"""
    from src.pipeline import Pipeline

    user_input = args.input
    if not user_input:
        print("错误: 请提供需求描述")
        print("用法: se-agent run '写一个计算器'")
        return 1

    pipeline = Pipeline(
        output_base=args.output or "./output",
        max_fix_rounds=args.max_rounds or 3,
    )
    result = pipeline.run(
        user_input=user_input,
        interactive=not args.quiet,
        no_fix=args.no_fix,
        dry_run=args.dry_run,
    )

    _save_history(result)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.quiet:
        print(result.get("output_dir", ""))
    else:
        status = result.get("status", "unknown")
        if status == "success":
            print(f"\n✅ 成功! 输出: {result['output_dir']}")
        elif status == "partial":
            print(f"\n⚠️ 部分通过. 输出: {result['output_dir']}")
        else:
            print(f"\n❌ 失败: {result.get('errors', [])}")

    return 0 if result.get("status") == "success" else 1


def cmd_spec(args):
    """只生成Spec"""
    from src.llm.factory import LLMFactory
    from src.tools.registry import ToolRegistry
    from src.phases.phase1_understand import Phase1Understand
    from src.context import PipelineContext

    llm = LLMFactory.auto()
    tools = ToolRegistry("./output")
    ctx = PipelineContext(task_id=f"spec_{int(time.time())}", original_input=args.input)
    phase1 = Phase1Understand(llm, tools)
    spec = phase1.run(ctx, interactive=False)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=2)
        print(f"Spec已保存到: {args.output}")
    else:
        print(json.dumps(spec, ensure_ascii=False, indent=2))
    return 0


def cmd_fix(args):
    """修复已有项目"""
    from src.llm.factory import LLMFactory
    from src.tools.registry import ToolRegistry
    from src.context import PipelineContext
    from src.phases.phase6_fix import Phase6Fix

    project_dir = args.directory
    if not os.path.isdir(project_dir):
        print(f"错误: 目录不存在 - {project_dir}")
        return 1

    llm = LLMFactory.auto()
    tools = ToolRegistry(project_dir)
    ctx = PipelineContext(task_id=f"fix_{int(time.time())}", original_input="手动修复")
    ctx.spec = {}  # 无spec时的兜底

    # 尝试从SPEC.json加载
    spec_file = os.path.join(project_dir, "SPEC.json")
    if os.path.exists(spec_file):
        with open(spec_file, "r", encoding="utf-8") as f:
            ctx.spec = json.load(f)

    fixer = Phase6Fix(llm, tools, max_rounds=args.max_rounds or 3)
    result = fixer.run(ctx, project_dir)
    print(f"修复完成: {result['status']}, 通过率: {result.get('best_pass_rate', 0):.1%}")
    return 0 if result["status"] == "success" else 1


def cmd_benchmark(args):
    """基准测试"""
    from src.pipeline import Pipeline

    cases = [
        {"id": "B1", "name": "BMI计算器", "input": "写一个BMI计算器CLI工具，输入身高(cm)和体重(kg)，输出BMI值和分类(偏瘦/正常/偏胖/肥胖)"},
        {"id": "B2", "name": "除法函数", "input": "写一个安全除法函数safe_divide(a, b)，处理除数为零、非数字输入等异常"},
        {"id": "B3", "name": "TODO API", "input": "写一个TODO列表API，支持创建、查看、更新、删除任务，有标题、描述、优先级、截止日期"},
        {"id": "B4", "name": "博客API", "input": "博客系统后端API: 用户注册登录+JWT+发布文章+查看文章列表+编辑删除自己的文章"},
        {"id": "B5", "name": "错误恢复", "input": "文件处理工具: 读JSON配置，不存在则创建默认，格式错误则提示+恢复，权限不足则明确错误"},
    ]

    if args.case:
        cases = [c for c in cases if c["id"] == args.case]
        if not cases:
            print(f"未找到用例: {args.case}")
            return 1

    results = []
    for case in cases:
        print(f"\n{'='*50}\n  Benchmark: {case['id']} - {case['name']}\n{'='*50}")
        pipeline = Pipeline(output_base=f"./output/bench_{case['id']}")
        result = pipeline.run(case["input"], no_fix=False)
        results.append({**case, "result": result})

    # 报告
    print(f"\n{'='*65}\n  SE-Agent Benchmark Report\n{'='*65}")
    print(f"{'ID':4} {'Name':10} {'Status':8} {'Tokens':8} {'Cost':8} {'Time':8} {'Fix':5}")
    print(f"{'-'*55}")
    total_tokens, total_cost, passed = 0, 0, 0
    for r in results:
        res = r["result"]
        s = "✅" if res["status"] == "success" else ("⚠️" if res["status"] == "partial" else "❌")
        tk = res.get("total_tokens", 0); ct = res.get("total_cost", 0)
        dr = res.get("duration_seconds", 0); fr = res.get("fix_rounds", 0)
        total_tokens += tk; total_cost += ct
        if res["status"] == "success": passed += 1
        print(f"{r['id']:4} {r['name']:10} {s:8} {tk:>6}  ${ct:.4f}  {dr:.1f}s  {fr}")
    print(f"{'-'*55}")
    print(f"Total: {passed}/{len(results)} | {total_tokens} tokens | ${total_cost:.4f}")

    if args.report:
        report_path = f"benchmark_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(f"# SE-Agent Benchmark Report\n\n")
            f.write(f"| ID | Name | Status | Tokens | Cost | Time | Fix Rounds |\n")
            f.write(f"|----|------|--------|--------|------|------|------------|\n")
            for r in results:
                res = r["result"]
                f.write(f"| {r['id']} | {r['name']} | {res['status']} | "
                        f"{res.get('total_tokens',0)} | ${res.get('total_cost',0):.4f} | "
                        f"{res.get('duration_seconds',0):.1f}s | {res.get('fix_rounds',0)} |\n")
            f.write(f"\n**Total: {passed}/{len(results)} | {total_tokens} tokens | ${total_cost:.4f}**\n")
        print(f"\n报告已保存: {report_path}")
    return 0


def cmd_check(args):
    """环境诊断"""
    import platform
    print("SE-Agent 环境检查\n")
    checks = []

    py_ver = platform.python_version()
    checks.append(("Python版本", py_ver >= "3.10", py_ver))

    try:
        import openai; checks.append(("openai包", True, openai.__version__))
    except ImportError:
        checks.append(("openai包", False, "未安装 - pip install openai"))

    try:
        import yaml; checks.append(("pyyaml包", True, "已安装"))
    except ImportError:
        checks.append(("pyyaml包", False, "未安装 - pip install pyyaml"))

    try:
        import pytest; checks.append(("pytest包", True, pytest.__version__))
    except ImportError:
        checks.append(("pytest包", False, "未安装 - pip install pytest"))

    key = os.environ.get("DEEPSEEK_API_KEY")
    checks.append(("DEEPSEEK_API_KEY", bool(key),
                   f"{key[:8]}...{key[-4:]}" if key and len(key) > 12 else ("已设置" if key else "未设置")))

    gb = shutil.disk_usage(".").free / (1024**3)
    checks.append(("磁盘空间", gb > 1, f"{gb:.1f}GB"))

    all_ok = True
    for name, ok, detail in checks:
        s = "✅" if ok else "❌"
        if not ok: all_ok = False
        print(f"  {s} {name}: {detail}")

    if all_ok: print("\n✅ 环境就绪!")
    else: print("\n❌ 有问题需要修复")
    return 0 if all_ok else 1


def cmd_setup(args):
    """首次配置"""
    print("SE-Agent 配置向导\n")
    key = input("DeepSeek API Key (回车跳过): ").strip()
    if key:
        os.environ["DEEPSEEK_API_KEY"] = key
        cfg = _load_config()
        cfg["deepseek_api_key"] = key
        _save_config(cfg)
        print("✅ API Key已保存")

    model = input("默认模型 (回车=deepseek-chat): ").strip()
    if model:
        cfg = _load_config()
        cfg["model"] = model
        _save_config(cfg)
        print(f"✅ 模型设为: {model}")

    print("\n测试API连接...")
    try:
        from src.llm.deepseek import DeepSeekClient
        client = DeepSeekClient(api_key=key) if key else DeepSeekClient()
        resp = client.chat([type("Message", (), {"role": "user", "content": "hi"})()], max_tokens=10)
        print(f"✅ 连接成功! 模型: {resp.model}")
    except Exception as e:
        print(f"❌ 连接失败: {e}")

    print("\n配置完成! se-agent run '需求' 开始生成。")
    return 0


def cmd_config(args):
    """配置管理"""
    cfg = _load_config()

    if args.action == "show":
        if cfg:
            print(json.dumps(cfg, ensure_ascii=False, indent=2))
        else:
            print("{}")
    elif args.action == "get":
        val = cfg.get(args.key, "未设置")
        print(f"{args.key} = {val}")
    elif args.action == "set":
        cfg[args.key] = args.value
        _save_config(cfg)
        print(f"✅ {args.key} = {args.value}")
    elif args.action == "reset":
        if os.path.exists(CONFIG_FILE):
            os.remove(CONFIG_FILE)
        print("✅ 配置已重置")
    return 0


def cmd_history(args):
    """历史记录"""
    if args.action == "ls" or args.action == "list":
        if not os.path.isdir(HISTORY_DIR):
            print("暂无历史记录")
            return 0
        files = sorted(glob.glob(os.path.join(HISTORY_DIR, "*.json")), reverse=True)
        limit = args.limit or 20
        print(f"{'#':3} {'时间':20} {'状态':8} {'Tokens':8} {'Cost':8} {'耗时':8}")
        print("-" * 60)
        for i, f in enumerate(files[:limit]):
            with open(f, "r", encoding="utf-8") as fh:
                entry = json.load(fh)
            ts = entry.get("timestamp", "")[:19]
            st = entry.get("status", "?")
            s = "✅" if st == "success" else ("⚠️" if st == "partial" else "❌")
            print(f"{i+1:3} {ts:20} {s:8} {entry.get('total_tokens',0):>6}  "
                  f"${entry.get('total_cost',0):.4f}  {entry.get('duration_seconds',0):.1f}s")
        print(f"\n共 {len(files)} 条记录")

    elif args.action == "show":
        files = sorted(glob.glob(os.path.join(HISTORY_DIR, "*.json")), reverse=True)
        idx = args.id - 1 if args.id else 0
        if 0 <= idx < len(files):
            with open(files[idx], "r", encoding="utf-8") as f:
                print(json.dumps(json.load(f), ensure_ascii=False, indent=2))
        else:
            print(f"记录 #{args.id} 不存在")

    elif args.action == "retry":
        files = sorted(glob.glob(os.path.join(HISTORY_DIR, "*.json")), reverse=True)
        idx = args.id - 1 if args.id else 0
        if 0 <= idx < len(files):
            print(f"⚠️ retry功能需要原始输入，暂不支持。请手动重新运行。")
        else:
            print(f"记录 #{args.id} 不存在")

    elif args.action == "clean":
        count = 0
        if os.path.isdir(HISTORY_DIR):
            for f in glob.glob(os.path.join(HISTORY_DIR, "*.json")):
                os.remove(f); count += 1
        print(f"已清理 {count} 条记录")
    return 0


def cmd_estimate(args):
    """估算Token消耗"""
    text = args.input
    if not text:
        print("请提供需求描述")
        return 1
    # 粗略估算: 中文每字~1.5 token, 多次调用约4x
    input_tokens = int(len(text) * 1.5)
    total = input_tokens * 4
    cost_deepseek = total * 0.27 / 1_000_000  # DeepSeek输入价
    print(f"输入长度: {len(text)} 字符")
    print(f"估算Token: ~{total} (含多轮调用)")
    print(f"估算成本: ~${cost_deepseek:.6f} (DeepSeek)")
    print(f"注: 实际消耗取决于LLM推理轮次和代码长度")
    return 0


def cmd_serve(args):
    """启动Web API"""
    try:
        from src.api import create_app
        import uvicorn
        app = create_app()
        print(f"SE-Agent API 启动: http://{args.host or '127.0.0.1'}:{args.port or 8000}")
        print(f"文档: http://{args.host or '127.0.0.1'}:{args.port or 8000}/docs")
        uvicorn.run(app, host=args.host or "127.0.0.1", port=int(args.port or 8000))
    except ImportError:
        print("需要安装: pip install fastapi uvicorn")
        return 1


# ═══════════════════════════════════════════
# main
# ═══════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="SE-Agent: 基于大语言模型的软件工程智能体", prog="se-agent")
    sub = parser.add_subparsers(dest="command", help="子命令")

    # run — 核心命令
    p = sub.add_parser("run", help="一键生成代码+测试")
    p.add_argument("input", nargs="?", help="需求描述")
    p.add_argument("-o", "--output", help="输出目录")
    p.add_argument("-m", "--model", help="指定模型")
    p.add_argument("-l", "--language", default="python", help="语言(默认python)")
    p.add_argument("-f", "--framework", help="框架(fastapi/flask/argparse)")
    p.add_argument("--no-fix", action="store_true", help="禁止自动修复")
    p.add_argument("--max-rounds", type=int, default=3, help="最大修复轮数")
    p.add_argument("--timeout", type=int, default=300, help="总超时秒数")
    p.add_argument("--dry-run", action="store_true", help="只生成Spec")
    p.add_argument("-v", "--verbose", action="count", default=0, help="详细输出(-v/-vv)")
    p.add_argument("-q", "--quiet", action="store_true", help="静默")
    p.add_argument("--json", action="store_true", help="JSON输出")

    # spec
    p = sub.add_parser("spec", help="只生成需求Spec")
    p.add_argument("input", help="需求描述")
    p.add_argument("-o", "--output", help="输出路径")

    # fix
    p = sub.add_parser("fix", help="修复已有项目")
    p.add_argument("directory", help="项目目录")
    p.add_argument("--max-rounds", type=int, default=3, help="最大修复轮数")

    # benchmark
    p = sub.add_parser("benchmark", aliases=["bench"], help="基准测试")
    p.add_argument("-c", "--case", help="指定用例(B1-B5)")
    p.add_argument("--all", action="store_true", help="全部用例")
    p.add_argument("--report", action="store_true", help="输出Markdown报告")

    # serve
    p = sub.add_parser("serve", help="启动Web API")
    p.add_argument("-p", "--port", default=8000, help="端口")
    p.add_argument("--host", default="127.0.0.1", help="地址")

    # setup
    sub.add_parser("setup", help="首次配置向导")

    # config
    p = sub.add_parser("config", help="配置管理")
    p.add_argument("action", nargs="?", default="show",
                   choices=["show", "get", "set", "reset"], help="操作")
    p.add_argument("key", nargs="?", help="配置项")
    p.add_argument("value", nargs="?", help="配置值")

    # history
    p = sub.add_parser("history", aliases=["hist"], help="历史记录")
    p.add_argument("action", nargs="?", default="ls",
                   choices=["ls", "list", "show", "retry", "clean"], help="操作")
    p.add_argument("id", nargs="?", type=int, help="记录ID")
    p.add_argument("-n", "--limit", type=int, default=20, help="显示条数")

    # check
    sub.add_parser("check", aliases=["doctor"], help="环境诊断")

    # estimate
    p = sub.add_parser("estimate", help="估算Token消耗")
    p.add_argument("input", nargs="?", help="需求描述")

    # version
    parser.add_argument("--version", "-V", action="version", version="se-agent v3.0.0")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 0

    handlers = {
        "run": cmd_run, "spec": cmd_spec, "fix": cmd_fix,
        "benchmark": cmd_benchmark, "bench": cmd_benchmark,
        "serve": cmd_serve, "setup": cmd_setup,
        "config": cmd_config, "history": cmd_history, "hist": cmd_history,
        "check": cmd_check, "doctor": cmd_check, "estimate": cmd_estimate,
    }

    handler = handlers.get(args.command)
    if handler:
        return handler(args)
    print(f"未知命令: {args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())