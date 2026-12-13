from dataclasses import dataclass

GUEST_ID_KEY = "sunrise/guest_id"
ROOM_KEY = "sunrise/room"
DRY_RUN_KEY = "sunrise/dry_run"


@dataclass(frozen=True)
class GuestContext:
    """The logged-in guest's id and room, supplied by the app and never by the model."""
    guest_id: str
    room: str

    def to_meta(self, dry_run: bool = False) -> dict[str, object]:
        """Build the MCP request metadata the tools read the guest from."""
        return {GUEST_ID_KEY: self.guest_id, ROOM_KEY: self.room, DRY_RUN_KEY: dry_run}
