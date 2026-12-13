class BookingError(Exception):
    """Base class for booking errors whose message is shown to the guest."""


class BookingNotFound(BookingError):
    """No booking exists for the guest."""


class AccessDenied(BookingError):
    """The guest asked for a booking that isn't theirs."""


class InvalidAction(BookingError):
    """The request doesn't fit the booking."""
