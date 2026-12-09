import asyncio
from contextlib import aclosing, suppress
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from damnit_api.shared.errors import InvalidInputError
from damnit_api.views import services
from damnit_api.views.models import Change, Editor, View

JANE = Editor(username="jdoe", name="Jane Doe")
PROPOSAL = 6996
KIND = "table"


async def _rows(engine, sql):
    async with engine.connect() as connection:
        return (await connection.execute(text(sql))).all()


async def _change(
    engine,
    patch,
    *,
    proposal=PROPOSAL,
    kind=KIND,
    editor=JANE,
    tab_id="tab-1",
    idempotency_key=None,
):
    return await services.change_default_view(
        engine,
        proposal,
        kind,
        patch,
        editor,
        tab_id=tab_id,
        idempotency_key=idempotency_key or uuid4().hex,
    )


# -----------------------------------------------------------------------------
# Reading the view


@pytest.mark.asyncio
async def test_a_view_nobody_changed_is_empty_and_writes_no_row(views_db):
    saved = await services.read_default_view(views_db, PROPOSAL, KIND)

    assert saved == View(layout={}, last_change_id=0)
    # No service tells a missing row from an empty one.
    assert await _rows(views_db, "SELECT * FROM view") == []
    assert await _rows(views_db, "SELECT * FROM user") == []


# -----------------------------------------------------------------------------
# Changing the view


@pytest.mark.asyncio
async def test_a_first_change_writes_the_user_the_view_and_the_change(views_db):
    saved = await _change(views_db, {"columnVisibility": {"run_length": False}})

    assert saved.layout == {"columnVisibility": {"run_length": False}}
    # No service reads back the user, the view's name or who made a change.
    assert await _rows(views_db, "SELECT username, name FROM user") == [
        ("jdoe", "Jane Doe")
    ]
    assert await _rows(
        views_db,
        "SELECT proposal_number, kind, name, created_by, shared, is_default FROM view",
    ) == [(PROPOSAL, "table", "All runs", "jdoe", 1, 1)]
    assert await _rows(
        views_db, "SELECT id, changed_by, patch, before, tab_id FROM view_change"
    ) == [
        (
            saved.last_change_id,
            "jdoe",
            '{"columnVisibility": {"run_length": false}}',
            '{"columnVisibility": {"run_length": null}}',
            "tab-1",
        )
    ]


def test_a_view_id_is_8_characters_of_lowercase_crockford_base32():
    # No service gives back a view's id.
    ids = [services._new_view_id() for _ in range(200)]

    assert {len(id_) for id_ in ids} == {8}
    assert set("".join(ids)) <= set("0123456789abcdefghjkmnpqrstvwxyz")


@pytest.mark.asyncio
async def test_a_new_view_whose_id_another_view_holds_is_refused(views_db, monkeypatch):
    monkeypatch.setattr(services, "_new_view_id", lambda: "abcdefgh")
    hide = {"columnVisibility": {"trains": False}}
    await _change(views_db, hide, proposal=1234)

    with pytest.raises(IntegrityError, match=r"view\.id"):
        await _change(views_db, hide)


@pytest.mark.asyncio
async def test_a_change_merges_into_the_layout_and_keeps_what_it_replaced(views_db):
    await _change(views_db, {"columnSizing": {"run": 80, "energy": 120}})

    saved = await _change(views_db, {"columnSizing": {"run": None}}, tab_id="tab-2")

    assert saved.layout == {"columnSizing": {"energy": 120}}
    assert await services.read_default_view(views_db, PROPOSAL, KIND) == saved
    changes = await services.read_changes_after(views_db, PROPOSAL, KIND, 0)
    assert changes[-1] == Change(
        id=saved.last_change_id,
        patch={"columnSizing": {"run": None}},
        before={"columnSizing": {"run": 80}},
        tab_id="tab-2",
    )


@pytest.mark.asyncio
async def test_two_changes_that_check_different_tags_both_stay(views_db):
    await _change(views_db, {"checkedTags": {"xgm": True}})

    saved = await _change(views_db, {"checkedTags": {"detector": True}}, tab_id="tab-2")

    assert saved.layout == {"checkedTags": {"xgm": True, "detector": True}}


