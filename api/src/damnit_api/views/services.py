"""The shared default view of each proposal and kind, in `views.sqlite`."""

import asyncio
import json
import secrets
import string
from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from .. import get_logger
from ..shared.errors import InvalidInputError
from ..users.services import record_user
from .models import Change, Editor, View
from .table.models import LAYOUT_VERSION, MAX_NAMES

logger = get_logger()

POLL_INTERVAL = 1  # s
CHANGES_PAGE_SIZE = 100
_DEFAULT_VIEW_NAME = "All runs"
_VIEW_ID_LENGTH = 8
# Crockford's base32 in lowercase, so an address read aloud or copied by hand
# keeps its id.
_VIEW_ID_ALPHABET = string.digits + "".join(
    letter for letter in string.ascii_lowercase if letter not in "ilou"
)


def inverse_patch(document: dict, patch: dict) -> dict:
    """The merge patch that puts back what `patch` would replace in `document`."""
    before = {}
    for key, value in patch.items():
        old = document.get(key)
        if isinstance(value, dict):
            before[key] = inverse_patch(old if isinstance(old, dict) else {}, value)
        else:
            before[key] = old

    return before


def _check_names(layout: dict) -> None:
    for part, names in layout.items():
        if len(names) > MAX_NAMES:
            msg = f"A view keeps at most {MAX_NAMES} names in {part}, not {len(names)}"
            raise InvalidInputError(msg)


def _new_view_id() -> str:
    return "".join(secrets.choice(_VIEW_ID_ALPHABET) for _ in range(_VIEW_ID_LENGTH))


async def read_default_view(engine: AsyncEngine, proposal: int, kind: str) -> View:
    """The proposal's default view of `kind`; empty when nobody has changed it."""
    async with engine.connect() as connection:
        result = await connection.execute(
            text("""
                SELECT layout, (
                  SELECT max(id) FROM view_change WHERE view_id = view.id
                )
                FROM view
                WHERE proposal_number = :proposal AND kind = :kind AND is_default
            """),
            {"proposal": proposal, "kind": kind},
        )
        row = result.one_or_none()

    if row is None:
        return View(layout={}, last_change_id=0)

    layout, last_change_id = row

    return View(layout=json.loads(layout), last_change_id=last_change_id or 0)


async def change_default_view(
    engine: AsyncEngine,
    proposal: int,
    kind: str,
    patch: dict,
    editor: Editor,
    *,
    tab_id: str,
    idempotency_key: str,
) -> View:
    """Apply `patch` to a default view, writing the view on its first change.

    A resend with an `idempotency_key` already stored applies nothing, and
    answers with the id of the change that key made and the layout as it is now.

    Raises:
        InvalidInputError: the change would leave more than MAX_NAMES names in
            one part of the layout, or another view's change holds
            `idempotency_key`. Nothing is written.
    """
    async with engine.begin() as connection:
        # A write first, so the transaction holds the write lock before it reads
        # the layout that `before` comes from.
        await record_user(connection, editor.username, editor.name)

        sent = await _read_sent_change(connection, proposal, kind, idempotency_key)
        if sent is not None:
            return sent

        view_id, layout = await _ensure_default_view(
            connection, proposal, kind, editor.username
        )
        patch_json = json.dumps(patch, allow_nan=False)
        new_layout = await _patch_layout(connection, view_id, patch_json)

        # Each patch is capped, but the names of many patches add up.
        _check_names(new_layout)

        change_id = await _write_change(
            connection,
            view_id,
            editor.username,
            patch_json,
            before=inverse_patch(layout, patch),
            tab_id=tab_id,
            idempotency_key=idempotency_key,
        )

    return View(layout=new_layout, last_change_id=change_id)


async def _read_sent_change(
    connection: AsyncConnection, proposal: int, kind: str, idempotency_key: str
) -> View | None:
    """The view as it is now, with the change `idempotency_key` made, if any.

    Raises:
        InvalidInputError: another view's change holds `idempotency_key`.
    """
    # The key is unique across the file, so a key of another view is refused.
    row = (
        await connection.execute(
            text("""
                SELECT change.id, view.layout,
                  NOT (view.proposal_number = :proposal AND view.kind = :kind
                    AND view.is_default)
                FROM view_change AS change
                JOIN view ON view.id = change.view_id
                WHERE change.idempotency_key = :key
            """),
            {"key": idempotency_key, "proposal": proposal, "kind": kind},
        )
    ).one_or_none()
    if row is None:
        return None

    change_id, layout, other_view = row
    if other_view:
        msg = f"Idempotency key {idempotency_key} belongs to another change"
        raise InvalidInputError(msg)

    return View(layout=json.loads(layout), last_change_id=change_id)


