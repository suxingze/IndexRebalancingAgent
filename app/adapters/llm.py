from __future__ import annotations

import json
import os
import re
from decimal import Decimal
from typing import Any, Protocol
from urllib import request
from urllib.error import HTTPError, URLError

from app.schemas.models import ConstraintSpec, TaskRequest


class IntentParser(Protocol):
    last_parse_metadata: dict[str, Any]

    def parse(self, instruction: str, portfolio_id: str, as_of_date: str) -> TaskRequest: ...


class BaseIntentParser:
    def __init__(self) -> None:
        self.last_parse_metadata: dict[str, Any] = {}


class RegexIntentParser(BaseIntentParser):
    """Rule-based fallback parser for deterministic local runs."""

    INDEX_ALIASES = {
        "沪深300": "CSI300",
        "沪深 300": "CSI300",
        "中证500": "CSI500",
        "中证 500": "CSI500",
        "CSI300": "CSI300",
        "CSI 300": "CSI300",
        "CSI500": "CSI500",
        "CSI 500": "CSI500",
    }

    def parse(self, instruction: str, portfolio_id: str, as_of_date: str) -> TaskRequest:
        index_id = self._extract_index_id(instruction)
        constraints = self._extract_constraints(instruction)
        self.last_parse_metadata = {
            "parser": "regex_rule_parser",
            "mode": "rule",
            "index_id": index_id,
        }
        return TaskRequest(
            portfolio_id=portfolio_id,
            as_of_date=as_of_date,
            instruction=instruction,
            index_id=index_id,
            constraints=constraints,
        )

    def _extract_index_id(self, instruction: str) -> str:
        for alias, index_id in self.INDEX_ALIASES.items():
            if alias.lower() in instruction.lower():
                return index_id
        raise ValueError("Unable to determine target index from instruction.")

    def _extract_constraints(self, instruction: str) -> ConstraintSpec:
        exposure = Decimal("0.08")
        lot_size = 100
        max_order_value = None

        exposure_match = re.search(r"单票敞口(?:不超过|<=?)\s*(\d+(?:\.\d+)?)\s*[%％]", instruction)
        if exposure_match:
            exposure = Decimal(exposure_match.group(1)) / Decimal("100")

        lot_match = re.search(r"最小交易单位(?:为)?\s*(\d+)", instruction)
        if lot_match:
            lot_size = int(lot_match.group(1))

        order_value_match = re.search(r"单笔金额(?:不超过|<=?)\s*(\d+(?:\.\d+)?)", instruction)
        if order_value_match:
            max_order_value = Decimal(order_value_match.group(1))

        return ConstraintSpec(
            max_single_name_exposure=exposure,
            max_order_value=max_order_value,
            min_lot_size=lot_size,
        )


class IntentPromptBuilder:
    def build(self, instruction: str, portfolio_id: str, as_of_date: str) -> list[dict[str, str]]:
        return [
            {
                "role": "system",
                "content": (
                    "You extract trading-task intent into strict JSON only. "
                    "Return one JSON object and no markdown."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Parse the following portfolio rebalancing instruction into JSON with these keys only: "
                    "index_id, max_single_name_exposure, max_order_value, min_lot_size. "
                    "Use index_id in {CSI300, CSI500}. "
                    "Represent percentages as decimals, for example 8% => 0.08. "
                    "If a value is missing, use defaults: max_single_name_exposure=0.08, "
                    "max_order_value=null, min_lot_size=100. "
                    f"Portfolio={portfolio_id}; as_of_date={as_of_date}; instruction={instruction}"
                ),
            },
        ]


class ChatCompletionProvider(Protocol):
    def create_chat_completion(self, messages: list[dict[str, str]]) -> dict[str, Any]: ...


