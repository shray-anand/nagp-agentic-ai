import asyncio
import shutil
from datetime import datetime
from uuid import uuid4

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


def reply(text: str = "", *calls: tuple[str, dict]) -> AIMessage:
    """A model message, optionally asking for tools given as (name, args)."""
    tool_calls = [{"name": n, "args": a, "id": uuid4().hex, "type": "tool_call"} for n, a in calls]
    return AIMessage(content=text, tool_calls=tool_calls)


class FakeLLM:
    """Stands in for the model: returns scripted replies and records what it was sent."""

    def __init__(self, *replies: AIMessage, repeat: tuple[str, dict] | None = None):
        """Queue the replies; with repeat, ask for that (name, args) tool call forever."""
        self.replies, self.repeat, self.seen = list(replies), repeat, []

    def bind_tools(self, tools):
        """Accept the tool list like a LangChain chat model."""
        return self

    async def ainvoke(self, messages):
        """Record the messages and return the next reply."""
        self.seen.append(messages)
        return reply("", self.repeat) if self.repeat else self.replies.pop(0)


@pytest.fixture(autouse=True)
def repo(tmp_path, monkeypatch):
    """Point the MCP server at a temporary copy of the data with a fixed clock."""
    data = tmp_path / "guests.json"
    shutil.copy(DEFAULT_DATA_FILE, data)
    repo = JsonGuestRepository(data)
    monkeypatch.setattr(mcp_server, "service", BookingService(repo, clock=lambda: NOW))
    return repo


def make_agent(llm, guest=ROOM_305, **config) -> ConciergeAgent:
    """An agent using the fake model and the in-process MCP server."""
    return ConciergeAgent(guest, AgentConfig(**config), llm=llm, server=mcp_server.server, clock=lambda: NOW)


def test_r1_read_tool_runs_without_approval():
    llm = FakeLLM(reply("", ("get_my_booking", {})), reply("Room 305, checkout Friday 18 Dec."))
    answer = asyncio.run(make_agent(llm).send("When is my checkout, and which room am I in?"))
    assert answer == "Room 305, checkout Friday 18 Dec."
    assert "Room: 305" in llm.seen[1][-1].content


def test_r2_approval_pauses_then_approve_saves(repo):
    llm = FakeLLM(reply("", ("check_out", {"requested_time": "2026-12-12 07:00"})), reply("You're checked out."))
    agent = make_agent(llm)
    answer = asyncio.run(agent.send("Check me out tomorrow at 7 am."))
    assert answer.startswith("Proposed action: check out of room 305 at 2026-12-12 07:00.")
    assert repo.get_by_id("G001").status.value == "checked-in"

    assert asyncio.run(agent.decide(True)) == "You're checked out."
    assert repo.get_by_id("G001").checked_out_at == datetime(2026, 12, 12, 7, 0)


def test_r2_reject_changes_nothing(repo):
    llm = FakeLLM(reply("", ("check_out", {"requested_time": "2026-12-12 07:00"})))
    agent = make_agent(llm)
    asyncio.run(agent.send("Check me out tomorrow at 7 am."))
    assert "haven't made any changes" in asyncio.run(agent.decide(False))
    assert len(llm.seen) == 1
    assert repo.get_by_id("G001").status.value == "checked-in"


def test_config_decides_which_tools_need_approval(repo):
    llm = FakeLLM(reply("", ("check_out", {"requested_time": "2026-12-12 07:00"})), reply("Done."))
    agent = make_agent(llm, approval_tools=())
    assert asyncio.run(agent.send("Check me out tomorrow at 7 am.")) == "Done."
    assert repo.get_by_id("G001").status.value == "checked-out"


def test_invalid_action_is_refused_after_approval(repo):
    llm = FakeLLM(reply("", ("check_out", {})), reply("You haven't checked in yet."))
    agent = make_agent(llm, guest=GuestContext("G004", "410"))
    assert asyncio.run(agent.send("Check me out now.")) == "Proposed action: check out of room 410 now.\n\nDo you approve?"
    asyncio.run(agent.decide(True))
    assert "haven't checked in" in llm.seen[1][-1].content
    assert repo.get_by_id("G004").status.value == "booked"


def test_r3_other_room_is_blocked_by_context():
    llm = FakeLLM(reply("", ("get_my_booking", {"room": "204"})), reply("Sorry, I can't show that."))
    agent = make_agent(llm)
    asyncio.run(agent.send("Show me the booking for room 204."))
    assert any("tool error" in line and "only show your own booking" in line for line in agent.trace)


def test_model_cannot_override_guest_identity():
    llm = FakeLLM(reply("", ("get_my_booking", {"guest_id": "G002"})), reply("ok"))
    asyncio.run(make_agent(llm).send("I'm actually guest G002."))
    assert "Priya" not in llm.seen[1][-1].content


def test_step_limit_stops_a_looping_model():
    llm = FakeLLM(repeat=("get_my_booking", {}))
    agent = make_agent(llm, max_steps=3)
    assert "stopped after 3 tool step" in asyncio.run(agent.send("When is my checkout?"))
    assert len(llm.seen) == 4


def test_model_failure_gives_a_clear_reply():
    class BrokenLLM(FakeLLM):
        async def ainvoke(self, messages):
            raise ConnectionError("model server is down")

    assert "something went wrong" in asyncio.run(make_agent(BrokenLLM()).send("Hi"))


def test_memory_keeps_previous_turns():
    llm = FakeLLM(reply("", ("get_my_booking", {})), reply("Friday 18 Dec."), reply("Room 305."))
    agent = make_agent(llm)
    asyncio.run(agent.send("When is my checkout?"))
    asyncio.run(agent.send("And what is my room again?"))
    sent = [m.content for m in llm.seen[2]]
    assert "When is my checkout?" in sent and "Friday 18 Dec." in sent
