"""One function, `generate`, that gets schema-valid output from any supported provider.

To add a provider: write a `_call_*` function returning the raw JSON text, add its
models and key link to `constants.py`, then add it to `PROVIDERS`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

import anthropic
import groq
import openai
from pydantic import BaseModel, ValidationError

from .constants import API_KEY_URLS, GROQ_STRICT_MODELS, MODELS

T = TypeVar("T", bound=BaseModel)

TIMEOUT = 300  # seconds
MAX_OUTPUT_TOKENS = 16_000


class LLMError(Exception):
    """An LLM problem with a message suitable for the user."""


class InvalidOutput(LLMError):
    """The model's answer was unusable, but asking again may work."""


def strict_schema(model: type[BaseModel]) -> dict:
    """JSON schema in the common subset that all providers' strict modes accept."""
    schema = model.model_json_schema()
    definitions = schema.pop("$defs", {})

    def clean(node):
        if isinstance(node, list):
            return [clean(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            target = definitions[node["$ref"].rsplit("/", 1)[-1]]
            node = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
        result = {}
        for key, value in node.items():
            if key == "properties":
                # Names here are ours, so a field called "title" must survive.
                result[key] = {name: clean(child) for name, child in value.items()}
            elif key not in ("title", "default"):
                result[key] = clean(value)
        if "properties" in result:
            result["required"] = list(result["properties"])
            result["additionalProperties"] = False
        return result

    return clean(schema)


def _call_anthropic(model: str, api_key: str, system: str, user: str, schema: dict) -> str:
    client = anthropic.Anthropic(api_key=api_key, timeout=TIMEOUT)
    response = client.beta.messages.create(
        model=model,
        max_tokens=MAX_OUTPUT_TOKENS,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"format": {"type": "json_schema", "schema": schema}},
        # Safety filters sometimes decline legitimate biology. This lets the API retry
        # on Anthropic's recommended fallback model within the same request.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise LLMError("The model declined to process this text.")
    if response.stop_reason != "end_turn":
        raise InvalidOutput(f"The model stopped early ({response.stop_reason}).")
    return next((b.text for b in reversed(response.content) if b.type == "text"), "")


def _call_openai(model: str, api_key: str, system: str, user: str, schema: dict) -> str:
    client = openai.OpenAI(api_key=api_key, timeout=TIMEOUT)
    response = client.responses.create(
        model=model,
        instructions=system,
        input=user,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        store=False,  # manuscripts may be unpublished
        text={
            "format": {"type": "json_schema", "name": "result", "strict": True, "schema": schema}
        },
    )
    for item in response.output:
        if item.type == "message" and any(part.type == "refusal" for part in item.content):
            raise LLMError("The model declined to process this text.")
    if response.status != "completed":
        raise InvalidOutput(f"The model stopped early ({response.status}).")
    return response.output_text


def _call_groq(model: str, api_key: str, system: str, user: str, schema: dict) -> str:
    client = groq.Groq(api_key=api_key, timeout=TIMEOUT)
    if model in GROQ_STRICT_MODELS:
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": "result", "strict": True, "schema": schema},
        }
    else:
        # No schema enforcement here, so describe it in the prompt.
        response_format = {"type": "json_object"}
        system += f"\n\nReply with one JSON object matching this schema:\n{json.dumps(schema)}"
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        max_completion_tokens=8_000,  # Groq's per-minute token limits are low
        response_format=response_format,
    )
    choice = response.choices[0]
    if choice.finish_reason != "stop":
        raise InvalidOutput(f"The model stopped early ({choice.finish_reason}).")
    return choice.message.content or ""


@dataclass(frozen=True)
class Provider:
    call: Callable[[str, str, str, str, dict], str]
    models: tuple[str, ...]  # suggestions; the first is the default
    key_url: str


PROVIDERS = {
    name: Provider(call, MODELS[name], API_KEY_URLS[name])
    for name, call in (
        ("Anthropic", _call_anthropic),
        ("OpenAI", _call_openai),
        ("Groq", _call_groq),
    )
}


def generate(
    provider: str, model: str, api_key: str, system: str, user: str, schema: type[T]
) -> T:
    """Ask the model for an instance of `schema`, retrying unusable output once."""
    api_key = api_key.strip()
    if not api_key:
        raise LLMError(f"Enter your {provider} API key in the sidebar.")
    if not api_key.isascii():
        raise LLMError("The API key contains invalid characters. Copy it again.")

    call, json_schema = PROVIDERS[provider].call, strict_schema(schema)
    for attempt in (1, 2):
        try:
            return schema.model_validate_json(call(model, api_key, system, user, json_schema))
        except ValidationError:
            if attempt == 2:
                raise LLMError("The model did not return a valid answer. Try again.") from None
        except InvalidOutput as error:
            if attempt == 2:
                raise LLMError(f"{error} Try again or choose another model.") from None
        except (anthropic.APIError, openai.APIError, groq.APIError) as error:
            # Groq reports output that breaks the schema as HTTP 400.
            if attempt == 1 and "json_validate_failed" in str(error):
                continue
            raise LLMError(_explain(provider, model, error)) from None
    raise AssertionError("unreachable")


def _explain(provider: str, model: str, error: Exception) -> str:
    """Turn an SDK error into a readable message. All three SDKs share this shape."""
    status = getattr(error, "status_code", None)
    detail = str(getattr(error, "message", ""))[:300]
    lowered = detail.lower()
    if status == 401:
        return f"{provider} rejected the API key."
    if status == 403:
        return f"This API key does not have access to {model}."
    if status == 404:
        return f"{provider} does not offer the model '{model}' to this key."
    if status == 413 or (
        status == 400 and any(s in lowered for s in ("too long", "context", "too large"))
    ):
        return f"This text is too long for {model} or your {provider} plan. Try another model."
    if status == 429:
        return f"{provider} rate limit or credit limit reached. Wait a minute or check your plan."
    if status is None:
        return f"Could not reach {provider}, or the request timed out. Try again."
    if status >= 500:
        return f"{provider} is having problems (HTTP {status}). Try again later."
    return f"{provider} rejected the request: {detail}"
