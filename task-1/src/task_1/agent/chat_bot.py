"""Sunrise Hostel concierge agent: an MCP client running a bounded tool-calling loop.

One user message goes through `ConciergeAgent.send`:

    model -> tool calls? -> run them over MCP -> feed results back -> model -> ... -> answer

Rules enforced here in code (not left to the system prompt):
- At most `config.max_steps` tool iterations per request; then the loop stops with a clear message.
- Tools that `config.needs_approval` are first run as a dry run, shown to the guest, and the
  loop pauses. Only `ConciergeAgent.decide(approved=True)` runs the real call.
- The guest id and room are sent as MCP request metadata from `GuestContext`; the model
  never supplies them.
- `messages` keeps the whole conversation for the session (short-term memory).
"""

import json
import sys
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol

import ollama
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from task_1.agent.config import PROJECT_ROOT, AgentConfig
from task_1.api.context import GuestContext

SYSTEM_PROMPT = """\
You are the concierge assistant for Sunrise Hostel. You help the logged-in guest with their \
own booking only: looking it up, checking in and checking out.

Current date and time: {now:%A %d %b %Y, %H:%M}.

Rules:
- The app already knows who the guest is. Never ask for a guest id, name or room number.
- Use get_my_booking for any question about the stay (room, dates, status). Do not guess \
booking details: use the tool or what was already said in this chat.
- If the guest names a room number, always call get_my_booking with that `room`, even if it \
may not be theirs. Do not refuse on your own: the system checks access and tells you the result.
- check_in and check_out change the booking. As soon as the guest asks for one of them \
(even briefly, like "check in" or "check me out"), call that tool in the same reply. Never \
ask "would you like to proceed?" or for any other confirmation: calling the tool does not \
change anything yet. The app shows the guest the proposed action with Approve and Reject \
buttons, and the system also checks whether the action is allowed.
- Never say you are processing, have done or will do a check-in or checkout unless you \
called the tool and it returned a result. Only tool results change the booking.
- If the guest wants to check in or out but does not say which, ask which one they want \
before calling any tool.
- For check_out, turn times like "tomorrow at 7 am" into 'YYYY-MM-DD HH:MM' using the \
current date above. If the guest gives no time, leave it empty, which means now.
- If a tool returns an error, explain it to the guest in plain words. Do not retry the same call.
- If the guest asks about anything else (weather, sightseeing, general questions), politely \
say you can only help with their booking, check-in and checkout.
- Keep replies short and friendly."""

REJECTED_RESULT = "The guest rejected this action, so it was not run and nothing was changed."
SUPERSEDED_RESULT = "The guest moved on without approving this action, so nothing was changed."
SKIPPED_RESULT = "Not run: only one action can wait for approval at a time. Ask again after this one is settled."


# --- model interface --------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ModelReply:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)


class ChatModel(Protocol):
    async def chat(self, messages: list[dict], tools: list[dict]) -> ModelReply: ...


class OllamaChatModel:
    def __init__(self, config: AgentConfig):
        self._host = config.ollama_host
        self._headers = {"Authorization": f"Bearer {config.ollama_api_key}"} if config.ollama_api_key else None
        self._model = config.model
        self._think = config.think

    async def chat(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        # A new client per call: callers like Streamlit run each request in a fresh event loop.
        client = ollama.AsyncClient(host=self._host, headers=self._headers)
        response = await client.chat(
            model=self._model, messages=messages, tools=tools, think=self._think, options={"temperature": 0}
        )
        calls = [
            ToolCall(c.function.name, dict(c.function.arguments or {})) for c in response.message.tool_calls or []
        ]
        return ModelReply(response.message.content or "", calls)


# --- turn results and trace -------------------------------------------------------------------

TraceKind = Literal["user", "model", "tool_call", "tool_result", "tool_error", "approval", "decision", "stop", "reply"]


@dataclass(frozen=True)
class TraceEvent:
    step: int
    kind: TraceKind
    text: str

    def __str__(self) -> str:
        return f"[step {self.step}] {self.kind:<11} {self.text}"


@dataclass(frozen=True)
class PendingAction:
    tool: str
    arguments: dict[str, Any]
    preview: str


@dataclass
class AgentTurn:
    reply: str
    status: Literal["done", "awaiting_approval", "step_limit", "error"]
    trace: list[TraceEvent]
    pending: PendingAction | None = None


@dataclass
class _Paused:
    action: PendingAction
    steps_done: int


def _root_cause(e: BaseException) -> BaseException:
    """Unwrap the ExceptionGroups that anyio task groups raise, to report the real error."""
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    return e


# --- the agent --------------------------------------------------------------------------------


def default_server(config: AgentConfig) -> StdioServerParameters:
    """Launch the Sunrise MCP server as a subprocess over stdio."""
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "task_1.api.mcp_server"],
        env={"SUNRISE_DATA_FILE": str(config.data_file)},
        cwd=PROJECT_ROOT,
    )


