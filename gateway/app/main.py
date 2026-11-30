"""KubeLLM-Ops Gateway: OpenAI 호환 프록시 (vLLM 또는 mock-backend 앞단).

- /healthz: liveness. 백엔드 상태와 무관하게 프로세스만 확인한다.
- /readyz: readiness. 기본은 로컬 확인, READINESS_MODE로 백엔드·실제 추론 확인을 켤 수 있다.
- /v1/chat/completions: 비스트리밍·SSE 중계, 선택적 동시성 제한(GATEWAY_MAX_INFLIGHT).
- /metrics: Prometheus 지표.
"""
import asyncio
import json
import logging
import time
from contextlib import aclosing, asynccontextmanager
from contextvars import ContextVar
from uuid import uuid4

import anyio
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Receive, Scope, Send

from .admission import Guard, poll_pressure
from .config import settings
from .metrics import (
    ADMISSION_REJECTED,
    BACKEND_FAILURE_COUNT,
    BACKEND_READY,
    CLIENT_DISCONNECT_COUNT,
    CONTENT_TYPE_LATEST,
    ERROR_COUNT,
    GUARD_ENABLED,
    INFLIGHT,
    PRIORITY_COMPLETIONS,
    READINESS_CACHE_HITS,
    READINESS_CHECKS,
    READINESS_DURATION,
    READINESS_ENABLED,
    READINESS_FAILURES,
    REQUEST_COUNT,
    REQUEST_DURATION,
    REQUEST_LATENCY,
    STREAM_FAILURES,
    SUCCESS_COUNT,
    TIME_TO_FIRST_CHUNK,
    TIME_TO_FIRST_DELTA,
    generate_metrics,
)
from .priority_queue import AdmissionRejected, PriorityQueue, trusted_priority
from .sse import CompletionEvents

logger = logging.getLogger("gateway")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

_http_client: httpx.AsyncClient | None = None
_ready = False
_readiness_lock: asyncio.Lock | None = None
_readiness_until = 0.0
_backend_ready = False
_inflight = 0
_guard: Guard | None = None
_queue: PriorityQueue | None = None
_request_id: ContextVar[str] = ContextVar("request_id", default="-")
_priority: ContextVar[str | None] = ContextVar("priority", default=None)


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope["path"] != "/v1/chat/completions":
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex
        token = _request_id.set(request_id)
        priority_token = _priority.set(None)

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", ()), (b"x-request-id", request_id.encode("ascii"))]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            _priority.reset(priority_token)
            _request_id.reset(token)


class _Slot:
    """One admitted request. release() is idempotent so every exit path can call it safely."""

    __slots__ = ("_released",)

    def __init__(self):
        self._released = False

    def release(self):
        global _inflight
        if not self._released:
            self._released = True
            _inflight -= 1
            INFLIGHT.set(_inflight)
            _dispatch_queue()


def _dispatch_queue():
    if _queue is not None:
        _queue.dispatch()


def _try_admit() -> _Slot | None:
    """Single event loop, so a plain counter is enough. Returns None when the opt-in limit is full."""
    global _inflight
    limit = _guard.active_limit() if _guard is not None else settings.max_inflight
    if limit > 0 and _inflight >= limit:
        return None
    _inflight += 1
    INFLIGHT.set(_inflight)
    return _Slot()


