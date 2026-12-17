import subprocess  # ruff: ignore[suspicious-subprocess-import]  # runs only git describe, with fixed arguments
from pathlib import Path
from typing import Annotated

from damnit_web.core.paths import DEFAULT_DATA_ROOT
from damnit_web.mymdc.settings import MyMdCClientSettings, MyMdCMockSettings
from pydantic import (
    BaseModel,
    DirectoryPath,
    Field,
    FilePath,
    HttpUrl,
    SecretStr,
    UrlConstraints,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


def _git_describe():
    # frontend/packages/config/vite-version.ts runs the same command, so both show
    # one string per commit.
    return subprocess.check_output(
        ["git", "describe", "--tags", "--match", "[0-9]*.[0-9]*.[0-9]*", "--always"],  # ruff: ignore[start-process-with-partial-path]  # git from PATH, as a developer runs it
        text=True,
        cwd=Path(__file__).parent,
    ).strip()


class AuthSettings(BaseModel):
    client_id: str
    client_secret: SecretStr
    server_metadata_url: Annotated[HttpUrl, UrlConstraints(allowed_schemes=["https"])]


class UvicornSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000
    reload: bool = True
    factory: bool = True

    ssl_keyfile: FilePath | None = None
    ssl_certfile: FilePath | None = None

    @field_validator("factory", mode="after")
    @classmethod
    def factory_must_be_true(cls, v, values):
        """Ensure factory is true.

        Validator present as model is configured to allow extra so we want to
        ensure that factory is always true."""
        if not v:
            msg = "factory must be true"
            raise ValueError(msg)
        return v

    model_config = SettingsConfigDict(extra="allow")


class Settings(BaseSettings):
    auth: AuthSettings | None = None

    damnit_path: Path | None = None

    # The default is not checked, since CI and laptops have no `/gpfs`.
    data_root: DirectoryPath = Field(default=DEFAULT_DATA_ROOT, validate_default=False)
    """The folder that holds proposals, as `<instrument>/<cycle>/p<number>`."""

    proposals_db_path: Path = (
        Path(__file__).parents[3] / "databases" / "proposals.sqlite"
    )

    views_db_path: Path = Path(__file__).parents[3] / "databases" / "views.sqlite"

    views_read_only: bool = False
    """Refuse every change to a saved view, so `views.sqlite` stores no login."""

    debug: bool = True

    log_level: str = "DEBUG"

    version: str = Field(
        default_factory=_git_describe, validation_alias="DAMNIT_WEB_VERSION"
    )
    """Read without the `DW_API_` prefix, so the image's build argument sets it too."""

    session_secret: SecretStr | None = None

    uvicorn: UvicornSettings = UvicornSettings()

    @property
    def is_local(self) -> bool:
        return self.damnit_path is not None

    @field_validator("data_root", mode="after")
    @classmethod
    def data_root_must_be_absolute(cls, v):
        """Reject a blank value too, which reads as the current folder."""
        if not v.is_absolute():
            msg = f"data_root must be an absolute path, not '{v}'"
            raise ValueError(msg)
        return v

    @model_validator(mode="after")
    def _apply_local_mode(self):
        if self.is_local:
            self.auth = None
            if self.session_secret is None:
                self.session_secret = SecretStr("dev-secret")
        elif self.auth is None:
            msg = (
                "auth settings are required when not in local mode"
                " (set damnit_path for local development)"
            )
            raise ValueError(msg)
        elif self.session_secret is None:
            msg = (
                "session_secret is required when not in local mode"
                " (set damnit_path for local development)"
            )
            raise ValueError(msg)
        return self

    mymdc: MyMdCClientSettings = MyMdCMockSettings(
        cassette_file=Path(__file__).parents[3]
        / "tests"
        / "mock"
        / "mymdc"
        / "mymdc.yaml"
    )

    model_config = SettingsConfigDict(
        env_prefix="DW_API_",
        env_file=[".env"],
        env_nested_delimiter="__",
        extra="ignore",
    )


settings = Settings()  # type: ignore[assignment]

if __name__ == "__main__":
    try:
        from rich import print as pprint  # pyright: ignore[reportMissingImports]
    except ImportError:

        def pprint(*args, **kwargs):
            print(args[0].model_dump_json(indent=2))

    pprint(settings)
