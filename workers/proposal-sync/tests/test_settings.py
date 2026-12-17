from damnit_web.proposal_sync.settings import Settings


def test_the_settings_read_mymdcs_credentials_from_the_apis_variables(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("DW_API_MYMDC__CLIENT_ID", "proposal-sync")
    monkeypatch.setenv("DW_API_MYMDC__CLIENT_SECRET", "secret")
    monkeypatch.setenv("DW_API_MYMDC__EMAIL", "da@xfel.eu")
    monkeypatch.setenv("DW_API_MYMDC__TOKEN_URL", "https://in.xfel.eu/metadata/token")
    monkeypatch.setenv("DW_API_MYMDC__BASE_URL", "https://in.xfel.eu/metadata")

    settings = Settings(proposals_db_path=tmp_path / "proposals.sqlite")

    assert settings.mymdc is not None
    assert settings.mymdc.client_id == "proposal-sync"