class ConciergeAgent:
    def __init__(
        self,
        guest: GuestContext,
        config: AgentConfig | None = None,
        model: ChatModel | None = None,
        server: Any = None,
        clock=datetime.now,
    ):
        self.guest = guest
        self.config = config or AgentConfig()
        self.model = model or OllamaChatModel(self.config)
        self.server = server if server is not None else default_server(self.config)
        self.clock = clock
        self.messages: list[dict] = [{"role": "system", "content": ""}]
        self._paused: _Paused | None = None

    @property
    def pending(self) -> PendingAction | None:
        return self._paused.action if self._paused else None

    def _connect(self) -> AbstractAsyncContextManager[Client]:
        return Client(self.server)

    async def send(self, text: str) -> AgentTurn:
        """Handle one guest message: run the tool loop until an answer, an approval pause or the step limit."""
        trace: list[TraceEvent] = [TraceEvent(0, "user", text)]
        if self._paused:
            self._add_tool_result(self._paused.action.tool, SUPERSEDED_RESULT)
            trace.append(TraceEvent(0, "decision", f"{self._paused.action.tool} dropped: guest moved on"))
            self._paused = None
        self.messages[0]["content"] = SYSTEM_PROMPT.format(now=self.clock())
        self.messages.append({"role": "user", "content": text})
        return await self._run(steps_done=0, trace=trace)

    async def decide(self, approved: bool) -> AgentTurn:
        """Resolve the action waiting for approval, then let the loop continue to a reply."""
        if not self._paused:
            raise RuntimeError("There is no action waiting for approval.")
        paused, self._paused = self._paused, None
        action = paused.action
        trace = [TraceEvent(paused.steps_done, "decision", f"{action.tool} {'APPROVED' if approved else 'REJECTED'}")]
        try:
            if approved:
                async with self._connect() as client:
                    result, is_error = await self._call_tool(client, action.tool, action.arguments, dry_run=False)
                trace.append(TraceEvent(paused.steps_done, "tool_error" if is_error else "tool_result", result))
            else:
                # A rejection ends the turn in code: nothing runs and the reply doesn't depend on the model.
                self._add_tool_result(action.tool, REJECTED_RESULT)
                text = "Okay, I haven't made any changes. Your booking is exactly as it was."
                self.messages.append({"role": "assistant", "content": text})
                trace.append(TraceEvent(paused.steps_done, "reply", text))
                return AgentTurn(text, "done", trace)
        except Exception as e:  # MCP server unreachable etc.
            return self._fail(trace, paused.steps_done, f"I couldn't complete that action: {_root_cause(e)}")
        self._add_tool_result(action.tool, result)
        return await self._run(steps_done=paused.steps_done, trace=trace)

    async def _run(self, steps_done: int, trace: list[TraceEvent]) -> AgentTurn:
        try:
            async with self._connect() as client:
                return await self._loop(client, steps_done, trace)
        except Exception as e:  # model or MCP server unreachable: reply, don't crash
            cause = _root_cause(e)
            return self._fail(trace, steps_done, f"Sorry, something went wrong on our side ({type(cause).__name__}: {cause}).")

    async def _loop(self, client: Client, steps_done: int, trace: list[TraceEvent]) -> AgentTurn:
        listed = (await client.list_tools()).tools
        tool_names = {t.name for t in listed}
        tools = [
            {"type": "function", "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema}}
            for t in listed
        ]
        while True:
            reply = await self.model.chat(self.messages, tools)
            if not reply.tool_calls:
                text = reply.content.strip() or "Sorry, I don't have an answer for that."
                self.messages.append({"role": "assistant", "content": text})
                trace.append(TraceEvent(steps_done, "reply", text))
                return AgentTurn(text, "done", trace)

            if steps_done >= self.config.max_steps:
                text = (
                    f"I stopped after {self.config.max_steps} tool step(s) without finishing this request, "
                    "so nothing more was done. Please rephrase or ask one thing at a time."
                )
                self.messages.append({"role": "assistant", "content": text})
                trace.append(TraceEvent(steps_done, "stop", f"step limit {self.config.max_steps} reached"))
                return AgentTurn(text, "step_limit", trace)

            steps_done += 1
            self.messages.append(
                {
                    "role": "assistant",
                    "content": reply.content,
                    "tool_calls": [{"function": {"name": c.name, "arguments": c.arguments}} for c in reply.tool_calls],
                }
            )
            if reply.content.strip():
                trace.append(TraceEvent(steps_done, "model", reply.content.strip()))

            for i, call in enumerate(reply.tool_calls):
                trace.append(TraceEvent(steps_done, "tool_call", f"{call.name}({json.dumps(call.arguments)})"))
                if call.name not in tool_names:
                    result, is_error = f"Unknown tool '{call.name}'. Available: {', '.join(sorted(tool_names))}.", True
                elif self.config.needs_approval(call.name):
                    result, is_error = await self._call_tool(client, call.name, call.arguments, dry_run=True)
                    if not is_error:
                        action = PendingAction(call.name, call.arguments, result)
                        trace.append(TraceEvent(steps_done, "approval", f"paused for guest approval: {result}"))
                        for later in reply.tool_calls[i + 1 :]:
                            self._add_tool_result(later.name, SKIPPED_RESULT)
                        self._paused = _Paused(action, steps_done)
                        return AgentTurn(f"{result}\n\nDo you approve?", "awaiting_approval", trace, action)
                else:
                    result, is_error = await self._call_tool(client, call.name, call.arguments, dry_run=False)
                trace.append(TraceEvent(steps_done, "tool_error" if is_error else "tool_result", result))
                self._add_tool_result(call.name, f"Error: {result}" if is_error else result)

    async def _call_tool(self, client: Client, name: str, arguments: dict, dry_run: bool) -> tuple[str, bool]:
        try:
            result = await client.call_tool(name, arguments, meta=self.guest.to_meta(dry_run=dry_run))
        except Exception as e:
            return f"The tool failed: {e}", True
        text = "\n".join(getattr(c, "text", "") for c in result.content).strip()
        return text or "(no output)", bool(result.is_error)

    def _add_tool_result(self, tool: str, content: str) -> None:
        self.messages.append({"role": "tool", "tool_name": tool, "content": content})

    def _fail(self, trace: list[TraceEvent], step: int, text: str) -> AgentTurn:
        trace.append(TraceEvent(step, "stop", text))
        return AgentTurn(text, "error", trace)
