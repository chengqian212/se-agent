"""LLM工厂 — 根据配置创建对应的LLM客户端"""
import os
import yaml
from pathlib import Path
from .client import LLMClient
from .deepseek import DeepSeekClient


class LLMFactory:
    """LLM客户端工厂

    使用方式:
        # 方式1: 直接用DeepSeek
        client = LLMFactory.create_deepseek()

        # 方式2: 从配置文件
        client = LLMFactory.from_config("config/default.yaml")

        # 方式3: 从环境变量自动检测
        client = LLMFactory.auto()
    """

    _registry = {
        "deepseek": DeepSeekClient,
        # 可扩展: "openai": OpenAIClient, "gemini": GeminiClient
    }

    @classmethod
    def register(cls, name: str, client_class: type):
        """注册新的LLM客户端类型"""
        cls._registry[name] = client_class

    @classmethod
    def create(cls, provider: str, **config) -> LLMClient:
        """根据provider名创建客户端"""
        if provider not in cls._registry:
            raise ValueError(
                f"不支持的LLM提供商: {provider}。"
                f"可用: {list(cls._registry.keys())}"
            )
        return cls._registry[provider](**config)

    @classmethod
    def create_deepseek(cls, **overrides) -> DeepSeekClient:
        """快速创建DeepSeek客户端"""
        return DeepSeekClient(**overrides)

    @classmethod
    def from_config(cls, config_path: str = None) -> LLMClient:
        """从YAML配置文件创建客户端"""
        if config_path is None:
            config_path = Path(__file__).parent.parent.parent / "config" / "default.yaml"

        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        llm_config = config.get("llm", {})
        provider = llm_config.get("provider", "deepseek")

        client_config = {
            "model": llm_config.get("model"),
        }

        # 只传有值的配置
        client_config = {k: v for k, v in client_config.items() if v is not None}

        return cls.create(provider, **client_config)

    @classmethod
    def auto(cls) -> LLMClient:
        """自动检测环境创建客户端

        优先级: DEEPSEEK_API_KEY > OPENAI_API_KEY > 报错
        """
        if os.environ.get("DEEPSEEK_API_KEY"):
            return cls.create_deepseek()

        if os.environ.get("OPENAI_API_KEY"):
            # 如果有OpenAI Key就用OpenAI（需注册OpenAIClient）
            from .openai_client import OpenAIClient
            return OpenAIClient()

        raise ValueError(
            "未检测到任何LLM API Key。请设置DEEPSEEK_API_KEY或OPENAI_API_KEY环境变量。"
        )
