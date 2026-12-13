import json
import sys
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal, Protocol, TypedDict
from uuid import uuid4

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph, add_messages
from langgraph.types import Command, interrupt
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
REJECTED_REPLY = "Okay, I haven't made any changes. Your booking is exactly as it was."
SUPERSEDED_RESULT = "The guest moved on without approving this action, so nothing was changed."
SKIPPED_RESULT = "Not run: only one action can wait for approval at a time. Ask again after this one is settled."
EMPTY_REPLY = "Sorry, I don't have an answer for that."


def step_limit_reply(max_steps: int) -> str:
    """The message shown when a request uses up its tool steps."""
    return (
        f"I stopped after {max_steps} tool step(s) without finishing this request, "
        "so nothing more was done. Please rephrase or ask one thing at a time."
    )


class ChatModel(Protocol):
    """The language model interface the agent uses."""

    async def chat(self, messages: list[AnyMessage], tools: list[dict]) -> AIMessage:
        """Send the chat history and tool list; return the model's next message."""
        ...


class OllamaChatModel:
    """ChatModel backed by LangChain's ChatOllama, local or cloud."""

    def __init__(self, config: AgentConfig):
        """Keep the config that holds the model, host, API key and thinking settings."""
        self._config = config

    async def chat(self, messages: list[AnyMessage], tools: list[dict]) -> AIMessage:
        """Ask the model for its next message. Uses a new client per call, as Streamlit runs each request in a fresh event loop."""
        c = self._config
        headers = {"Authorization": f"Bearer {c.ollama_api_key}"} if c.ollama_api_key else None
        llm = ChatOllama(
            model=c.model,
            base_url=c.ollama_host,
            temperature=0,
            reasoning=c.think,
            client_kwargs={"headers": headers} if headers else {},
        )
        return await llm.bind_tools(tools).ainvoke(messages)


TraceKind = Literal["user", "model", "tool_call", "tool_result", "tool_error", "approval", "decision", "stop", "reply"]


@dataclass(frozen=True)
class TraceEvent:
    """One step of the agent's work, shown in the trace."""

    step: int
    kind: TraceKind
    text: str

    def __str__(self) -> str:
        """Format the event as one trace line."""
        return f"[step {self.step}] {self.kind:<11} {self.text}"


@dataclass(frozen=True)
class PendingAction:
    """A check-in or checkout waiting for the guest's approval, with its preview."""

    tool: str
    arguments: dict[str, Any]
    preview: str


@dataclass
class AgentTurn:
    """The result of one send() or decide() call."""

    reply: str
    status: Literal["done", "awaiting_approval", "step_limit", "error"]
    trace: list[TraceEvent]
    pending: PendingAction | None = None


class AgentState(TypedDict):
    """Graph state: the chat history, tool steps used this request, and any action awaiting approval."""

    messages: Annotated[list[AnyMessage], add_messages]
    steps: int
    pending: dict | None


def _root_cause(e: BaseException) -> BaseException:
    """Unwrap the ExceptionGroups that anyio raises, to report the real error."""
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    return e


def default_server(config: AgentConfig) -> StdioServerParameters:
    """Launch the Sunrise MCP server as a subprocess over stdio."""
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "task_1.api.mcp_server"],
        env={"SUNRISE_DATA_FILE": str(config.data_file)},
        cwd=PROJECT_ROOT,
    )


