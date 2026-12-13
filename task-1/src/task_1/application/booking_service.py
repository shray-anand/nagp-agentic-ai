import re
from collections.abc import Callable
from datetime import datetime

from task_1.domain.errors import AccessDenied, BookingNotFound, InvalidAction
from task_1.domain.models import Guest
from task_1.infrastructure.guest_repository import JsonGuestRepository


class BookingService:
    """Booking use cases: look up, check in and check out."""

    def __init__(self, repo: JsonGuestRepository, clock: Callable[[], datetime] = datetime.now):
        """Use the given repository and a clock that tests can replace."""
        self.repo = repo
        self.clock = clock

    def get_booking(self, guest_id: str, session_room: str, requested_room: str | None = None) -> Guest:
        """Return the guest's own booking; refuse if they ask for another room."""
        if requested_room:
            asked = re.sub(r"\D", "", str(requested_room))
            if asked and asked != session_room:
                raise AccessDenied(
                    f"For privacy, I can only show your own booking (room {session_room}), not room {asked}."
                )
        return self._get_guest(guest_id)

    def check_in(self, guest_id: str, dry_run: bool = False) -> Guest:
        """Check the guest in. With dry_run, only validate and don't save."""
        guest = self._get_guest(guest_id)
        guest.check_in(self.clock().date())
        if not dry_run:
            self.repo.save(guest)
        return guest

    def check_out(self, guest_id: str, requested_time: str | None = None, dry_run: bool = False) -> Guest:
        """Check the guest out now or at requested_time. With dry_run, only validate and don't save."""
        now = self.clock().replace(second=0, microsecond=0)
        when = self._parse_time(requested_time) if requested_time else now
        guest = self._get_guest(guest_id)
        guest.check_out(when, now)
        if not dry_run:
            self.repo.save(guest)
        return guest

    def _get_guest(self, guest_id: str) -> Guest:
        """Load the guest, or raise BookingNotFound."""
        guest = self.repo.get_by_id(guest_id)
        if guest is None:
            raise BookingNotFound("I couldn't find a booking for your account. Please contact the front desk.")
        return guest

    @staticmethod
    def _parse_time(value: str) -> datetime:
        """Parse 'YYYY-MM-DD HH:MM', or raise InvalidAction."""
        try:
            return datetime.fromisoformat(value.strip())
        except ValueError:
            raise InvalidAction(
                "I couldn't understand that checkout time. Please give a date and time, e.g. 2026-12-12 07:00."
            ) from None
