from pathlib import Path

import pytest
from damnit_web.mymdc.clients import MyMdCClientMock

# The API's recording, so both replay the same MyMdC
MYMDC_CASSETTE = Path(__file__).parents[3] / "api/tests/mock/mymdc/mymdc.yaml"


@pytest.fixture
def recorded_mymdc():
    return MyMdCClientMock(cassette_file=MYMDC_CASSETTE)
