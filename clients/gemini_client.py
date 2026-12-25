import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"


class GeminiResponse(BaseModel):
    """Normalized response and token usage from a Gemini generation call."""

    text: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    latency_ms: float = Field(ge=0.0)


class GeminiClient:
    """Thin wrapper around the google-genai SDK."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
    ) -> None:
        load_dotenv()
        self._api_key = (api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")).strip()
        self._model = (
            (model if model is not None else os.getenv("GEMINI_MODEL", "")).strip()
            or DEFAULT_GEMINI_MODEL
        )
        self._client: genai.Client | None = None

    @property
    def model(self) -> str:
        return self._model

    def _get_client(self) -> genai.Client:
        if not self._api_key:
            raise ValueError("GEMINI_API_KEY is missing or empty.")
        if self._client is None:
            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def generate(self, system_prompt: str, user_prompt: str) -> GeminiResponse:
        """Generate a completion and extract token counts strictly from usage_metadata."""
        client = self._get_client()
        start = time.perf_counter()
        response = client.models.generate_content(
            model=self._model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
            ),
        )
        latency_ms = (time.perf_counter() - start) * 1000.0

        usage = getattr(response, "usage_metadata", None)
        if usage is None:
            raise RuntimeError("Gemini response missing usage_metadata.")

        input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
        total_tokens = int(getattr(usage, "total_token_count", input_tokens + output_tokens) or 0)
        text = getattr(response, "text", "") or ""

        return GeminiResponse(
            text=text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
        )
