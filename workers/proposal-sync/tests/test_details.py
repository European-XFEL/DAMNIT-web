from pathlib import Path

import pytest
from damnit_web.proposal_sync.details import _proposal_folder


def test_a_proposal_mymdc_gives_an_empty_path_for_fails_with_a_value_error(tmp_path):
    with pytest.raises(ValueError, match="no path for proposal 900001"):
        _proposal_folder(900001, "", tmp_path)


def test_a_path_that_names_no_proposal_folder_fails_with_a_value_error(tmp_path):
    with pytest.raises(ValueError, match="Unexpected proposal path format"):
        _proposal_folder(900001, "/gpfs/exfel/exp/FXE/201730", tmp_path)


def test_a_path_that_is_already_the_proposal_folder_is_kept(tmp_path):
    folder = _proposal_folder(700005, "/gpfs/exfel/exp/XMPL/202550/p700005", tmp_path)

    assert folder == tmp_path / "XMPL/202550/p700005"


def test_a_folder_under_gpfs_exfel_exp_moves_under_the_data_root(tmp_path):
    folder = _proposal_folder(
        900001, "/gpfs/exfel/exp/FXE/201730/p900001/raw", tmp_path
    )

    assert folder == tmp_path / "FXE/201730/p900001"


def test_a_path_under_raw_data_gives_its_proposal_folder(tmp_path):
    folder = _proposal_folder(700005, "/gpfs/exfel/d/raw/XMPL/202550/p700005", tmp_path)

    assert folder == tmp_path / "XMPL/202550/p700005"


def test_a_folder_outside_gpfs_exfel_exp_stays_where_mymdc_puts_it(tmp_path):
    folder = _proposal_folder(900001, "/data/exp/FXE/201730/p900001/raw", tmp_path)

    assert folder == Path("/data/exp/FXE/201730/p900001")
