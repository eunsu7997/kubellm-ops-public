"""Loopback-only chat demo for a mock Gateway or the existing GPU Gateway."""
import json
import os
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

MODE = os.environ.get("KUBELLM_CHAT_MODE", "gpu")
if MODE not in {"gpu", "mock"}:
    raise ValueError("KUBELLM_CHAT_MODE must be gpu or mock")
app = FastAPI(title="KubeLLM-Ops local chat demo")
MODEL = "mock-model" if MODE == "mock" else "Qwen/Qwen2.5-0.5B-Instruct"
GATEWAY = "http://127.0.0.1:8000" if MODE == "mock" else "http://127.0.0.1:18003"
PAGE = Path(__file__).with_name('chat_demo.html')
busy = False


@app.get('/')
def page():
    html = PAGE.read_text(encoding="utf-8")
    if MODE == "mock":
        html = (html.replace("집 GPU · LLM 채팅", "KubeLLM-Ops · Mock 시연")
                .replace("LIVE GPU", "CPU MOCK")
                .replace("집 GPU에게 질문하기", "Gateway 스트리밍 시연")
                .replace("RTX 4060 · Qwen2.5 0.5B Instruct", "CPU mock backend · 합성 응답")
                .replace("질문을 보내면 집에서 실행 중인 모델의 답변이 실시간으로 표시됩니다.",
                         "Gateway가 mock 응답을 SSE로 전달하는 과정을 볼 수 있습니다.")
                .replace("작은 시연용 모델이라 답이 부정확할 수 있습니다.", "Mock backend는 질문을 반복해서 반환합니다.")
                .replace("최대 128토큰", "최대 32개 mock 단어"))
    return HTMLResponse(html)


@app.get('/readyz')
async def ready():
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            response = await client.get(GATEWAY + '/readyz')
            return JSONResponse({'ready': response.status_code == 200, 'model': MODEL}, status_code=response.status_code)
    except httpx.HTTPError:
        return JSONResponse({'ready': False}, status_code=503)


@app.post('/chat')
async def chat(request: Request):
    global busy
    # Same-origin browser requests only; no CORS or remote execution interface.
    if request.headers.get('origin') not in (None, 'http://127.0.0.1:18004'):
        return JSONResponse({'error': 'origin rejected'}, status_code=403)
    raw = await request.body()
    if len(raw) > 4096:
        return JSONResponse({'error': '질문은 500자 이하로 입력해주세요.'}, status_code=413)
    try:
        prompt = json.loads(raw).get('prompt')
    except (ValueError, AttributeError):
        prompt = None
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 500:
        return JSONResponse({'error': '질문은 1~500자로 입력해주세요.'}, status_code=400)
    if busy:
        return JSONResponse({'error': '다른 응답을 생성 중입니다. 잠시 후 다시 시도해주세요.'}, status_code=429)
    busy = True

    async def generate():
        global busy
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(45), trust_env=False) as client:
                async with client.stream('POST', GATEWAY + '/v1/chat/completions', json={
                    'model': MODEL, 'messages': [{'role': 'user', 'content': prompt}],
                    'stream': True, 'max_tokens': 32 if MODE == 'mock' else 128, 'temperature': .3,
                }) as response:
                    if response.status_code != 200:
                        yield 'data: ' + json.dumps({'error': f'Gateway HTTP {response.status_code}'}) + '\n\n'
                        return
                    async for line in response.aiter_lines():
                        yield line + '\n'
        except httpx.HTTPError as exc:
            yield 'data: ' + json.dumps({'error': type(exc).__name__}) + '\n\n'
        finally:
            busy = False

    return StreamingResponse(generate(), media_type='text/event-stream', headers={'Cache-Control': 'no-store'})
