import pytest

from damnit_api.shared.settings import Settings


def test_a_blank_data_root_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("DW_API_DAMNIT_PATH", str(tmp_path))
    monkeypatch.setenv("DW_API_DATA_ROOT", "")

    with pytest.raises(ValueError, match="data_root must be an absolute path"):
        Settings()
