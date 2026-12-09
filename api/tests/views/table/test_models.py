import pytest
from pydantic import ValidationError

from damnit_api.views.table.models import LayoutPatch


def test_a_layout_patch_refuses_a_key_the_table_does_not_keep():
    with pytest.raises(ValidationError, match="rowSelection"):
        LayoutPatch.model_validate({"rowSelection": {"6996-1": True}})


def test_a_layout_patch_refuses_a_patch_that_changes_nothing():
    with pytest.raises(ValidationError, match="at least one part"):
        LayoutPatch.model_validate({})


def test_a_layout_patch_refuses_an_empty_map_that_changes_nothing():
    with pytest.raises(ValidationError, match="at least 1 item"):
        LayoutPatch.model_validate({"columnSizing": {}})


def test_a_layout_patch_keeps_a_null_that_removes_a_key():
    patch = LayoutPatch.model_validate({"columnSizing": {"run": None}})

    assert patch.to_dict() == {"columnSizing": {"run": None}}


def test_a_layout_patch_takes_the_narrowest_and_widest_widths_the_grid_draws():
    patch = LayoutPatch.model_validate({"columnSizing": {"run": 50, "energy": 500}})

    assert patch.to_dict() == {"columnSizing": {"run": 50, "energy": 500}}


def test_a_layout_patch_refuses_a_width_narrower_than_the_grid_draws():
    with pytest.raises(ValidationError, match="greater than or equal to 50"):
        LayoutPatch.model_validate({"columnSizing": {"run": 49}})


def test_a_layout_patch_refuses_a_width_wider_than_the_grid_draws():
    with pytest.raises(ValidationError, match="less than or equal to 500"):
        LayoutPatch.model_validate({"columnSizing": {"run": 501}})


def test_a_layout_patch_refuses_a_column_order_that_repeats_a_name():
    with pytest.raises(ValidationError, match="each column once"):
        LayoutPatch.model_validate({"columnOrder": ["run", "energy", "run"]})


def test_a_layout_patch_refuses_more_than_1000_names():
    names = {f"var_{i}": False for i in range(1_001)}

    with pytest.raises(ValidationError, match="at most 1000 items"):
        LayoutPatch.model_validate({"columnVisibility": names})


def test_a_layout_patch_refuses_a_name_longer_than_256_characters():
    with pytest.raises(ValidationError, match="at most 256 characters"):
        LayoutPatch.model_validate({"checkedTags": {"t" * 257: True}})


def test_a_layout_patch_refuses_an_empty_name():
    with pytest.raises(ValidationError, match="at least 1 character"):
        LayoutPatch.model_validate({"columnSizing": {"": 60}})


def test_a_layout_patch_refuses_a_value_it_would_have_to_convert():
    with pytest.raises(ValidationError, match="valid boolean"):
        LayoutPatch.model_validate({"columnVisibility": {"energy": 0}})


def test_a_layout_patch_refuses_a_name_holding_a_nul():
    with pytest.raises(ValidationError, match="should match pattern"):
        LayoutPatch.model_validate({"columnSizing": {"energy\x00": None}})
