import os
from pathlib import Path

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from task_1.api.context import DRY_RUN_KEY, GUEST_ID_KEY, ROOM_KEY
from task_1.application.booking_service import BookingService
from task_1.domain.errors import BookingError
from task_1.domain.models import Guest
from task_1.infrastructure.guest_repository import DEFAULT_DATA_FILE, JsonGuestRepository

DATA_FILE = Path(os.environ.get("SUNRISE_DATA_FILE", DEFAULT_DATA_FILE))

server = MCPServer("sunrise-hostel", log_level=os.environ.get("SUNRISE_LOG_LEVEL", "WARNING"))
service = BookingService(JsonGuestRepository(DATA_FILE))


def _meta(ctx: Context) -> dict:
    """Return the request metadata as a dict."""
    return dict(ctx.request_context.meta or {})


def _session(ctx: Context) -> tuple[str, str]:
    """Return the logged-in guest id and room from the request metadata, or refuse."""
    meta = _meta(ctx)
    guest_id, room = meta.get(GUEST_ID_KEY), meta.get(ROOM_KEY)
    if not guest_id or not room:
        raise ToolError("No logged-in guest in this session, so I can't access any booking.")
    return str(guest_id), str(room)


def _is_dry_run(ctx: Context) -> bool:
    """Return True if the call should only preview the action, not save it."""
    return bool(_meta(ctx).get(DRY_RUN_KEY, False))


def _describe(guest: Guest) -> str:
    """Format a booking as plain text for the model."""
    text = (
        f"Guest: {guest.name}\n"
        f"Room: {guest.room}\n"
        f"Check-in date: {guest.check_in_date:%A %d %b %Y}\n"
        f"Checkout date: {guest.checkout_date:%A %d %b %Y}\n"
        f"Status: {guest.status.value}"
    )
    if guest.checked_out_at:
        text += f"\nChecked out at: {guest.checked_out_at:%A %d %b %Y, %H:%M}"
    return text


@server.tool(annotations=ToolAnnotations(read_only_hint=True))
def get_my_booking(ctx: Context, room: str | None = None) -> str:
    """Get the logged-in guest's own booking: room number, check-in date, checkout date and status.

    Use this for any question about the guest's stay. Leave `room` empty unless the
    guest explicitly names a room number; then pass that number so it can be checked.
    """
    guest_id, session_room = _session(ctx)
    try:
        guest = service.get_booking(guest_id, session_room, requested_room=room)
    except BookingError as e:
        raise ToolError(str(e)) from None
    return _describe(guest)


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
def check_in(ctx: Context) -> str:
    """Check the logged-in guest in to their room. Requires the guest's approval before it runs."""
    guest_id, _ = _session(ctx)
    dry_run = _is_dry_run(ctx)
    try:
        guest = service.check_in(guest_id, dry_run=dry_run)
    except BookingError as e:
        raise ToolError(str(e)) from None
    if dry_run:
        return f"Proposed action: check in {guest.name} to room {guest.room} now."
    return f"Done. {guest.name} is now checked in to room {guest.room}."


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
def check_out(ctx: Context, requested_time: str | None = None) -> str:
    """Check the logged-in guest out. Requires the guest's approval before it runs.

    `requested_time` is when the guest wants to check out, as 'YYYY-MM-DD HH:MM'
    (e.g. '2026-12-12 07:00'). Leave it empty to check out now.
    """
    guest_id, _ = _session(ctx)
    dry_run = _is_dry_run(ctx)
    try:
        guest = service.check_out(guest_id, requested_time, dry_run=dry_run)
    except BookingError as e:
        raise ToolError(str(e)) from None
    when = f"{guest.checked_out_at:%A %d %b %Y at %H:%M}"
    if dry_run:
        return f"Proposed action: check out {guest.name} from room {guest.room} on {when}."
    return f"Done. {guest.name} is checked out of room {guest.room} on {when}."


if __name__ == "__main__":
    server.run()
