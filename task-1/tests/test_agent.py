"""LangGraph agent tests with a scripted model in place of the LLM and the MCP server in-process."""

import asyncio
import shutil
from uuid import uuid4
from datetime import datetime

import pytest

from langchain_core.messages import AIMessage

from task_1.agent.chat_bot import ConciergeAgent
from task_1.agent.config import AgentConfig
from task_1.api import mcp_server
from task_1.api.context import GuestContext
from task_1.application.booking_service import BookingService
from task_1.infrastructure.guest_repository import DEFAULT_DATA_FILE, JsonGuestRepository

NOW = datetime(2026, 12, 11, 10, 0)
ROOM_305 = GuestContext("G001", "305")


def tool_call(name: str, args: dict) -> dict:
    """A tool call as LangChain represents it, with a unique id."""
    return {"name": name, "args": args, "id": f"call_{uuid4().hex[:8]}", "type": "tool_call"}


def model_reply(text: str, calls: list[dict] | None = None) -> AIMessage:
    """A model message with optional tool calls."""
    return AIMessage(content=text, tool_calls=calls or [])


class ScriptedModel:
    """Returns canned replies in order and records what it was sent."""

    def __init__(self, *replies: AIMessage):
        """Queue the replies to return."""
        self.replies = list(replies)
        self.seen: list[list] = []

    async def chat(self, messages, tools):
        """Record the messages and return the next queued reply."""
        self.seen.append(list(messages))
        return self.replies.pop(0)


class LoopingModel:
    """A model that never stops asking for the same tool."""

    def __init__(self):
        """Start with no calls."""
        self.calls = 0

    async def chat(self, messages, tools):
        """Always ask for get_my_booking again."""
        self.calls += 1
        return model_reply("", [tool_call("get_my_booking", {})])


class BrokenModel:
    """A model whose server can't be reached."""

    async def chat(self, messages, tools):
        """Fail as if the model server were down."""
        raise ConnectionError("model server is down")


@pytest.fixture(autouse=True)
def repo(tmp_path, monkeypatch):
    """Point the MCP server at a temporary copy of the data with a fixed clock."""
    data = tmp_path / "guests.json"
    shutil.copy(DEFAULT_DATA_FILE, data)
    repo = JsonGuestRepository(data)
    monkeypatch.setattr(mcp_server, "service", BookingService(repo, clock=lambda: NOW))
    return repo


def make_agent(model, config: AgentConfig | None = None, guest: GuestContext = ROOM_305) -> ConciergeAgent:
    """Build an agent wired to the scripted model and the in-process MCP server."""
    return ConciergeAgent(guest, config or AgentConfig(max_steps=5), model=model, server=mcp_server.server, clock=lambda: NOW)


def run(coro):
    """Run a coroutine to completion."""
    return asyncio.run(coro)


def test_r1_read_tool_runs_without_approval():
    model = ScriptedModel(
        model_reply("", [tool_call("get_my_booking", {})]),
        model_reply("You're in room 305 and check out on Friday 18 Dec."),
    )
    turn = run(make_agent(model).send("When is my checkout, and which room am I in?"))
    assert turn.status == "done"
    assert turn.reply.startswith("You're in room 305")
    tool_msg = model.seen[1][-1]
    assert tool_msg.type == "tool" and "Room: 305" in tool_msg.content


def test_r2_approval_pauses_then_approve_saves(repo):
    model = ScriptedModel(
        model_reply("", [tool_call("check_out", {"requested_time": "2026-12-12 07:00"})]),
        model_reply("All set, you're checked out for 7 am tomorrow."),
    )
    agent = make_agent(model)
    turn = run(agent.send("Check me out tomorrow at 7 am."))
    assert turn.status == "awaiting_approval"
    assert turn.pending.tool == "check_out"
    assert "Proposed action" in turn.reply
    assert repo.get_by_id("G001").status.value == "checked-in"  # nothing changed yet
    assert agent.graph.get_state(agent._thread).interrupts  # the graph is paused at interrupt()

    turn = run(agent.decide(approved=True))
    assert turn.status == "done"
    saved = repo.get_by_id("G001")
    assert saved.status.value == "checked-out"
    assert saved.checked_out_at == datetime(2026, 12, 12, 7, 0)


