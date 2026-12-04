from datetime import UTC, datetime

from damnit_api.metadata.models import semester_of


def test_a_start_before_july_falls_in_the_first_semester():
    assert semester_of(datetime(2022, 6, 30, tzinfo=UTC)) == "202201"


def test_a_start_from_july_falls_in_the_second_semester():
    assert semester_of(datetime(2022, 7, 1, tzinfo=UTC)) == "202202"


def test_no_start_date_has_no_semester():
    assert semester_of(None) is None
