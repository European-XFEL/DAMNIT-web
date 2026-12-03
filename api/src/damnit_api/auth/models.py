"""Authentication and Authorization models."""

from typing import Self

from fastapi.requests import HTTPConnection
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    RootModel,
    ValidationError,
    computed_field,
)

from .. import get_logger
from .._db.dependencies import DBSession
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


class User(BaseUserInfo):
    """Full user information including list of proposals."""

    _accessible_proposals: list[int] = PrivateAttr(default_factory=list)
    proposals_by_semester: ProposalsBySemester

    # Kept one release for browsers still running a frontend that reads it.
    @computed_field
    @property
    def proposals_by_year_half(self) -> ProposalsBySemester:
        return self.proposals_by_semester

    @property
    def proposals(self) -> list[int]:
        """Proposals accessible to the user, as MyMdC lists them."""
        return self._accessible_proposals

    @classmethod
    async def from_connection(
        cls,
        connection: HTTPConnection,
        mymdc: MyMdCClient,
        session: DBSession,
    ) -> Self:
        """Create a `User` from the request session, which contains the list of
        proposals accessible to the user.

        !!! note

            Dependency on `HTTPConnection` instead of `Request` to support websockets.
        """

        oauth = OAuthUserInfo.from_connection(connection)

        return await cls.from_oauth_user(mymdc, session, oauth)

    @classmethod
    async def from_oauth_user(
        cls, mymdc: MyMdCClient, session: DBSession, oauth: OAuthUserInfo
    ) -> Self:
        from ..shared.settings import settings

        if settings.is_local:  # TODO: decouple local from auth
            return cls.model_validate({
                **oauth.model_dump(),
                "proposals_by_semester": {},
            })

        from ..metadata.services import _get_proposal_meta_many

        proposals = await mymdc.get_user_proposals(oauth.preferred_username)
        accessible_proposals = [
            p.proposal_number for p in proposals.root if p.proposal_number is not None
        ]

        proposals_meta = await _get_proposal_meta_many(
            mymdc,
            accessible_proposals,
            session,
            only_with_damnit=True,  # filters metadata to proposals with a DAMNIT path
        )

        proposals_by_semester = {}
        for meta in proposals_meta:
            if meta.start_date is None:
                continue

            if meta.semester not in proposals_by_semester:
                proposals_by_semester[meta.semester] = []

            proposals_by_semester[meta.semester].append(meta.number)

        res = cls.model_validate({
            **oauth.model_dump(),
            "proposals_by_semester": proposals_by_semester,
        })

        res._accessible_proposals = accessible_proposals

        return res
