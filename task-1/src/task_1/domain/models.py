from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum

from task_1.domain.errors import InvalidAction


class BookingStatus(str, Enum):
    """Where a booking is in its life cycle."""
    BOOKED = "booked"
    CHECKED_IN = "checked-in"
    CHECKED_OUT = "checked-out"


@dataclass
class Guest:
    """A guest and their booking, with the check-in and checkout rules."""
    id: str
    name: str
    room: str
    check_in_date: date
    checkout_date: date
    status: BookingStatus
    checked_out_at: datetime | None = None

    def ensure_can_check_in(self, today: date) -> None:
        """Raise InvalidAction if the guest can't check in today."""
        if self.status is BookingStatus.CHECKED_IN:
            raise InvalidAction("You are already checked in.")
        if self.status is BookingStatus.CHECKED_OUT:
            raise InvalidAction("This booking has already been checked out, so it can't be checked in again.")
        if today < self.check_in_date:
            raise InvalidAction(f"Check-in for your booking opens on {self.check_in_date:%d %b %Y}.")
        if today > self.checkout_date:
            raise InvalidAction(f"This booking ended on {self.checkout_date:%d %b %Y}, so check-in is no longer possible.")

    def ensure_can_check_out(self, when: datetime, now: datetime) -> None:
        """Raise InvalidAction if the guest can't check out at `when`."""
        if self.status is BookingStatus.BOOKED:
            raise InvalidAction("You haven't checked in yet, so you can't check out.")
        if self.status is BookingStatus.CHECKED_OUT:
            raise InvalidAction("You have already checked out.")
        if when < now:
            raise InvalidAction("The checkout time can't be in the past.")
        if when.date() > self.checkout_date:
            raise InvalidAction(
                f"Your booking ends on {self.checkout_date:%d %b %Y}, "
                "so checkout must be on or before that date."
            )

    def check_in(self, today: date) -> None:
        """Validate, then mark the guest checked in."""
        self.ensure_can_check_in(today)
        self.status = BookingStatus.CHECKED_IN

    def check_out(self, when: datetime, now: datetime) -> None:
        """Validate, then mark the guest checked out at `when`."""
        self.ensure_can_check_out(when, now)
        self.status = BookingStatus.CHECKED_OUT
        self.checked_out_at = when