async def _ensure_default_view(
    connection: AsyncConnection, proposal: int, kind: str, username: str
) -> tuple[str, dict]:
    """The default view's id and layout, writing an empty view when it has none."""
    # DO UPDATE, not DO NOTHING, so RETURNING gives the view that exists.
    view_id, layout = (
        await connection.execute(
            text("""
                INSERT INTO view (
                  id, proposal_number, kind, name, created_by, shared,
                  is_default, layout, layout_version
                )
                VALUES (
                  :id, :proposal, :kind, :name, :username, 1, 1, '{}', :version
                )
                ON CONFLICT (proposal_number, kind) WHERE is_default
                DO UPDATE SET id = id
                RETURNING id, layout
            """),
            {
                "id": _new_view_id(),
                "proposal": proposal,
                "kind": kind,
                "name": _DEFAULT_VIEW_NAME,
                "username": username,
                "version": LAYOUT_VERSION,
            },
        )
    ).one()

    return view_id, json.loads(layout)


async def _patch_layout(
    connection: AsyncConnection, view_id: str, patch_json: str
) -> dict:
    layout = (
        await connection.execute(
            text("""
                UPDATE view
                SET layout = json_patch(layout, :patch),
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = :view_id
                RETURNING layout
            """),
            {"patch": patch_json, "view_id": view_id},
        )
    ).scalar_one()

    return json.loads(layout)


async def _write_change(
    connection: AsyncConnection,
    view_id: str,
    username: str,
    patch_json: str,
    *,
    before: dict,
    tab_id: str,
    idempotency_key: str,
) -> int:
    result = await connection.execute(
        text("""
            INSERT INTO view_change (
              view_id, changed_by, patch, before, tab_id, idempotency_key
            )
            VALUES (
              :view_id, :username, :patch, :before, :tab_id, :key
            )
            RETURNING id
        """),
        {
            "view_id": view_id,
            "username": username,
            "patch": patch_json,
            "before": json.dumps(before),
            "tab_id": tab_id,
            "key": idempotency_key,
        },
    )

    return result.scalar_one()


async def read_changes_after(
    engine: AsyncEngine, proposal: int, kind: str, after: int
) -> list[Change]:
    """The oldest CHANGES_PAGE_SIZE changes to the default view newer than `after`."""
    async with engine.connect() as connection:
        result = await connection.execute(
            text("""
                SELECT change.id, change.patch, change.before, change.tab_id
                FROM view_change AS change
                JOIN view ON view.id = change.view_id
                WHERE view.proposal_number = :proposal AND view.kind = :kind
                  AND view.is_default AND change.id > :after
                ORDER BY change.id
                LIMIT :limit
            """),
            {
                "proposal": proposal,
                "kind": kind,
                "after": after,
                "limit": CHANGES_PAGE_SIZE,
            },
        )
        rows = result.all()

    return [
        Change(
            id=id_, patch=json.loads(patch), before=json.loads(before), tab_id=tab_id
        )
        for id_, patch, before, tab_id in rows
    ]


async def watch_default_view_changes(
    engine: AsyncEngine, proposal: int, kind: str, after: int, *, read_only: bool
) -> AsyncGenerator[list[Change]]:
    """Each batch of newer changes to the default view, polled every POLL_INTERVAL.

    While `read_only`, no change can arrive, so it yields the changes the file
    already holds, then polls nothing and waits until the subscriber leaves.

    Raises:
        InvalidInputError: `after` is past the view's newest change, so the tab
            reads the view again. A `views.sqlite` made anew shows here only
            while it holds fewer changes than the tab has seen.
    """
    newest = (await read_default_view(engine, proposal, kind)).last_change_id
    if after > newest:
        msg = f"Change {after} is past the view's newest change, {newest}"
        raise InvalidInputError(msg)

    if read_only:
        while after < newest and (
            changes := await read_changes_after(engine, proposal, kind, after)
        ):
            after = changes[-1].id
            yield changes
        await asyncio.Event().wait()

    failing = False
    changes = []

    while True:
        # A full page leaves more changes waiting, so the next page goes at once.
        if len(changes) < CHANGES_PAGE_SIZE:
            await asyncio.sleep(POLL_INTERVAL)

        try:
            changes = await read_changes_after(engine, proposal, kind, after)
        # Any error, as run_updates does: a subscription that ends here makes
        # the tab read the whole view again and show Layout not loaded.
        except Exception as exc:
            changes = []
            if not failing:
                await logger.awarning(
                    "Default view changes poll failed, retrying",
                    proposal=proposal,
                    kind=kind,
                    error=repr(exc),
                    exc_info=True,
                )
            failing = True
            continue

        failing = False
        if changes:
            after = changes[-1].id
            yield changes