@pytest.mark.asyncio
async def test_a_full_map_takes_changes_to_its_names_but_refuses_a_new_name(
    views_db, monkeypatch
):
    monkeypatch.setattr(services, "MAX_NAMES", 2)
    await _change(views_db, {"columnSizing": {"run": 80, "energy": 120}})
    saved = await _change(views_db, {"columnSizing": {"run": 90}})

    with pytest.raises(InvalidInputError, match="at most 2 names in columnSizing"):
        await _change(views_db, {"columnSizing": {"trains": 60}})

    assert await services.read_default_view(views_db, PROPOSAL, KIND) == View(
        layout={"columnSizing": {"run": 90, "energy": 120}},
        last_change_id=saved.last_change_id,
    )


@pytest.mark.asyncio
async def test_a_change_takes_the_newest_name_of_its_user(views_db):
    await _change(views_db, {"columnOrder": ["b"]})

    renamed = Editor(username="jdoe", name="Jane Roe")
    await _change(views_db, {"columnOrder": ["a"]}, editor=renamed)

    # No service reads back a user's name.
    assert await _rows(views_db, "SELECT username, name FROM user") == [
        ("jdoe", "Jane Roe")
    ]


@pytest.mark.asyncio
async def test_a_change_to_another_kind_of_view_leaves_this_kind_alone(views_db):
    await _change(views_db, {"columnOrder": ["energy"]}, kind="plot")

    assert await services.read_default_view(views_db, PROPOSAL, "plot") == View(
        layout={"columnOrder": ["energy"]}, last_change_id=1
    )
    assert await services.read_default_view(views_db, PROPOSAL, KIND) == View(
        layout={}, last_change_id=0
    )
    assert await services.read_changes_after(views_db, PROPOSAL, KIND, 0) == []


# -----------------------------------------------------------------------------
# Keeping what a change replaced


def test_inverse_patch_gives_a_null_for_a_key_the_document_lacked():
    assert services.inverse_patch({}, {"columnOrder": ["b", "a"]}) == {
        "columnOrder": None
    }


def test_inverse_patch_gives_back_only_the_patched_keys_of_a_map():
    document = {"columnSizing": {"run": 80, "energy": 120}}
    patch = {"columnSizing": {"run": 100, "delay": 90}}

    assert services.inverse_patch(document, patch) == {
        "columnSizing": {"run": 80, "delay": None}
    }


def test_inverse_patch_gives_back_a_map_the_document_lacked_key_by_key():
    assert services.inverse_patch({}, {"columnSizing": {"run": 100}}) == {
        "columnSizing": {"run": None}
    }


def test_inverse_patch_gives_back_a_removed_map_whole():
    document = {"columnSizing": {"run": 80}}

    assert services.inverse_patch(document, {"columnSizing": None}) == document


# -----------------------------------------------------------------------------
# Resending a change


@pytest.mark.asyncio
async def test_a_resent_change_is_applied_once_and_answers_with_its_first_id(views_db):
    hide = {"columnVisibility": {"trains": False}}
    show = {"columnVisibility": {"trains": True}}
    first = await _change(views_db, hide, idempotency_key="op-1")
    # A second tab shows the column before the first tab's resend arrives
    await _change(views_db, show, tab_id="tab-2", idempotency_key="op-2")

    resent = await _change(views_db, hide, idempotency_key="op-1")

    assert resent == View(
        layout={"columnVisibility": {"trains": True}},
        last_change_id=first.last_change_id,
    )
    assert len(await services.read_changes_after(views_db, PROPOSAL, KIND, 0)) == 2


@pytest.mark.asyncio
async def test_a_key_another_proposal_used_answers_nothing_of_that_proposal(views_db):
    await _change(
        views_db, {"columnOrder": ["secret"]}, proposal=1234, idempotency_key="op-1"
    )

    # The key is unique across the file, so its reuse is refused, not answered
    with pytest.raises(InvalidInputError, match="op-1 belongs to another change"):
        await _change(
            views_db, {"columnOrder": ["a"]}, tab_id="tab-2", idempotency_key="op-1"
        )

    assert await services.read_default_view(views_db, PROPOSAL, KIND) == View(
        layout={}, last_change_id=0
    )


# -----------------------------------------------------------------------------
# Reading the changes after one


@pytest.mark.asyncio
async def test_changes_after_a_change_skip_older_ones_and_other_proposals(views_db):
    first = await _change(views_db, {"columnOrder": ["b", "a"]})
    await _change(views_db, {"columnOrder": ["c"]}, proposal=1234)
    second = await _change(views_db, {"columnOrder": ["a", "b"]}, tab_id="tab-2")

    changes = await services.read_changes_after(
        views_db, PROPOSAL, KIND, first.last_change_id
    )

    assert changes == [
        Change(
            id=second.last_change_id,
            patch={"columnOrder": ["a", "b"]},
            before={"columnOrder": ["b", "a"]},
            tab_id="tab-2",
        )
    ]


