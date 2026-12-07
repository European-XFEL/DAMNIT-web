import pytest

from damnit_api.shared.models import proposal_number


def test_a_proposal_of_zero_or_past_sqlites_largest_integer_is_refused():
    # Zero
    with pytest.raises(ValueError, match="Proposal p0 is not from 1"):
        proposal_number("p0")

    # One past SQLite's largest integer
    with pytest.raises(ValueError, match="is not from 1 to 2\\*\\*63 - 1"):
        proposal_number("p9223372036854775808")


def test_an_eight_digit_desy_beamtime_id_is_a_proposal_number():
    assert proposal_number("p11024560") == 11024560