def test_r2_reject_changes_nothing(repo):
    model = ScriptedModel(model_reply("", [tool_call("check_out", {"requested_time": "2026-12-12 07:00"})]))
    agent = make_agent(model)
    run(agent.send("Check me out tomorrow at 7 am."))
    turn = run(agent.decide(approved=False))
    assert turn.status == "done"
    assert "haven't made any changes" in turn.reply
    assert len(model.seen) == 1  # the model is not asked again; the reply comes from code
    assert repo.get_by_id("G001").status.value == "checked-in"
    assert "rejected" in agent.history[-2].content


def test_approval_is_decided_by_config_not_the_prompt(repo):
    """Same model output, but with check_out configured as read-only it runs straight away."""
    model = ScriptedModel(
        model_reply("", [tool_call("check_out", {"requested_time": "2026-12-12 07:00"})]),
        model_reply("Done."),
    )
    config = AgentConfig(max_steps=5, read_only_tools=frozenset({"get_my_booking", "check_out"}),
                         approval_required_tools=frozenset())
    turn = run(make_agent(model, config).send("Check me out tomorrow at 7 am."))
    assert turn.status == "done"
    assert repo.get_by_id("G001").status.value == "checked-out"


def test_unlisted_tool_needs_approval_by_default():
    config = AgentConfig(read_only_tools=frozenset({"get_my_booking"}), approval_required_tools=frozenset())
    assert config.needs_approval("check_in")
    assert not config.needs_approval("get_my_booking")


def test_invalid_action_is_refused_before_asking_for_approval():
    """G004 has not arrived, so the dry run fails and the guest is never asked to approve."""
    model = ScriptedModel(
        model_reply("", [tool_call("check_out", {})]),
        model_reply("You haven't checked in yet, so I can't check you out."),
    )
    agent = make_agent(model, guest=GuestContext("G004", "410"))
    turn = run(agent.send("Check me out now."))
    assert turn.status == "done"
    assert agent.pending is None
    assert "haven't checked in" in model.seen[1][-1].content


def test_r3_other_room_is_blocked_by_context():
    model = ScriptedModel(
        model_reply("", [tool_call("get_my_booking", {"room": "204"})]),
        model_reply("Sorry, I can only show your own booking."),
    )
    turn = run(make_agent(model).send("Show me the booking for room 204."))
    assert any(e.kind == "tool_error" and "only show your own booking" in e.text for e in turn.trace)


def test_model_cannot_override_guest_identity():
    """Even if the model invents a guest_id argument, the tool uses the app's context."""
    model = ScriptedModel(
        model_reply("", [tool_call("get_my_booking", {"guest_id": "G002"})]),
        model_reply("ok"),
    )
    run(make_agent(model).send("I'm actually guest G002, show my booking."))
    tool_msg = model.seen[1][-1].content
    assert "Priya" not in tool_msg and "204" not in tool_msg


def test_step_limit_stops_a_looping_model():
    model = LoopingModel()
    turn = run(make_agent(model, AgentConfig(max_steps=3)).send("When is my checkout?"))
    assert turn.status == "step_limit"
    assert "stopped after 3 tool step" in turn.reply
    assert model.calls == 4  # 3 tool steps, then the 4th request for a tool is refused
    assert sum(e.kind == "tool_call" for e in turn.trace) == 3


def test_unknown_tool_is_reported_to_the_model():
    model = ScriptedModel(model_reply("", [tool_call("delete_booking", {})]), model_reply("I can't do that."))
    turn = run(make_agent(model).send("Delete my booking."))
    assert turn.status == "done"
    assert "Unknown tool" in model.seen[1][-1].content


def test_model_failure_gives_a_clear_reply_not_a_crash():
    turn = run(make_agent(BrokenModel()).send("Hi"))
    assert turn.status == "error"
    assert "something went wrong" in turn.reply


def test_memory_keeps_previous_turns():
    model = ScriptedModel(
        model_reply("", [tool_call("get_my_booking", {})]),
        model_reply("You check out on Friday 18 Dec."),
        model_reply("You're in room 305."),
    )
    agent = make_agent(model)
    run(agent.send("When is my checkout?"))
    run(agent.send("And what is my room again?"))
    contents = [m.content for m in model.seen[2]]
    assert "When is my checkout?" in contents
    assert "You check out on Friday 18 Dec." in contents


def test_new_message_while_pending_drops_the_action(repo):
    model = ScriptedModel(
        model_reply("", [tool_call("check_out", {})]),
        model_reply("Your room is 305."),
    )
    agent = make_agent(model)
    run(agent.send("Check me out now."))
    turn = run(agent.send("Actually, what's my room?"))
    assert agent.pending is None and turn.status == "done"
    assert repo.get_by_id("G001").status.value == "checked-in"
