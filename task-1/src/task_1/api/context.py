"""The app-supplied context that MCP tools read.

The app (not the model) knows who is logged in. It sends the guest id and room in the
request's `_meta` on every tool call, so the model can neither supply nor override them.
"""

from dataclasses import dataclass

GUEST_ID_KEY = "sunrise/guest_id"
ROOM_KEY = "sunrise/room"
DRY_RUN_KEY = "sunrise/dry_run"


@dataclass(frozen=True)
class GuestContext:
    guest_id: str
    room: str

    def to_meta(self, dry_run: bool = False) -> dict[str, object]:
        return {GUEST_ID_KEY: self.guest_id, ROOM_KEY: self.room, DRY_RUN_KEY: dry_run}
