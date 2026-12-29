
import asyncio
import logging
import os
import time
from collections import deque

from dotenv import load_dotenv
from groq import RateLimitError
from langchain_groq import ChatGroq
from pydantic import PrivateAttr

load_dotenv()

logger = logging.getLogger(__name__)

TPM_LIMIT = int(os.getenv("GROQ_TPM_LIMIT", "8000"))
TPM_SAFETY_MARGIN = int(os.getenv("GROQ_TPM_SAFETY_MARGIN", "1000"))
TPD_LIMIT = int(os.getenv("GROQ_TPD_LIMIT", "0"))

DEFAULT_MODEL = "openai/gpt-oss-120b"
DEFAULT_MAX_TOKENS = int(os.getenv("GROQ_MAX_TOKENS", "1200"))


class GroqRateLimiter:
    def __init__(
        self,
        tpm_limit: int = TPM_LIMIT,
        safety_margin: int = TPM_SAFETY_MARGIN,
        tpd_limit: int = TPD_LIMIT,
    ):
        self.max_budget = tpm_limit - safety_margin

        if self.max_budget <= 0:
            raise ValueError("TPM limit must be greater than safety margin.")

        self.tpd_limit = tpd_limit
        self.requests = deque()
        self.daily_requests = deque()
        self.lock = asyncio.Lock()
        self.daily_warned = False

    def record_daily_usage(self, token_estimate: int):
        if not self.tpd_limit:
            return

        now = time.time()

        while (
            self.daily_requests
            and now - self.daily_requests[0][0] >= 86400
        ):
            self.daily_requests.popleft()

        self.daily_requests.append((now, token_estimate))

        used_tokens = sum(
            tokens for _, tokens in self.daily_requests
        )

        if used_tokens >= self.tpd_limit * 0.8 and not self.daily_warned:
            self.daily_warned = True
            logger.warning(
                "Estimated daily Groq usage: %s / %s tokens",
                f"{used_tokens:,}",
                f"{self.tpd_limit:,}",
            )
        elif used_tokens < self.tpd_limit * 0.8:
            self.daily_warned = False

    async def acquire(self, token_estimate: int):
        if token_estimate > self.max_budget:
            raise ValueError(
                f"Request requires approximately {token_estimate} tokens, "
                f"but the safe TPM budget is {self.max_budget}. "
                "Reduce the prompt or output token limit."
            )

        async with self.lock:
            while True:
                now = time.monotonic()

                while (
                    self.requests
                    and now - self.requests[0][0] >= 60
                ):
                    self.requests.popleft()

                used_tokens = sum(
                    tokens for _, tokens in self.requests
                )

                if used_tokens + token_estimate <= self.max_budget:
                    self.requests.append((now, token_estimate))
                    self.record_daily_usage(token_estimate)
                    return

                oldest_time = self.requests[0][0]
                wait_time = max(0.1, 60 - (now - oldest_time))

                logger.info(
                    "Groq rate limit: waiting %.1fs | Used: %s | "
                    "Requested: %s | Budget: %s",
                    wait_time,
                    used_tokens,
                    token_estimate,
                    self.max_budget,
                )

                await asyncio.sleep(wait_time)


class SharedGroqClient(ChatGroq):
    _rate_limiter: GroqRateLimiter = PrivateAttr()
    _reserved_output_tokens: int = PrivateAttr()
    _max_retries: int = PrivateAttr()
    _max_retry_wait: float = PrivateAttr()

    def __init__(self, limiter: GroqRateLimiter, **kwargs):
        output_tokens = int(
            kwargs.get("max_tokens") or DEFAULT_MAX_TOKENS
        )

        kwargs["max_tokens"] = output_tokens

        super().__init__(**kwargs)

        self._rate_limiter = limiter
        self._reserved_output_tokens = output_tokens
        self._max_retries = int(os.getenv("GROQ_MAX_RETRIES", "4"))
        self._max_retry_wait = float(
            os.getenv("GROQ_MAX_RETRY_WAIT", "120")
        )

    def estimate_tokens(self, input_data) -> int:
        input_tokens = max(1, len(str(input_data)) // 4)
        return input_tokens + self._reserved_output_tokens

    @staticmethod
    def get_retry_delay(error, attempt: int) -> float:
        response = getattr(error, "response", None)
        headers = getattr(response, "headers", {}) or {}

        retry_after = headers.get("retry-after")

        if retry_after:
            try:
                return max(1.0, float(retry_after))
            except (TypeError, ValueError):
                pass

        return min(2 ** (attempt + 1), 30)

    async def ainvoke(self, input, config=None, **kwargs):
        token_estimate = self.estimate_tokens(input)
        await self._rate_limiter.acquire(token_estimate)

        for attempt in range(self._max_retries + 1):
            try:
                return await super().ainvoke(
                    input,
                    config=config,
                    **kwargs,
                )

            except RateLimitError as error:
                if attempt == self._max_retries:
                    raise

                wait_time = self.get_retry_delay(error, attempt)

                if wait_time > self._max_retry_wait:
                    raise RuntimeError(
                        f"Groq requested a {wait_time:.0f}s wait. "
                        "This may indicate an exhausted daily quota. "
                        "Try again later or use a model/key with a higher limit."
                    ) from error

                logger.warning(
                    "Groq rate limit (429). Retrying in %.1fs (%s/%s)",
                    wait_time,
                    attempt + 1,
                    self._max_retries,
                )

                await asyncio.sleep(wait_time)


_shared_limiter = GroqRateLimiter()
_shared_clients = {}


def get_groq_llm(
    max_tokens: int | None = None,
    model_env: str = "GROQ_MODEL",
):
    max_tokens = max_tokens or DEFAULT_MAX_TOKENS
    max_tokens = int(max_tokens)

    if max_tokens <= 0:
        raise ValueError("max_tokens must be greater than zero.")

    model = (
        os.getenv(model_env)
        or os.getenv("GROQ_MODEL")
        or DEFAULT_MODEL
    )

    client_key = (model, max_tokens)

    if client_key not in _shared_clients:
        _shared_clients[client_key] = SharedGroqClient(
            limiter=_shared_limiter,
            model=model,
            temperature=0,
            max_tokens=max_tokens,
        )

    return _shared_clients[client_key]
