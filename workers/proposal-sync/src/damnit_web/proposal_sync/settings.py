from pathlib import Path

from damnit_web.core.paths import DEFAULT_DATA_ROOT
from damnit_web.mymdc.settings import MyMdCHTTPSettings
from pydantic import DirectoryPath, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from the API's `DW_API_*` variables, so the two share one `.env`."""

    damnit_path: Path | None = None
    """Set in the API's local mode, which has no MyMdC, so the sync idles."""

    # The default is not checked, since CI and laptops have no `/gpfs`.
    data_root: DirectoryPath = Field(default=DEFAULT_DATA_ROOT, validate_default=False)
    """The folder that holds proposals, as `<instrument>/<cycle>/p<number>`."""

    proposals_db_path: Path

    mymdc: MyMdCHTTPSettings | None = None

    log_level: str = "INFO"

    @property
    def is_local(self) -> bool:
        return self.damnit_path is not None

    model_config = SettingsConfigDict(
        env_prefix="DW_API_",
        env_file=[".env"],
        env_nested_delimiter="__",
        extra="ignore",
    )
