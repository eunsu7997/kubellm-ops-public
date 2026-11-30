"""Inspect OpenAI-style SSE without changing the bytes relayed to the client."""

import json
import re

import anyio
from starlette.responses import StreamingResponse

LINE_END = re.compile(rb"\r\n|\r|\n")
MAX_EVENT_BYTES = 1024 * 1024
GENERATED_FIELDS = ("content", "reasoning_content", "reasoning")


def generated_delta(delta):
    if not isinstance(delta, dict):
        return False
    if any(isinstance(delta.get(field), str) and delta[field] for field in GENERATED_FIELDS):
        return True
    # Streaming tool calls may carry an ID, name or arguments in different events.
    return bool(delta.get("tool_calls") or delta.get("function_call"))


class CompletionEvents:
    def __init__(self):
        self.generated = False
        self.done = False
        self.error = None
        self._line = bytearray()
        self._data = []
        self._size = 0
        self._skip_lf = False

    def feed(self, chunk):
        """Return True when the first generated delta is observed in this chunk."""
        if self.error:
            return False
        previously_generated = self.generated
        if self._skip_lf and chunk.startswith(b"\n"):
            chunk = chunk[1:]
        self._skip_lf = False
        start = 0
        for end in LINE_END.finditer(chunk):
            self._line.extend(chunk[start:end.start()])
            if len(self._line) + self._size > MAX_EVENT_BYTES:
                self.error = "event_too_large"
                break
            self._process_line(bytes(self._line))
            self._line.clear()
            start = end.end()
            if self.error:
                break
        if not self.error:
            self._skip_lf = bool(chunk) and chunk.endswith(b"\r")
            self._line.extend(chunk[start:])
            if len(self._line) + self._size > MAX_EVENT_BYTES:
                self.error = "event_too_large"
        return self.generated and not previously_generated

    def _process_line(self, line):
        if line.startswith(b"data:"):
            value = line[5:].removeprefix(b" ")
            self._data.append(value)
            self._size += len(value) + 1
        elif not line and self._data:
            data = b"\n".join(self._data)
            self._data.clear()
            self._size = 0
            self._process_event(data)

    def _process_event(self, data):
        if self.done:
            self.error = "data_after_done"
        elif data == b"[DONE]":
            self.done = True
        else:
            try:
                event = json.loads(data)
            except (ValueError, RecursionError):
                self.error = "invalid_event"
                return
            if not isinstance(event, dict) or "error" in event or not isinstance(event.get("choices"), list):
                self.error = "invalid_event"
                return
            self.generated |= any(
                isinstance(choice, dict) and generated_delta(choice.get("delta")) for choice in event["choices"]
            )

    def eof_failure(self):
        if self.error:
            return self.error
        if not self.generated:
            return "no_generated_delta"
        if not self.done:
            return "missing_done"
        if self._data or self._line:
            return "unfinished_event"
        return None


class DisconnectAwareStreamingResponse(StreamingResponse):
    # Watch receive even when the upstream is idle and cannot trigger a send error.
    async def __call__(self, scope, receive, send):
        async with anyio.create_task_group() as tasks:
            async def transmit():
                try:
                    await self.stream_response(send)
                finally:
                    tasks.cancel_scope.cancel()

            tasks.start_soon(transmit)
            await self.listen_for_disconnect(receive)
            tasks.cancel_scope.cancel()
        if self.background is not None:
            await self.background()
