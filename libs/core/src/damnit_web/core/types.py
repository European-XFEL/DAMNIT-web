"""The value types DAMNIT-web's API and services share."""

from typing import Annotated

from pydantic import Field

ProposalNumber = Annotated[int, Field(gt=0, lt=999_9999)]


def proposal_number(proposal: str) -> int:
    """The number of a proposal written as `p1234` or `1234`.

    It parses as int() does once the `p` is stripped, so `p1_000` is 1000. It
    bounds the number by SQLite's integer, not by ProposalNumber, which would
    refuse an eight-digit DESY beamtime id.

    Raises:
        ValueError: `proposal` does not parse as a number from 1 to 2**63 - 1.
    """
    number = int(proposal.strip("p"))
    if not 0 < number < 2**63:
        msg = f"Proposal {proposal} is not from 1 to 2**63 - 1"
        raise ValueError(msg)

    return number


ProposalId = Annotated[int, Field(gt=0, lt=999_9999)]

ProposalCycle = Annotated[str, Field(pattern=r"^\d{6}$")]
