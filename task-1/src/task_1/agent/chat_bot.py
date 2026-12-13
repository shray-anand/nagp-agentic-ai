import json
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Command, interrupt
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from task_1.agent.config import DATA_FILE, PROJECT_ROOT, AgentConfig
from task_1.api.context import GuestContext

CONTENT = json.loads(Path(__file__).with_name("content.json").read_text(encoding="utf-8"))
SYSTEM_PROMPT = "\n".join(CONTENT["system_prompt"])
MESSAGES = CONTENT["messages"]

MCP_SERVER = StdioServerParameters(
    command=sys.executable,
    args=["-m", "task_1.api.mcp_server"],
    env={"SUNRISE_DATA_FILE": str(DATA_FILE)},
    cwd=PROJECT_ROOT,
)


class State(MessagesState):
    """The chat messages plus the tool steps used by the current request."""

    steps: int


class ConciergeAgent:
    """LangGraph agent for one logged-in guest, using the Sunrise Hostel MCP tools."""

    def __init__(self, guest: GuestContext, config: AgentConfig | None = None, llm=None, server=MCP_SERVER, clock=datetime.now):
        """Build the graph: agent -> tools -> agent ..., with an approval step that pauses the graph."""
        self.guest = guest
        self.config = config or AgentConfig()
        self.llm = llm
        self.server = server
        self.clock = clock
        self.pending = None
        self.trace: list[str] = []
        self.thread = {"configurable": {"thread_id": uuid4().hex}}

        graph = StateGraph(State)
        graph.add_node("agent", self.agent_node)
        graph.add_node("tools", self.tools_node)
        graph.add_node("approval", self.approval_node)
        graph.add_edge(START, "agent")
        graph.add_conditional_edges("agent", lambda s: "tools" if s["messages"][-1].tool_calls else END)
        graph.add_conditional_edges("tools", lambda s: "approval" if self.pending else "agent")
        graph.add_conditional_edges("approval", lambda s: END if isinstance(s["messages"][-1], AIMessage) else "agent")
        self.graph = graph.compile(checkpointer=InMemorySaver())

    async def send(self, text: str) -> str:
        """Handle a guest message and return the reply, or the proposed action if it needs approval."""
        self.trace = [f"user: {text}"]
        return await self.run({"messages": [HumanMessage(text)], "steps": 0})

    async def decide(self, approved: bool) -> str:
        """Resume the paused graph with the guest's decision and return the reply."""
        self.trace = [f"guest {'approved' if approved else 'rejected'} the action"]
        return await self.run(Command(resume=approved))

    async def run(self, graph_input) -> str:
        """Run the graph with an open MCP connection and return the text to show the guest."""
        try:
            async with Client(self.server) as client:
                self.client = client
                self.tools = [
                    {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
                    for t in (await client.list_tools()).tools
                ]
                result = await self.graph.ainvoke(graph_input, self.thread)
        except Exception as e:
            while isinstance(e, ExceptionGroup):
                e = e.exceptions[0]
            return MESSAGES["error"].format(error=e)
        if self.pending:
            return MESSAGES["approval_question"].format(preview=self.pending["preview"])
        return result["messages"][-1].text

    async def agent_node(self, state: State) -> dict:
        """Ask the model for its next step; stop with a clear message once the step limit is reached."""
        llm = self.llm or ChatOllama(model=self.config.model, temperature=0, reasoning=False, keep_alive="1h")
        prompt = SystemMessage(SYSTEM_PROMPT.format(now=self.clock()))
        reply = await llm.bind_tools(self.tools).ainvoke([prompt, *state["messages"]])
        if reply.tool_calls and state["steps"] >= self.config.max_steps:
            self.trace.append(f"stopped: step limit of {self.config.max_steps} reached")
            return {"messages": [AIMessage(MESSAGES["step_limit"].format(max_steps=self.config.max_steps))]}
        return {"messages": [reply], "steps": state["steps"] + 1}

    async def tools_node(self, state: State) -> dict:
        """Run read-only tools. Hold back an approval tool and hand it to the approval step."""
        results = []
        for call in state["messages"][-1].tool_calls:
            if call["name"] in self.config.approval_tools:
                self.pending = {"call": call, "preview": self.proposal(call)}
                self.trace.append(f"waiting for approval: {call['name']}({json.dumps(call['args'])})")
                break
            text, _ = await self.call_tool(call)
            results.append(ToolMessage(text, tool_call_id=call["id"]))
        return {"messages": results}

    async def approval_node(self, state: State) -> dict:
        """Pause the graph until the guest decides; run the real call only if they approve."""
        approved = interrupt(self.pending["preview"])
        call, self.pending = self.pending["call"], None
        if not approved:
            rejected = ToolMessage(MESSAGES["rejected_tool_result"], tool_call_id=call["id"])
            return {"messages": [rejected, AIMessage(MESSAGES["rejected_reply"])]}
        text, _ = await self.call_tool(call)
        return {"messages": [ToolMessage(text, tool_call_id=call["id"])]}

    def proposal(self, call: dict) -> str:
        """Describe the action the guest is asked to approve."""
        time = call["args"].get("requested_time")
        return MESSAGES["proposals"][call["name"]].format(room=self.guest.room, when=f"at {time}" if time else "now")

    async def call_tool(self, call: dict) -> tuple[str, bool]:
        """Call an MCP tool, sending the guest's id and room as request metadata."""
        self.trace.append(f"tool call: {call['name']}({json.dumps(call['args'])})")
        result = await self.client.call_tool(call["name"], call["args"], meta=self.guest.to_meta())
        text = result.content[0].text if result.content else ""
        self.trace.append(f"{'tool error' if result.is_error else 'tool result'}: {text}")
        return text, result.is_error
