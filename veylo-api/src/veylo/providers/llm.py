from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import json
from typing import Any

from openai import AsyncOpenAI

from veylo.core.config import Settings


class ModelUnavailableError(RuntimeError):
    """Raised when an explicitly requested model cannot satisfy requirements; never silently downgraded."""


@dataclass(frozen=True)
class ModelCapability:
    model_id: str
    provider: str  # openai | dashscope | apiyi
    supports_tools: bool = True
    supports_vision: bool = True


MODEL_CATALOG: dict[str, ModelCapability] = {
    "gpt-4.1": ModelCapability("gpt-4.1", "openai", True, True),
    "gpt-4.1-mini": ModelCapability("gpt-4.1-mini", "openai", True, True),
    "o3": ModelCapability("o3", "openai", True, True),
    "qwen-max": ModelCapability("qwen-max", "dashscope", True, True),
    "qwen-plus": ModelCapability("qwen-plus", "dashscope", True, True),
    "deepseek-r1-text": ModelCapability("deepseek-r1-text", "apiyi", True, False),
}


@dataclass
class LLMToolCall:
    call_id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    model_used: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    usage_known: bool = True


class LLMProvider(ABC):
    @abstractmethod
    async def sample(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model_preference: str,
        requires_vision: bool = False,
    ) -> LLMResponse:
        """Run one model sampling step."""


class OpenAICompatibleGateway(LLMProvider):
    """Real multi-provider OpenAI-compatible gateway (OpenAI GPT primary + DashScope + APIYi)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def resolve_model(self, model_preference: str, *, requires_vision: bool = False) -> tuple[str, str, str]:
        """Return (model_id, api_key, base_url). Raises ModelUnavailableError on mismatch."""
        if model_preference == "auto":
            if self.settings.openai_api_key:
                return self.settings.default_model, self.settings.openai_api_key, self.settings.openai_base_url
            if self.settings.dashscope_api_key:
                return "qwen-max", self.settings.dashscope_api_key, self.settings.dashscope_base_url
            if self.settings.apiyi_api_key:
                return self.settings.default_model, self.settings.apiyi_api_key, self.settings.apiyi_base_url
            raise ModelUnavailableError(
                "尚未配置任何可用的 LLM API Key（请在 veylo-api/.env 中配置 OPENAI_API_KEY）"
            )

        cap = MODEL_CATALOG.get(model_preference)
        if cap is None:
            # Allow custom OpenAI model IDs when OPENAI_API_KEY is present
            if self.settings.openai_api_key:
                return model_preference, self.settings.openai_api_key, self.settings.openai_base_url
            raise ModelUnavailableError(
                f"指定模型 '{model_preference}' 不可用且未配置 OPENAI_API_KEY，Veylo 不会静默替换模型。"
            )

        if requires_vision and not cap.supports_vision:
            raise ModelUnavailableError(
                f"指定模型 '{model_preference}' 不支持视觉/图像输入，Veylo 不会静默替换模型。"
            )

        if cap.provider == "openai":
            if not self.settings.openai_api_key:
                raise ModelUnavailableError(
                    f"指定模型 '{model_preference}' 需要配置 OPENAI_API_KEY，Veylo 不会静默替换模型。"
                )
            return cap.model_id, self.settings.openai_api_key, self.settings.openai_base_url

        if cap.provider == "dashscope":
            if not self.settings.dashscope_api_key:
                raise ModelUnavailableError(
                    f"指定模型 '{model_preference}' 需要配置 DASHSCOPE_API_KEY，Veylo 不会静默替换模型。"
                )
            return cap.model_id, self.settings.dashscope_api_key, self.settings.dashscope_base_url

        if not self.settings.apiyi_api_key:
            raise ModelUnavailableError(
                f"指定模型 '{model_preference}' 需要配置 APIYI_API_KEY，Veylo 不会静默替换模型。"
            )
        return cap.model_id, self.settings.apiyi_api_key, self.settings.apiyi_base_url

    async def sample(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model_preference: str,
        requires_vision: bool = False,
    ) -> LLMResponse:
        model_id, api_key, base_url = self.resolve_model(
            model_preference, requires_vision=requires_vision
        )
        client = AsyncOpenAI(api_key=api_key, base_url=base_url, max_retries=0, timeout=120)
        kwargs: dict[str, Any] = {
            "model": model_id,
            "messages": messages,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        if self.settings.output_limit:
            kwargs["max_completion_tokens" if model_id == "o3" else "max_tokens"] = self.settings.output_limit
        async with client:
            resp = await client.chat.completions.create(**kwargs)
        choice = resp.choices[0].message
        parsed_calls: list[LLMToolCall] = []
        if choice.tool_calls:
            for tc in choice.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {"_raw": tc.function.arguments}
                parsed_calls.append(
                    LLMToolCall(
                        call_id=tc.id,
                        name=tc.function.name,
                        arguments=args,
                    )
                )

        usage = resp.usage
        return LLMResponse(
            content=choice.content or "",
            tool_calls=parsed_calls,
            model_used=model_id,
            usage_known=usage is not None,
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
        )