def _observe(start: float, outcome: str, stream: bool, *, legacy: bool = True):
    elapsed = time.perf_counter() - start
    if legacy:
        REQUEST_LATENCY.observe(elapsed)
    REQUEST_DURATION.labels(outcome=outcome, stream=str(stream).lower()).observe(elapsed)
    if _guard is not None:
        _guard.observe(outcome)
    priority = _priority.get()
    if priority is not None:
        PRIORITY_COMPLETIONS.labels(priority=priority, outcome=outcome).observe(elapsed)
    logger.info(
        "event=chat_complete request_id=%s outcome=%s stream=%s elapsed_ms=%.1f",
        _request_id.get(), outcome, stream, elapsed * 1000,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _http_client, _ready, _readiness_lock, _readiness_until, _backend_ready, _guard, _queue
    client = httpx.AsyncClient(timeout=settings.request_timeout)
    _http_client = client
    _readiness_lock = asyncio.Lock()
    _readiness_until = 0.0
    _backend_ready = False
    READINESS_ENABLED.set(int(settings.readiness_mode != "local"))
    BACKEND_READY.set(-1)
    _queue = PriorityQueue(settings.queue_size, _try_admit) if settings.queue_size else None
    _guard = Guard(settings) if settings.guard_enabled else None
    GUARD_ENABLED.set(int(_guard is not None))
    poll = None
    if _guard is not None:
        poll = asyncio.create_task(
            poll_pressure(_http_client, f"{settings.vllm_base_url}/metrics", _guard, _dispatch_queue)
        )
    _ready = True
    logger.info(
        "gateway startup complete backend=%s model=%s timeout=%.1fs",
        settings.vllm_base_url,
        settings.model_name,
        settings.request_timeout,
    )
    try:
        yield
    finally:
        _ready = False
        if poll is not None:
            poll.cancel()
            await asyncio.gather(poll, return_exceptions=True)
        _guard = None
        _queue = None
        GUARD_ENABLED.set(0)
        await client.aclose()
        _http_client = None
        logger.info("gateway shutdown complete")


app = FastAPI(title="KubeLLM-Ops Gateway", lifespan=lifespan)
app.add_middleware(RequestIdMiddleware)


@app.get("/healthz")
async def healthz():
    """Liveness probe용. 이 함수가 응답할 수 있으면 프로세스는 살아있는 것이다."""
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    """Local by default; opt-in cached backend/inference check. Never used for liveness."""
    if not _ready or _http_client is None:
        raise HTTPException(status_code=503, detail="not ready")
    if settings.readiness_mode != "local" and not await _check_backend_readiness():
        raise HTTPException(status_code=503, detail="backend not ready")
    return {"status": "ready"}


async def _check_backend_readiness():
    global _readiness_until, _backend_ready
    if _readiness_lock is None:
        return False
    async with _readiness_lock:
        if time.monotonic() < _readiness_until:
            READINESS_CACHE_HITS.inc()
            return _backend_ready
        _backend_ready = False
        checked_at = time.monotonic()
        failure_reason = "invalid_response"
        try:
            # Total deadline as well as per-phase HTTP limits; no unbounded queued canaries.
            async with asyncio.timeout(settings.readiness_timeout):
                if settings.readiness_mode == "backend":
                    response = await _http_client.get(
                        f"{settings.vllm_base_url}/health", timeout=settings.readiness_timeout,
                    )
                    _backend_ready = response.status_code == 200
                    failure_reason = "http_status"
                else:
                    response = await _http_client.post(
                        f"{settings.vllm_base_url}/v1/chat/completions",
                        json={"model": settings.model_name, "messages": [{"role": "user", "content": "Hi"}],
                              "max_tokens": 1, "stream": False, "temperature": 0},
                        timeout=settings.readiness_timeout,
                    )
                    failure_reason = "http_status" if response.status_code != 200 else "invalid_response"
                    if response.status_code == 200:
                        body = response.json()
                        choices = body.get("choices") if isinstance(body, dict) else None
                        _backend_ready = bool(isinstance(choices, list) and choices
                                              and isinstance(choices[0], dict)
                                              and isinstance(choices[0].get("message"), dict)
                                              and isinstance(choices[0]["message"].get("content"), str))
        except (httpx.TimeoutException, TimeoutError):
            failure_reason = "timeout"
        except httpx.HTTPError:
            failure_reason = "transport"
        except ValueError:
            failure_reason = "invalid_response"
        # Negative results are cached too; this check adds real model work in inference mode.
        _readiness_until = time.monotonic() + settings.readiness_cache_seconds
        BACKEND_READY.set(int(_backend_ready))
        READINESS_CHECKS.labels(result="success" if _backend_ready else "failure").inc()
        if not _backend_ready:
            READINESS_FAILURES.labels(reason=failure_reason).inc()
        READINESS_DURATION.observe(time.monotonic() - checked_at)
        return _backend_ready


async def _request_body(request: Request):
    if not settings.max_request_bytes:
        return await request.json()
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > settings.max_request_bytes:
            raise HTTPException(status_code=413, detail="request body exceeds gateway limit")
        content.extend(chunk)
    return json.loads(content)


def _validate_body(body):
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="request body must be a JSON object")
    if settings.max_output_tokens:
        caps = [body[field] for field in ("max_tokens", "max_completion_tokens") if field in body]
        if any(type(value) is not int or not 0 < value <= settings.max_output_tokens for value in caps):
            raise HTTPException(status_code=400, detail="requested output tokens exceed gateway policy")
        if not caps:
            body["max_tokens"] = settings.max_output_tokens


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    start = time.perf_counter()
    deadline = asyncio.get_running_loop().time() + (settings.request_deadline or settings.request_timeout)
    REQUEST_COUNT.inc()

    try:
        async with asyncio.timeout_at(deadline):
            body = await _request_body(request)
        _validate_body(body)
    except (ValueError, RecursionError) as exc:
        ERROR_COUNT.labels(status="400").inc()
        _observe(start, "client_error", False, legacy=False)
        raise HTTPException(status_code=400, detail="invalid JSON body") from exc
    except TimeoutError as exc:
        ERROR_COUNT.labels(status="408").inc()
        _observe(start, "request_timeout", False, legacy=False)
        raise HTTPException(status_code=408, detail="request body deadline exceeded") from exc
    except ClientDisconnect:
        CLIENT_DISCONNECT_COUNT.inc()
        _observe(start, "client_disconnect", False, legacy=False)
        return Response(status_code=499)
    except HTTPException as exc:
        ERROR_COUNT.labels(status=str(exc.status_code)).inc()
        _observe(start, "client_error", False, legacy=False)
        raise

    stream = body.get("stream") is True
    client = _http_client
    if client is None:
        ERROR_COUNT.labels(status="503").inc()
        _observe(start, "unavailable", stream, legacy=False)
        raise HTTPException(status_code=503, detail="gateway not ready")

    try:
        if _queue is None:
            slot = _try_admit()
            if slot is None:
                raise AdmissionRejected("capacity")
        else:
            priority = trusted_priority(request.headers, settings.priority_token)
            _priority.set(priority)
            queue_deadline = min(deadline, asyncio.get_running_loop().time() + settings.queue_timeout)
            slot = await _queue.wait(priority, queue_deadline, request.receive)
    except AdmissionRejected as exc:
        if exc.reason == "disconnected":
            CLIENT_DISCONNECT_COUNT.inc()
            _observe(start, "client_disconnect", stream, legacy=False)
            return Response(status_code=499)
        if exc.reason == "expired":
            _observe(start, "queue_expired", stream, legacy=False)
        else:
            _observe(start, "rejected", stream, legacy=False)
        ADMISSION_REJECTED.inc()
        ERROR_COUNT.labels(status="429").inc()
        return JSONResponse(
            status_code=429,
            content={"detail": "gateway at capacity, retry later"},
            headers={"Retry-After": str(settings.retry_after_seconds)},
        )

    body.setdefault("model", settings.model_name)
    url = f"{settings.vllm_base_url}/v1/chat/completions"
    response = None
    try:
        if stream:
            response = await _stream_chat_completions(client, body, url, start, slot, deadline)
            return response
        try:
            async with asyncio.timeout_at(deadline):
                resp = await client.post(url, json=body)
        except (httpx.HTTPError, TimeoutError) as exc:
            raise _backend_call_failed(exc, start) from exc

        if resp.status_code >= 400:
            _observe(start, "backend_error" if resp.status_code >= 500 else "client_error", False)
            return _backend_error_response(resp, url)

        try:
            content = resp.json()
        except (ValueError, RecursionError) as exc:
            BACKEND_FAILURE_COUNT.labels(reason="invalid_response").inc()
            ERROR_COUNT.labels(status="502").inc()
            _observe(start, "backend_error", False)
            raise HTTPException(status_code=502, detail="backend returned a non-JSON response") from exc

        _observe(start, "success", False)
        SUCCESS_COUNT.inc()
        return JSONResponse(status_code=resp.status_code, content=content)
    finally:
        if not isinstance(response, _ManagedStreamingResponse):
            slot.release()


