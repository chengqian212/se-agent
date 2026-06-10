"""SE-Agent Web API — FastAPI服务"""
import json, time, os
from pathlib import Path


def create_app():
    """创建FastAPI应用"""
    try:
        from fastapi import FastAPI, HTTPException
        from fastapi.middleware.cors import CORSMiddleware
        from pydantic import BaseModel
    except ImportError:
        print("需要安装: pip install fastapi uvicorn pydantic")
        raise

    app = FastAPI(
        title="SE-Agent API",
        description="基于大语言模型的软件工程智能体 — 组合B",
        version="3.0.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    class GenerateRequest(BaseModel):
        input: str
        no_fix: bool = False
        max_rounds: int = 3

    class GenerateResponse(BaseModel):
        task_id: str
        status: str
        output_dir: str
        files: list[str]
        test_files: list[str]
        total_tokens: int
        total_cost: float
        duration_seconds: float
        errors: list = []

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "3.0.0"}

    @app.post("/api/v1/generate")
    def generate(req: GenerateRequest):
        from src.pipeline import Pipeline

        pipeline = Pipeline()
        result = pipeline.run(
            user_input=req.input,
            no_fix=req.no_fix,
        )
        return GenerateResponse(**result)

    @app.post("/api/v1/spec")
    def spec(req: GenerateRequest):
        from src.llm.factory import LLMFactory
        from src.tools.registry import ToolRegistry
        from src.phases.phase1_understand import Phase1Understand
        from src.context import PipelineContext

        llm = LLMFactory.auto()
        tools = ToolRegistry("./output")
        ctx = PipelineContext(
            task_id=f"spec_{int(time.time())}",
            original_input=req.input,
        )
        phase1 = Phase1Understand(llm, tools)
        spec_result = phase1.run(ctx)
        return {"spec": spec_result}

    @app.post("/api/v1/estimate")
    def estimate(req: GenerateRequest):
        """估算Token消耗"""
        # 粗略估算: 输入字数 * 2 = tokens
        input_tokens = len(req.input) * 2
        estimated_total = input_tokens * 4  # 输入+推理+输出+修复
        cost = estimated_total * 0.27 / 1_000_000  # DeepSeek价格
        return {
            "input_length": len(req.input),
            "estimated_tokens": estimated_total,
            "estimated_cost": round(cost, 6),
            "currency": "USD",
        }

    return app


if __name__ == "__main__":
    import uvicorn
    app = create_app()
    uvicorn.run(app, host="127.0.0.1", port=8000)
