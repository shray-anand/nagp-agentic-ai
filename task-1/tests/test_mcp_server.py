import asyncio
import shutil
from datetime import datetime

import pytest
from mcp.client import Client

from task_1.api import mcp_server
from task_1.application.booking_service import BookingService
from task_1.infrastructure.guest_repository import DEFAULT_DATA_FILE, JsonGuestRepository

ROOM_305 = {"sunrise/guest_id": "G001", "sunrise/room": "305"}


@pytest.fixture(autouse=True)
def temp_service(tmp_path, monkeypatch):
    """Point the MCP server at a temporary copy of the data with a fixed clock."""
    data = tmp_path / "guests.json"
    shutil.copy(DEFAULT_DATA_FILE, data)
    repo = JsonGuestRepository(data)
    monkeypatch.setattr(mcp_server, "service", BookingService(repo, clock=lambda: datetime(2026, 12, 11, 10, 0)))
    return repo


def call(tool: str, args: dict | None = None, meta: dict | None = None):
    """Call a tool on the in-process MCP server; return (is_error, text)."""
    async def run():
        async with Client(mcp_server.server) as client:
            return await client.call_tool(tool, args or {}, meta=meta)

    result = asyncio.run(run())
    return result.is_error, result.content[0].text


def test_lists_three_tools():
    async def run():
        async with Client(mcp_server.server) as client:
            return await client.list_tools()

    tools = {t.name: t for t in asyncio.run(run()).tools}
    assert set(tools) == {"get_my_booking", "check_in", "check_out"}
    for tool in tools.values():
        assert "guest_id" not in tool.input_schema.get("properties", {})


def test_r1_own_booking():
    is_error, text = call("get_my_booking", meta=ROOM_305)
    assert not is_error
    assert "Room: 305" in text and "Friday 18 Dec 2026" in text


def test_r3_other_room_blocked_by_context():
    is_error, text = call("get_my_booking", {"room": "204"}, meta=ROOM_305)
    assert is_error
    assert "only show your own booking" in text


def test_no_session_is_refused():
    is_error, text = call("get_my_booking")
    assert is_error
    assert "No logged-in guest" in text


def test_r2_dry_run_previews_without_saving(temp_service):
    is_error, text = call("check_out", {"requested_time": "2026-12-12 07:00"}, meta={**ROOM_305, "sunrise/dry_run": True})
    assert not is_error
    assert text.startswith("Proposed action")
    assert temp_service.get_by_id("G001").status.value == "checked-in"


def test_r2_real_checkout_saves(temp_service):
    is_error, text = call("check_out", {"requested_time": "2026-12-12 07:00"}, meta=ROOM_305)
    assert not is_error
    assert text.startswith("Done")
    assert temp_service.get_by_id("G001").status.value == "checked-out"


def test_invalid_action_is_a_clear_error():
    is_error, text = call("check_out", meta={"sunrise/guest_id": "G004", "sunrise/room": "410"})
    assert is_error
    assert "haven't checked in" in text
