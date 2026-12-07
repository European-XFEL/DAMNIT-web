"""The value types DAMNIT-web's API and services share."""

from typing import Annotated

from pydantic import Field

ProposalNumber = Annotated[int, Field(gt=0, lt=999_9999)]

ProposalId = Annotated[int, Field(gt=0, lt=999_9999)]

ProposalCycle = Annotated[str, Field(pattern=r"^\d{6}$")]
