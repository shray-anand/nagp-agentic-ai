import json
from datetime import date, datetime
from pathlib import Path

from task_1.domain.models import BookingStatus, Guest

DEFAULT_DATA_FILE = Path(__file__).resolve().parents[3] / "data" / "guests.json"


class JsonGuestRepository:
    def __init__(self, path: Path = DEFAULT_DATA_FILE):
        self.path = Path(path)

    def list_all(self) -> list[Guest]:
        return [self._to_guest(raw) for raw in self._load_raw()]

    def get_by_id(self, guest_id: str) -> Guest | None:
        for raw in self._load_raw():
            if raw["id"] == guest_id:
                return self._to_guest(raw)
        return None

    def save(self, guest: Guest) -> None:
        rows = self._load_raw()
        for i, raw in enumerate(rows):
            if raw["id"] == guest.id:
                rows[i] = self._to_dict(guest)
                break
        else:
            rows.append(self._to_dict(guest))
        self._write_raw(rows)

    def _load_raw(self) -> list[dict]:
        with self.path.open(encoding="utf-8") as f:
            return json.load(f)

    def _write_raw(self, rows: list[dict]) -> None:
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2)
            f.write("\n")
        tmp.replace(self.path)

    @staticmethod
    def _to_guest(raw: dict) -> Guest:
        checked_out_at = raw.get("checked_out_at")
        return Guest(
            id=raw["id"],
            name=raw["name"],
            room=str(raw["room"]),
            check_in_date=date.fromisoformat(raw["check_in_date"]),
            checkout_date=date.fromisoformat(raw["checkout_date"]),
            status=BookingStatus(raw["status"]),
            checked_out_at=datetime.fromisoformat(checked_out_at) if checked_out_at else None,
        )

    @staticmethod
    def _to_dict(guest: Guest) -> dict:
        row = {
            "id": guest.id,
            "name": guest.name,
            "room": guest.room,
            "check_in_date": guest.check_in_date.isoformat(),
            "checkout_date": guest.checkout_date.isoformat(),
            "status": guest.status.value,
        }
        if guest.checked_out_at:
            row["checked_out_at"] = guest.checked_out_at.isoformat(timespec="minutes")
        return row