@pytest.mark.asyncio
async def test_changes_after_a_change_come_one_page_at_a_time_oldest_first(
    views_db, monkeypatch
):
    monkeypatch.setattr(services, "CHANGES_PAGE_SIZE", 2)
    first = await _change(views_db, {"columnOrder": ["a"]})
    second = await _change(views_db, {"columnOrder": ["b"]})
    await _change(views_db, {"columnOrder": ["c"]})

    changes = await services.read_changes_after(views_db, PROPOSAL, KIND, 0)

    assert [change.id for change in changes] == [
        first.last_change_id,
        second.last_change_id,
    ]


# -----------------------------------------------------------------------------
# Watching for changes


@pytest.mark.asyncio
async def test_a_backlog_yields_the_page_after_a_full_one_without_waiting(
    views_db, monkeypatch
):
    monkeypatch.setattr(services, "CHANGES_PAGE_SIZE", 2)
    monkeypatch.setattr(services, "POLL_INTERVAL", 0)
    await _change(views_db, {"columnOrder": ["a"]})
    await _change(views_db, {"columnOrder": ["b"]})
    last = await _change(views_db, {"columnOrder": ["c"]})

    watched = services.watch_default_view_changes(
        views_db, PROPOSAL, KIND, 0, read_only=False
    )
    async with aclosing(watched) as batches:
        # A full first page
        first = await asyncio.wait_for(anext(batches), timeout=5)

        assert len(first) == 2

        # The rest, before an hour's poll interval could pass
        monkeypatch.setattr(services, "POLL_INTERVAL", 3600)
        second = await asyncio.wait_for(anext(batches), timeout=5)

        assert [change.id for change in second] == [last.last_change_id]


@pytest.mark.asyncio
async def test_each_newer_change_is_yielded_once_with_its_tab_id(views_db, monkeypatch):
    monkeypatch.setattr(services, "POLL_INTERVAL", 0)
    seen = await _change(views_db, {"columnOrder": ["b", "a"]})
    newer = await _change(views_db, {"columnOrder": ["a", "b"]}, tab_id="tab-2")

    watched = services.watch_default_view_changes(
        views_db, PROPOSAL, KIND, seen.last_change_id, read_only=False
    )
    async with aclosing(watched) as batches:
        # The change the watcher had not seen
        first = await asyncio.wait_for(anext(batches), timeout=5)

        assert first == [
            Change(
                id=newer.last_change_id,
                patch={"columnOrder": ["a", "b"]},
                before={"columnOrder": ["b", "a"]},
                tab_id="tab-2",
            )
        ]

        # A change made while watching
        newest = await _change(views_db, {"columnOrder": ["b", "a"]})
        second = await asyncio.wait_for(anext(batches), timeout=5)

        assert second == [
            Change(
                id=newest.last_change_id,
                patch={"columnOrder": ["b", "a"]},
                before={"columnOrder": ["a", "b"]},
                tab_id="tab-1",
            )
        ]


@pytest.mark.asyncio
async def test_a_start_past_the_newest_change_is_refused(views_db):
    await _change(views_db, {"columnOrder": ["a"]})

    # A tab that saw change 40 in the views.sqlite this one replaced
    watched = services.watch_default_view_changes(
        views_db, PROPOSAL, KIND, 40, read_only=False
    )
    async with aclosing(watched) as batches:
        with pytest.raises(InvalidInputError, match="past the view's newest change, 1"):
            await asyncio.wait_for(anext(batches), timeout=5)


@pytest.mark.asyncio
async def test_a_read_only_server_yields_the_changes_the_file_holds_then_waits(
    views_db, monkeypatch
):
    monkeypatch.setattr(services, "POLL_INTERVAL", 0)
    await _change(views_db, {"columnOrder": ["a"]})

    watched = services.watch_default_view_changes(
        views_db, PROPOSAL, KIND, 0, read_only=True
    )
    async with aclosing(watched) as batches:
        # The change the file held when the tab subscribed comes at once
        batch = await asyncio.wait_for(anext(batches), timeout=5)
        assert [change.id for change in batch] == [1]

        # A change written after that is never read
        await _change(views_db, {"columnOrder": ["b"]})
        next_batch = asyncio.ensure_future(anext(batches))
        done, _ = await asyncio.wait({next_batch}, timeout=0.5)
        next_batch.cancel()
        with suppress(asyncio.CancelledError):
            await next_batch

    assert done == set()
