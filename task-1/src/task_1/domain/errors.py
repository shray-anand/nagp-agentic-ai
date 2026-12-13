
class BookingError(Exception):
    pass


class BookingNotFound(BookingError):
    pass


class AccessDenied(BookingError):
    pass


class InvalidAction(BookingError):
    pass