async def _close_response(response: httpx.Response):
    with anyio.move_on_after(1, shield=True) as scope:
        await response.aclose()
    if scope.cancelled_caught:
        logger.warning("event=backend_close_timeout request_id=%s", _request_id.get())


class _DownstreamTimeout(Exception):
    pass


class _ManagedStreamingResponse(StreamingResponse):
    def __init__(self, response, url, start, slot, deadline):
        self.backend = response
        self.slot = slot
        self.start = start
        self.deadline = deadline
        self.relay_started = False
        super().__init__(self.relay(url), status_code=response.status_code, media_type="text/event-stream")

    async def relay(self, url):
        self.relay_started = True
        async with aclosing(_relay_stream(self.backend, url, self.start, deadline=self.deadline)) as stream:
            async for chunk in stream:
                yield chunk

    async def __call__(self, scope, receive, send):
        async def bounded_send(message):
            remaining = self.deadline - asyncio.get_running_loop().time()
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                # Brief grace period for the terminal ASGI message after a read timeout.
                remaining = max(remaining, 0.05)
            with anyio.move_on_after(max(remaining, 0)) as send_scope:
                await send(message)
            if send_scope.cancelled_caught:
                raise _DownstreamTimeout

        try:
            await super().__call__(scope, receive, bounded_send)
        except* _DownstreamTimeout:
            logger.info("event=downstream_timeout request_id=%s", _request_id.get())
        finally:
            with anyio.CancelScope(shield=True):
                try:
                    try:
                        await self.body_iterator.aclose()
                    finally:
                        await _close_response(self.backend)
                finally:
                    if self.slot is not None:
                        self.slot.release()
                    if not self.relay_started:
                        CLIENT_DISCONNECT_COUNT.inc()
                        _observe(self.start, "client_disconnect", True)


