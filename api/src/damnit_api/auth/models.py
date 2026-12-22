"""Authentication and Authorization models."""

from typing import Self

from fastapi.requests import HTTPConnection
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    ValidationError,
    computed_field,
)

from .. import get_logger
from .._mymdc.dependencies import MyMdCClient
from ..shared.errors import UnauthenticatedError

logger = get_logger()


class BaseUserInfo(BaseModel):
    email: str
    family_name: str
    given_name: str
    groups: list[str] = Field(default_factory=list)
    name: str
    preferred_username: str

    # Discarded fields
    # email_verified: bool
    # sub: str
    # roles: list[str]

    model_config = ConfigDict(extra="ignore")


class OAuthUserInfo(BaseUserInfo):
    """Basic user information obtained from the OAuth provider."""

    @classmethod
    def from_connection(cls, connection: HTTPConnection) -> Self:
        """Create an OAuthUserInfo from the request session.

        !!! note

            Dependency on `HTTPConnection` instead of `Request` to support websockets.
        """
        user_dict = connection.session.get("user")
        if user_dict is None:
            from ..shared.settings import settings

            if settings.is_local:
                return DEV_USER  # type: ignore[return-value]
            msg = "No user info in session"
            raise UnauthenticatedError(msg)

        try:
            return cls.model_validate(user_dict)
        except ValidationError as e:
            msg = "Invalid user info in session"
            raise UnauthenticatedError(msg) from e


DEV_USER = OAuthUserInfo(
    email="dev@localhost",
    family_name="Developer",
    given_name="Local",
    groups=[],
    name="Local Developer",
    preferred_username="dev",
)


class ProposalsBySemester(RootModel):
    """Mapping of semester (e.g. 202401, 202402) to list of proposal numbers."""

    root: dict[int, list[int]]


class UserInfo(BaseUserInfo):
    """The user, with their proposals that have a DAMNIT folder, by semester."""

    proposals_by_semester: ProposalsBySemester

    # Kept one release for browsers still running a frontend that reads it.
    @computed_field
    @property
    def proposals_by_year_half(self) -> ProposalsBySemester:
        return self.proposals_by_semester


class User(BaseUserInfo):
    """User information with the proposals accessible to them, as MyMdC lists them."""

    proposals: list[int] = Field(default_factory=list)

    @classmethod
    async def from_connection(
        cls,
        connection: HTTPConnection,
        mymdc: MyMdCClient,
    ) -> Self:
        """Create a `User` from the request session, which contains the list of
        proposals accessible to the user.

        !!! note

            Dependency on `HTTPConnection` instead of `Request` to support websockets.
        """

        oauth = OAuthUserInfo.from_connection(connection)

        return await cls.from_oauth_user(mymdc, oauth)

    @classmethod
    async def from_oauth_user(cls, mymdc: MyMdCClient, oauth: OAuthUserInfo) -> Self:
        from ..shared.settings import settings

        if settings.is_local:  # TODO: decouple local from auth
            return cls.model_validate(oauth.model_dump())

        proposals = await mymdc.get_user_proposals(oauth.preferred_username)

        return cls.model_validate({
            **oauth.model_dump(),
            "proposals": [
                p.proposal_number
                for p in proposals.root
                if p.proposal_number is not None
            ],
        })