class ConciergeAgent:
    """LangGraph agent over MCP tools, with a step limit, code-enforced approval and checkpointed memory."""

    def __init__(
        self,
        guest: GuestContext,
        config: AgentConfig | None = None,
        model: ChatModel | None = None,
        server: Any = None,
        clock=datetime.now,
    ):
        """Set up the agent and its graph for one logged-in guest, with an empty chat history."""
        self.guest = guest
        self.config = config or AgentConfig()
        self.model = model or OllamaChatModel(self.config)
        self.server = server if server is not None else default_server(self.config)
        self.clock = clock
        self.graph = self._build_graph()
        self._thread = {"configurable": {"thread_id": uuid4().hex}}
        self._pending: PendingAction | None = None
        self._client: Client | None = None
        self._tool_specs: list[dict] = []
        self._tool_names: set[str] = set()
        self._trace: list[TraceEvent] = []
        self._status: Literal["done", "step_limit"] = "done"

    def _build_graph(self):
        """Wire the graph: agent -> tools -> agent ..., with an approval node that pauses via interrupt()."""
        graph = StateGraph(AgentState)
        graph.add_node("agent", self._agent_node)
        graph.add_node("tools", self._tools_node)
        graph.add_node("approval", self._approval_node, destinations=("agent", END))
        graph.add_edge(START, "agent")
        graph.add_conditional_edges("agent", self._after_agent, ["tools", END])
        graph.add_conditional_edges("tools", self._after_tools, ["agent", "approval"])
        return graph.compile(checkpointer=InMemorySaver())

    @property
    def pending(self) -> PendingAction | None:
        """The action waiting for approval, if any."""
        return self._pending

    @property
    def history(self) -> list[AnyMessage]:
        """The session's chat history, as stored by the checkpointer."""
        return self.graph.get_state(self._thread).values.get("messages", [])

    def _connect(self) -> AbstractAsyncContextManager[Client]:
        """Open a connection to the MCP server."""
        return Client(self.server)

    async def send(self, text: str) -> AgentTurn:
        """Handle one guest message: run the graph until an answer, an approval pause or the step limit."""
        self._trace = [TraceEvent(0, "user", text)]
        graph_input = {"messages": [HumanMessage(text)], "steps": 0, "pending": None}
        return await self._invoke(graph_input, drop_pending=self._pending is not None)

    async def decide(self, approved: bool) -> AgentTurn:
        """Resume the paused graph with the guest's decision. A rejection gets a fixed reply from code."""
        if not self._pending:
            raise RuntimeError("There is no action waiting for approval.")
        self._trace = []
        return await self._invoke(Command(resume={"approved": approved}))

    async def _invoke(self, graph_input: Any, drop_pending: bool = False) -> AgentTurn:
        """Run the graph over a new MCP connection and turn the outcome into an AgentTurn."""
        self._status = "done"
        config = {**self._thread, "recursion_limit": 3 * self.config.max_steps + 6}
        try:
            async with self._connect() as client:
                self._client = client
                listed = (await client.list_tools()).tools
                self._tool_names = {t.name for t in listed}
                self._tool_specs = [
                    {"type": "function", "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema}}
                    for t in listed
                ]
                if drop_pending:
                    await self.graph.ainvoke(Command(resume={"superseded": True}), config)
                await self.graph.ainvoke(graph_input, config)
        except GraphRecursionError:
            self._trace.append(TraceEvent(self.config.max_steps, "stop", "graph recursion limit reached"))
            return AgentTurn(step_limit_reply(self.config.max_steps), "step_limit", self._trace)
        except Exception as e:
            cause = _root_cause(e)
            text = f"Sorry, something went wrong on our side ({type(cause).__name__}: {cause})."
            self._trace.append(TraceEvent(0, "stop", text))
            return AgentTurn(text, "error", self._trace)
        finally:
            self._client = None

        snapshot = self.graph.get_state(self._thread)
        if snapshot.interrupts:
            value = snapshot.interrupts[0].value
            self._pending = PendingAction(value["tool"], value["arguments"], value["preview"])
            return AgentTurn(f"{self._pending.preview}\n\nDo you approve?", "awaiting_approval", self._trace, self._pending)
        self._pending = None
        return AgentTurn(snapshot.values["messages"][-1].text, self._status, self._trace)

    async def _agent_node(self, state: AgentState) -> dict:
        """Ask the model for its next step; stop with a clear message once the tool steps are used up."""
        steps = state["steps"]
        system = SystemMessage(SYSTEM_PROMPT.format(now=self.clock()))
        reply = await self.model.chat([system, *state["messages"]], self._tool_specs)
        if not reply.tool_calls:
            text = reply.text.strip() or EMPTY_REPLY
            self._trace.append(TraceEvent(steps, "reply", text))
            return {"messages": [AIMessage(text)]}
        if steps >= self.config.max_steps:
            self._status = "step_limit"
            self._trace.append(TraceEvent(steps, "stop", f"step limit {self.config.max_steps} reached"))
            return {"messages": [AIMessage(step_limit_reply(self.config.max_steps))]}
        if reply.text.strip():
            self._trace.append(TraceEvent(steps + 1, "model", reply.text.strip()))
        return {"messages": [reply], "steps": steps + 1}

    @staticmethod
    def _after_agent(state: AgentState) -> str:
        """Go to the tools node if the model asked for tools, otherwise finish."""
        last = state["messages"][-1]
        return "tools" if isinstance(last, AIMessage) and last.tool_calls else END

    async def _tools_node(self, state: AgentState) -> dict:
        """Run read-only tools; dry-run the first approval tool and hand it to the approval node."""
        step = state["steps"]
        calls = state["messages"][-1].tool_calls
        results: list[ToolMessage] = []
        for i, call in enumerate(calls):
            name, args = call["name"], call["args"]
            self._trace.append(TraceEvent(step, "tool_call", f"{name}({json.dumps(args)})"))
            if name not in self._tool_names:
                text, is_error = f"Unknown tool '{name}'. Available: {', '.join(sorted(self._tool_names))}.", True
            elif self.config.needs_approval(name):
                text, is_error = await self._call_tool(name, args, dry_run=True)
                if not is_error:
                    self._trace.append(TraceEvent(step, "approval", f"paused for guest approval: {text}"))
                    results += [ToolMessage(SKIPPED_RESULT, tool_call_id=c["id"], name=c["name"]) for c in calls[i + 1 :]]
                    pending = {"tool": name, "arguments": args, "preview": text, "tool_call_id": call["id"]}
                    return {"messages": results, "pending": pending}
            else:
                text, is_error = await self._call_tool(name, args, dry_run=False)
            self._trace.append(TraceEvent(step, "tool_error" if is_error else "tool_result", text))
            results.append(ToolMessage(f"Error: {text}" if is_error else text, tool_call_id=call["id"], name=name))
        return {"messages": results, "pending": None}

    @staticmethod
    def _after_tools(state: AgentState) -> str:
        """Go to the approval node if an action is waiting, otherwise back to the model."""
        return "approval" if state["pending"] else "agent"

    async def _approval_node(self, state: AgentState) -> Command:
        """Pause with interrupt() until decide() resumes the graph; run the real call only if approved."""
        pending = state["pending"]
        decision = interrupt(pending)
        step, name, call_id = state["steps"], pending["tool"], pending["tool_call_id"]
        if decision.get("superseded"):
            self._trace.append(TraceEvent(0, "decision", f"{name} dropped: guest moved on"))
            message = ToolMessage(SUPERSEDED_RESULT, tool_call_id=call_id, name=name)
            return Command(update={"messages": [message], "pending": None}, goto=END)
        if not decision.get("approved"):
            self._trace.append(TraceEvent(step, "decision", f"{name} REJECTED"))
            self._trace.append(TraceEvent(step, "reply", REJECTED_REPLY))
            messages = [ToolMessage(REJECTED_RESULT, tool_call_id=call_id, name=name), AIMessage(REJECTED_REPLY)]
            return Command(update={"messages": messages, "pending": None}, goto=END)
        self._trace.append(TraceEvent(step, "decision", f"{name} APPROVED"))
        text, is_error = await self._call_tool(name, pending["arguments"], dry_run=False)
        self._trace.append(TraceEvent(step, "tool_error" if is_error else "tool_result", text))
        message = ToolMessage(f"Error: {text}" if is_error else text, tool_call_id=call_id, name=name)
        return Command(update={"messages": [message], "pending": None}, goto="agent")

    async def _call_tool(self, name: str, arguments: dict, dry_run: bool) -> tuple[str, bool]:
        """Call an MCP tool with the guest context in the request metadata. Returns (text, is_error)."""
        try:
            result = await self._client.call_tool(name, arguments, meta=self.guest.to_meta(dry_run=dry_run))
        except Exception as e:
            return f"The tool failed: {e}", True
        text = "\n".join(getattr(c, "text", "") for c in result.content).strip()
        return text or "(no output)", bool(result.is_error)
