import shutil
from datetime import datetime

import pytest

from task_1.application.booking_service import BookingService
from task_1.domain.errors import AccessDenied, BookingNotFound, InvalidAction
from task_1.domain.models import BookingStatus
from task_1.infrastructure.guest_repository import DEFAULT_DATA_FILE, JsonGuestRepository

NOW = datetime(2026, 12, 11, 10, 0)


@pytest.fixture
def repo(tmp_path):
    """A repository over a temporary copy of the seed data."""
    data = tmp_path / "guests.json"
    shutil.copy(DEFAULT_DATA_FILE, data)
    return JsonGuestRepository(data)


@pytest.fixture
def service(repo):
    """The booking service with a fixed clock."""
    return BookingService(repo, clock=lambda: NOW)


def test_get_own_booking(service):
    guest = service.get_booking("G001", session_room="305")
    assert guest.room == "305"
    assert guest.status is BookingStatus.CHECKED_IN


def test_own_room_number_is_allowed(service):
    assert service.get_booking("G001", "305", requested_room="Room 305").room == "305"


@pytest.mark.parametrize("asked", ["204", "room 204", 204, "305,204"])
def test_other_room_is_blocked(service, asked):
    with pytest.raises(AccessDenied):
        service.get_booking("G001", session_room="305", requested_room=asked)


def test_unknown_guest(service):
    with pytest.raises(BookingNotFound):
        service.get_booking("G999", session_room="999")


def test_check_out_tomorrow_7am(service, repo):
    service.check_out("G001", "2026-12-12 07:00")
    saved = repo.get_by_id("G001")
    assert saved.status is BookingStatus.CHECKED_OUT
    assert saved.checked_out_at == datetime(2026, 12, 12, 7, 0)


def test_dry_run_does_not_save(service, repo):
    service.check_out("G001", "2026-12-12 07:00", dry_run=True)
    assert repo.get_by_id("G001").status is BookingStatus.CHECKED_IN


def test_check_out_before_arrival_is_refused(service):
    with pytest.raises(InvalidAction, match="haven't checked in"):
        service.check_out("G004", "2026-12-16 10:00")


def test_check_out_twice_is_refused(service):
    with pytest.raises(InvalidAction, match="already checked out"):
        service.check_out("G003")


def test_check_out_in_the_past_is_refused(service):
    with pytest.raises(InvalidAction, match="past"):
        service.check_out("G001", "2026-12-10 07:00")


def test_check_out_after_booking_ends_is_refused(service):
    with pytest.raises(InvalidAction, match="ends on"):
        service.check_out("G001", "2026-12-20 07:00")


def test_unreadable_time_is_refused(service):
    with pytest.raises(InvalidAction, match="couldn't understand"):
        service.check_out("G001", "tomorrow morning")


def test_check_in_on_arrival_day(service, repo):
    service.check_in("G005")
    assert repo.get_by_id("G005").status is BookingStatus.CHECKED_IN


def test_check_in_too_early_is_refused(service):
    with pytest.raises(InvalidAction, match="opens on"):
        service.check_in("G004")


def test_check_in_when_already_in_is_refused(service):
    with pytest.raises(InvalidAction, match="already checked in"):
        service.check_in("G001")