class OpenAICompatibleChatProvider:
    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: int = 30,
        http_post=None,
    ) -> None:
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.http_post = http_post or self._default_http_post

    def create_chat_completion(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        return self.http_post(
            url=f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            payload=payload,
            timeout_seconds=self.timeout_seconds,
        )

    @staticmethod
    def _default_http_post(
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: int,
    ) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(url=url, data=data, headers=headers, method="POST")
        try:
            with request.urlopen(req, timeout=timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"LLM API HTTP {exc.code}: {body}") from exc
        except URLError as exc:
            raise RuntimeError(f"LLM API connection failed: {exc.reason}") from exc


class IntentResponseParser:
    @staticmethod
    def parse_content(content: str) -> dict[str, Any]:
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", content, flags=re.DOTALL)
            if not match:
                raise ValueError("LLM response did not contain a valid JSON object.")
            return json.loads(match.group(0))

    def build_task_request(
        self,
        parsed_payload: dict[str, Any],
        instruction: str,
        portfolio_id: str,
        as_of_date: str,
    ) -> TaskRequest:
        return TaskRequest(
            portfolio_id=portfolio_id,
            as_of_date=as_of_date,
            instruction=instruction,
            index_id=parsed_payload["index_id"],
            constraints=ConstraintSpec(
                max_single_name_exposure=Decimal(str(parsed_payload.get("max_single_name_exposure", "0.08"))),
                max_order_value=(
                    Decimal(str(parsed_payload["max_order_value"]))
                    if parsed_payload.get("max_order_value") is not None
                    else None
                ),
                min_lot_size=int(parsed_payload.get("min_lot_size", 100)),
            ),
        )


class OpenAICompatibleIntentParser(BaseIntentParser):
    """LLM-backed parser using a provider, prompt builder, and response parser."""

    def __init__(
        self,
        provider: OpenAICompatibleChatProvider,
        prompt_builder: IntentPromptBuilder | None = None,
        response_parser: IntentResponseParser | None = None,
    ) -> None:
        super().__init__()
        self.provider = provider
        self.prompt_builder = prompt_builder or IntentPromptBuilder()
        self.response_parser = response_parser or IntentResponseParser()

    def parse(self, instruction: str, portfolio_id: str, as_of_date: str) -> TaskRequest:
        messages = self.prompt_builder.build(instruction, portfolio_id, as_of_date)
        response = self.provider.create_chat_completion(messages)
        content = response["choices"][0]["message"]["content"]
        parsed_payload = self.response_parser.parse_content(content)
        task_request = self.response_parser.build_task_request(
            parsed_payload=parsed_payload,
            instruction=instruction,
            portfolio_id=portfolio_id,
            as_of_date=as_of_date,
        )
        self.last_parse_metadata = {
            "parser": "openai_compatible_llm_parser",
            "mode": "llm",
            "model": self.provider.model,
            "base_url": self.provider.base_url,
            "raw_response_preview": content[:200],
        }
        return task_request


class FallbackIntentParser(BaseIntentParser):
    """Try the LLM parser first and fall back to deterministic rules on failure."""

    def __init__(self, primary: IntentParser, fallback: IntentParser) -> None:
        super().__init__()
        self.primary = primary
        self.fallback = fallback

    def parse(self, instruction: str, portfolio_id: str, as_of_date: str) -> TaskRequest:
        try:
            result = self.primary.parse(instruction, portfolio_id, as_of_date)
            self.last_parse_metadata = {
                "parser": "fallback_intent_parser",
                "selected": "primary",
                "primary_metadata": getattr(self.primary, "last_parse_metadata", {}),
            }
            return result
        except Exception as exc:
            result = self.fallback.parse(instruction, portfolio_id, as_of_date)
            self.last_parse_metadata = {
                "parser": "fallback_intent_parser",
                "selected": "fallback",
                "primary_error": str(exc),
                "fallback_metadata": getattr(self.fallback, "last_parse_metadata", {}),
            }
            return result


def build_intent_parser() -> IntentParser:
    mode = os.getenv("AGENT_LLM_MODE", "auto").lower()
    fallback = RegexIntentParser()

    if mode == "rule":
        return fallback

    api_key = os.getenv("AGENT_LLM_API_KEY")
    model = os.getenv("AGENT_LLM_MODEL")
    base_url = os.getenv("AGENT_LLM_BASE_URL", "https://api.openai.com/v1")
    timeout_seconds = int(os.getenv("AGENT_LLM_TIMEOUT_SECONDS", "30"))

    if not api_key or not model:
        if mode == "llm":
            raise ValueError("AGENT_LLM_MODE=llm requires AGENT_LLM_API_KEY and AGENT_LLM_MODEL.")
        return fallback

    llm_parser = OpenAICompatibleIntentParser(
        provider=OpenAICompatibleChatProvider(
            model=model,
            api_key=api_key,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
        ),
    )
    if mode == "llm":
        return llm_parser
    return FallbackIntentParser(primary=llm_parser, fallback=fallback)
