import asyncio
import json
from time import perf_counter
from typing import Any, Final

import httpx


# Error codes surfaced by .send(). The frontend has Korean messages for each
# of these keyed by the `<code>` prefix (see frontend/src/api/client.ts):
#   FILTER_BLOCKED: finish_reason == "content_filter" (provider blocked it)
#   TRUNCATED:      finish_reason == "length" (answer cut off, no content)
#   PROVIDER_STATUS: response body carried an `error` object
#   PROVIDER_HTTP:  a non-auth / non-rate-limit / non-5xx 4xx response
#   EMPTY_CONTENT:  200 OK but choices/content missing (includes a raw sample)
_RETRIABLE_RUNTIME_ERRORS: Final[frozenset[str]] = frozenset({
    "SERVER_ERROR",
    "CONNECTION_FAILED",
    "TIMEOUT",
})


def _sample_payload(raw: Any, limit: int = 200) -> str:
    try:
        rendered = json.dumps(raw, ensure_ascii=False)
    except (TypeError, ValueError):
        rendered = repr(raw)
    if len(rendered) > limit:
        return rendered[:limit] + "…"
    return rendered


class LLMClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model_id: str,
        user_email: str = "",
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_id = model_id
        self.user_email = user_email
        self.client: httpx.AsyncClient | None = None
        self._closed = False
        self.endpoint = f"{self.base_url}/chat/completions"
        self.headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            # Optional attribution headers honoured by OpenRouter. Harmless
            # against any other OpenAI-compatible endpoint.
            "HTTP-Referer": "https://jinhyun-an.dev",
            "X-Title": "DocPilot",
        }

    MAX_ATTEMPTS: Final[int] = 3
    REQUEST_TIMEOUT_SECONDS: Final[float] = 120.0
    GLOBAL_CONCURRENCY: Final[int] = 4
    _global_semaphore = asyncio.Semaphore(GLOBAL_CONCURRENCY)

    async def send(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_new_tokens: int = 2048,
    ) -> str:
        if self._closed:
            raise RuntimeError("CLIENT_CLOSED")

        payload = {
            "model": self.model_id,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_new_tokens,
            "top_p": 0.9,
            "stream": False,
        }

        last_error: str = "CONNECTION_FAILED"
        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            try:
                client = await self._get_client()
                async with self._global_semaphore:
                    resp = await client.post(self.endpoint, headers=self.headers, json=payload)

                if resp.status_code == 429:
                    delay = self._extract_retry_after(resp, attempt)
                    if attempt == self.MAX_ATTEMPTS:
                        raise RuntimeError("RATE_LIMITED")
                    await asyncio.sleep(delay)
                    last_error = "RATE_LIMITED"
                    continue

                if resp.status_code in (401, 403):
                    raise RuntimeError("AUTH_FAILED")

                if 500 <= resp.status_code < 600:
                    if attempt < self.MAX_ATTEMPTS:
                        await asyncio.sleep(self._backoff_delay(attempt))
                        last_error = "SERVER_ERROR"
                        continue
                    raise RuntimeError("SERVER_ERROR")

                # Any other 4xx: usually a wrong base URL or a malformed body.
                # Surface a specific code instead of leaking an httpx error as
                # a FastAPI 500.
                if 400 <= resp.status_code < 500:
                    raise RuntimeError(f"PROVIDER_HTTP:{resp.status_code}")

                return self._interpret_success(resp.json())

            except httpx.TimeoutException:
                if attempt == self.MAX_ATTEMPTS:
                    raise RuntimeError("TIMEOUT")
                await asyncio.sleep(self._backoff_delay(attempt))
                last_error = "TIMEOUT"
            except (httpx.ConnectError, httpx.NetworkError, httpx.ReadError):
                if attempt == self.MAX_ATTEMPTS:
                    raise RuntimeError("CONNECTION_FAILED")
                await asyncio.sleep(self._backoff_delay(attempt))
                last_error = "CONNECTION_FAILED"
            except ValueError:
                if attempt == self.MAX_ATTEMPTS:
                    raise RuntimeError("SERVER_ERROR")
                await asyncio.sleep(self._backoff_delay(attempt))
                last_error = "SERVER_ERROR"
            except RuntimeError as exc:  # noqa: BLE001
                code = str(exc).split(":", 1)[0]
                # Non-retriable application errors (auth, rate limit, policy
                # filter, length truncation, schema mismatch) propagate
                # immediately. Only transient codes trigger retries.
                if code not in _RETRIABLE_RUNTIME_ERRORS:
                    raise
                if attempt == self.MAX_ATTEMPTS:
                    raise
                await asyncio.sleep(self._backoff_delay(attempt))
                last_error = str(exc)
        raise RuntimeError(last_error)

    def _interpret_success(self, data: Any) -> str:
        """Decode a 200 response from POST /chat/completions (OpenAI schema).

        Happy path: `data["choices"][0]["message"]["content"]`. Otherwise
        inspect an `error` object and `finish_reason` and raise a typed
        RuntimeError so the caller surfaces a specific failure.
        """
        if not isinstance(data, dict):
            raise RuntimeError(f"EMPTY_CONTENT:{_sample_payload({'raw': data})}")

        error = data.get("error")
        if error:
            if isinstance(error, dict):
                detail = error.get("message") or error.get("code") or ""
            else:
                detail = str(error)
            raise RuntimeError(f"PROVIDER_STATUS:{detail}".rstrip(":"))

        choices = data.get("choices") or []
        if not choices or not isinstance(choices, list):
            raise RuntimeError(f"EMPTY_CONTENT:{_sample_payload(data)}")

        choice = choices[0] if isinstance(choices[0], dict) else {}
        message = choice.get("message") or {}
        content = (message.get("content") if isinstance(message, dict) else "") or ""
        finish_reason = choice.get("finish_reason")

        if content:
            return content

        if finish_reason == "content_filter":
            raise RuntimeError("FILTER_BLOCKED:content_filter")

        if finish_reason == "length":
            raise RuntimeError("TRUNCATED")

        raise RuntimeError(f"EMPTY_CONTENT:{_sample_payload(data)}")

    async def timed_send(self, system_prompt: str, user_prompt: str) -> tuple[str, int]:
        started = perf_counter()
        content = await self.send(system_prompt=system_prompt, user_prompt=user_prompt)
        elapsed_ms = int((perf_counter() - started) * 1000)
        return content, elapsed_ms

    async def _get_client(self) -> httpx.AsyncClient:
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=self.REQUEST_TIMEOUT_SECONDS)
        return self.client

    async def close(self) -> None:
        if self.client is not None and not self._closed:
            await self.client.aclose()
            self._closed = True

    @staticmethod
    def _extract_retry_after(resp: httpx.Response, attempt: int) -> float:
        if attempt >= 3:
            return 20.0
        raw_retry = resp.headers.get("Retry-After")
        if raw_retry and raw_retry.isdigit():
            return float(raw_retry)
        return 20.0

    @staticmethod
    def _backoff_delay(attempt: int) -> float:
        return min(20.0, attempt * 1.5)

    async def test_connection(self) -> dict:
        try:
            _, ms = await self.timed_send("Reply OK", "Hello")
            return {
                "success": True,
                "message": "AI 서버 연결이 확인되었습니다.",
                "response_time_ms": ms,
            }
        except Exception as exc:  # noqa: BLE001
            raw = str(exc)
            code = raw.split(":", 1)[0]
            messages = {
                "AUTH_FAILED": "인증에 실패했습니다. API Key를 확인해주세요.",
                "TIMEOUT": "AI 서버 응답 시간이 초과되었습니다. 네트워크 상태를 확인해주세요.",
                "RATE_LIMITED": "AI 서버 요청 한도에 도달했습니다. 20초 후 자동으로 재시도합니다.",
                "SERVER_ERROR": "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
                "FILTER_BLOCKED": "AI 서버가 응답을 필터로 차단했습니다.",
                "TRUNCATED": "응답 길이가 초과되었습니다. max_new_tokens을 늘려주세요.",
                "PROVIDER_STATUS": "AI 서버가 비정상 상태 코드를 반환했습니다.",
                "EMPTY_CONTENT": "AI 응답에 content 필드가 비어 있습니다.",
                "CONNECTION_FAILED": "AI 서버 연결에 실패했습니다. Base URL과 API Key를 확인해주세요.",
                "CLIENT_CLOSED": "AI 클라이언트 연결이 종료되었습니다. 잠시 후 다시 시도해주세요.",
                "PROVIDER_HTTP": "AI 서버가 비정상 HTTP 상태를 반환했습니다. Base URL과 요청 형식을 확인해주세요.",
            }
            return {
                "success": False,
                "message": messages.get(code, "AI 서버 연결에 실패했습니다. Base URL과 API Key를 확인해주세요."),
                "error_code": code if code in messages else "CONNECTION_FAILED",
            }