async def _stream_chat_completions(
    client: httpx.AsyncClient, body: dict, url: str, start: float, slot: _Slot | None = None,
    deadline: float | None = None,
):
    if deadline is None:
        deadline = asyncio.get_running_loop().time() + (settings.request_deadline or settings.request_timeout)
    request = client.build_request("POST", url, json=body)
    resp = None
    handed_off = False
    try:
        async with asyncio.timeout_at(deadline):
            resp = await client.send(request, stream=True)
            if 400 <= resp.status_code < 500:
                await resp.aread()
        if resp.status_code >= 400:
            _observe(start, "backend_error" if resp.status_code >= 500 else "client_error", True)
            return _backend_error_response(resp, url)
        response = _ManagedStreamingResponse(resp, url, start, slot, deadline)
        handed_off = True
        return response
    except (httpx.HTTPError, TimeoutError) as exc:
        raise _backend_call_failed(exc, start, stream=True) from exc
    finally:
        if resp is not None and not handed_off:
            await _close_response(resp)


async def _relay_stream(
    resp: httpx.Response, url: str, start: float, slot: _Slot | None = None, *, deadline: float | None = None,
):
    events = CompletionEvents()
    first_chunk = True
    outcome = "stream_error"
    reason = "transport"
    iterator = resp.aiter_bytes()
    try:
        while True:
            try:
                async with asyncio.timeout_at(deadline):
                    chunk = await anext(iterator)
            except StopAsyncIteration:
                reason = events.eof_failure()
                outcome = "success" if reason is None else "stream_error"
                break
            if not chunk:
                continue
            if first_chunk:
                TIME_TO_FIRST_CHUNK.observe(time.perf_counter() - start)
                first_chunk = False
            if events.feed(chunk):
                elapsed = time.perf_counter() - start
                TIME_TO_FIRST_DELTA.observe(elapsed)
                if _guard is not None:
                    _guard.observe_delta(elapsed)
            yield chunk
            if events.error:
                reason = events.error
                break
    except (httpx.TimeoutException, TimeoutError):
        reason = "timeout"
    except httpx.HTTPError:
        reason = "transport"
    except (GeneratorExit, asyncio.CancelledError):
        outcome = "client_disconnect"
        raise
    finally:
        try:
            await _close_response(resp)
        finally:
            _observe(start, outcome, True)
            if slot is not None:
                slot.release()
            if outcome == "success":
                SUCCESS_COUNT.inc()
            elif outcome == "stream_error":
                BACKEND_FAILURE_COUNT.labels(reason="stream_error").inc()
                STREAM_FAILURES.labels(reason=reason).inc()
            else:
                CLIENT_DISCONNECT_COUNT.inc()


def _backend_call_failed(exc: Exception, start: float, *, stream: bool = False) -> HTTPException:
    _observe(start, "backend_error", stream)
    if isinstance(exc, httpx.TimeoutException | TimeoutError):
        reason, status, detail = "timeout", 504, "backend request timed out"
    elif isinstance(exc, httpx.ConnectError):
        reason, status, detail = "connection_error", 502, "backend connection failed"
    else:
        reason, status, detail = "http_error", 502, "backend request failed"
    BACKEND_FAILURE_COUNT.labels(reason=reason).inc()
    ERROR_COUNT.labels(status=str(status)).inc()
    logger.warning("event=backend_failure request_id=%s reason=%s", _request_id.get(), reason)
    return HTTPException(status_code=status, detail=detail)


def _backend_error_response(resp: httpx.Response, url: str) -> JSONResponse:
    """백엔드가 4xx/5xx를 돌려줬을 때의 처리. 5xx는 502로 감싸고, 4xx는 그대로 전달한다."""
    if resp.status_code >= 500:
        BACKEND_FAILURE_COUNT.labels(reason="backend_5xx").inc()
        ERROR_COUNT.labels(status=str(resp.status_code)).inc()
        logger.warning("backend returned %s url=%s", resp.status_code, url)
        raise HTTPException(status_code=502, detail="backend returned an error")

    ERROR_COUNT.labels(status=str(resp.status_code)).inc()
    return JSONResponse(status_code=resp.status_code, content=_safe_json(resp))


def _safe_json(resp: httpx.Response):
    try:
        return resp.json()
    except ValueError:
        return {"detail": "backend returned a non-JSON response"}


@app.get("/metrics")
async def metrics():
    return Response(content=generate_metrics(), media_type=CONTENT_TYPE_LATEST)
