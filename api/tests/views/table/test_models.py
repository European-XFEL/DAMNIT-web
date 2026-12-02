import pytest
from pydantic import ValidationError

from damnit_api.views.table.models import LayoutPatch


def test_a_layout_patch_refuses_a_key_the_table_does_not_keep():
    with pytest.raises(ValidationError, match="rowSelection"):
        LayoutPatch.model_validate({"rowSelection": {"6996-1": True}})


def test_a_layout_patch_refuses_a_patch_that_changes_nothing():
    with pytest.raises(ValidationError, match="at least one part"):
        LayoutPatch.model_validate({})


def test_a_layout_patch_keeps_a_null_that_removes_a_key():
    patch = LayoutPatch.model_validate({"columnSizing": {"run": None}})

    assert patch.to_dict() == {"columnSizing": {"run": None}}


def test_a_layout_patch_refuses_an_infinite_width():
    with pytest.raises(ValidationError, match="finite number"):
        LayoutPatch.model_validate({"columnSizing": {"run": float("inf")}})
