import json
from dataclasses import dataclass
from typing import Annotated, NewType

import strawberry
from strawberry.scalars import JSON
from strawberry.types import Info
from strawberry.types.nodes import SelectedField

from .. import get_logger
from ..shared.const import DamnitType, PreviewReason
from ..utils import (
    create_map,
    python_type_to_damnit_type,
    summary_type_to_damnit_type,
)
from .serialization import serialize

logger = get_logger()


@dataclass(frozen=True)
class KnownVariable:
    name: str
    title: str
    dtype: DamnitType


KNOWN_VARIABLES = (
    KnownVariable(name="proposal", title="Proposal", dtype=DamnitType.NUMBER),
    KnownVariable(name="run", title="Run", dtype=DamnitType.NUMBER),
    KnownVariable(name="start_time", title="Timestamp", dtype=DamnitType.TIMESTAMP),
    KnownVariable(name="comment", title="Comment", dtype=DamnitType.STRING),
    KnownVariable(name="added_at", title="Added at", dtype=DamnitType.TIMESTAMP),
)

KNOWN_DTYPES = {v.name: v.dtype for v in KNOWN_VARIABLES}


Any = NewType("Any", object)
Timestamp = NewType("Timestamp", float)

# The client works in JS milliseconds; the server works in seconds. Parse
# incoming cursors down to seconds and serialize outgoing ones back to
# milliseconds so both sides stay in their native unit.
SCALAR_MAP = {
    Any: strawberry.scalar(name="Any"),
    Timestamp: strawberry.scalar(
        name="Timestamp",
        parse_value=lambda value: value / 1000,
        serialize=lambda value: value * 1000,
    ),
}

strawberry.enum(DamnitType, graphql_name_from="value")
strawberry.enum(PreviewReason, graphql_name_from="value")

# Selecting any of these makes a preview read its data, not only its header
_PREVIEW_DATA_FIELDS = frozenset({"data", "coords", "attrs"})


@strawberry.type
class CellError:
    message: str
    cls: str

    @classmethod
    def from_attrs(cls, attributes):
        """Pull the error out of a `run_variables.attributes` value.

        When a variable fails for one run, DAMNIT stores a JSON string like
        ``{"error": "...", "error_cls": "..."}`` in that cell's `attributes`
        column. Returns a `CellError`, or None if the cell has no error.
        """
        if not isinstance(attributes, str):
            return None
        try:
            attributes = json.loads(attributes)
        except ValueError:
            logger.error(
                "Failed to parse run_variables.attributes JSON: %r", attributes
            )
            return None
        if not isinstance(attributes, dict):
            return None

        message = attributes.get("error")
        error_cls = attributes.get("error_cls")
        if isinstance(message, str) and isinstance(error_cls, str):
            return cls(message=message, cls=error_cls)

        return None


@strawberry.type
class CellSummary:
    value: Any | None
    dtype: DamnitType


@strawberry.type
class PreviewData:
    dtype: DamnitType
    name: str
    dims: list[str]
    shape: list[int]
    coords: JSON | None = None  # FIX: # pyright: ignore[reportInvalidTypeForm]
    attrs: JSON | None = None  # FIX: # pyright: ignore[reportInvalidTypeForm]
    data: Any | None = None
    # When the value this was read from was computed, which a live push cannot
    # move on as it moves the cell's own time
    computed_at: Timestamp | None = None


@strawberry.type
class PreviewUnavailable:
    reason: PreviewReason
    detail: str | None


CellPreview = Annotated[
    PreviewData | PreviewUnavailable, strawberry.union("CellPreview")
]


def _to_cell_preview(preview, *, computed_at):
    """Return the GraphQL type of a dict that `PreviewPool.read_preview` returns."""
    if "reason" in preview:
        return PreviewUnavailable(
            reason=PreviewReason(preview["reason"]), detail=preview["detail"]
        )

    return PreviewData(
        dtype=DamnitType(preview["dtype"]),
        name=preview["name"],
        dims=preview["dims"],
        shape=preview["shape"],
        coords=preview.get("coords"),
        attrs=preview.get("attrs"),
        data=preview.get("data"),
        computed_at=computed_at,
    )


def _selects_preview_data(selections):
    for selection in selections:
        if isinstance(selection, SelectedField):
            if selection.name in _PREVIEW_DATA_FIELDS:
                return True
        elif _selects_preview_data(selection.selections):
            return True
    return False


@strawberry.type
class Cell:
    # `id` is the cell's global identity, "{database}:{proposal}:{run}:{name}".
    # `database` is in it because the same (proposal, run, name) can be served
    # through two databases (a guest proposal also opened directly), so it is
    # scoped the same way the run's own key is. `error` describes the whole cell:
    # a failed variable still carries a summary, with a null value.
    id: strawberry.ID
    name: str
    error: CellError | None
    # When DAMNIT stored the value; for a value typed by hand in the DAMNIT GUI,
    # the time of that edit.
    computed_at: Timestamp | None
    summary: CellSummary
    _database: strawberry.Private[str]
    _run_id: strawberry.Private[tuple[int, int]]

    @strawberry.field
    async def preview(self, info: Info) -> CellPreview | None:
        """The run's preview of this variable, or why it has none.

        Null with an error when the read failed, which a retry may fix. With no
        `data`, `coords` or `attrs` selected, it reads only the file's headers.
        """
        # A query may select the field more than once, and GraphQL merges them
        full = any(
            _selects_preview_data(field.selections) for field in info.selected_fields
        )
        key = (self._database, self._run_id, self.name, full)
        preview = await info.context.preview_loader.load(key)
        return _to_cell_preview(preview, computed_at=self.computed_at)


def _unwrap(entry):
    """Return the bare value whether the record entry is wrapped as
    ``{"value": ...}`` (from `fetch_cells`) or a raw scalar (from
    `run_info`)."""
    if isinstance(entry, dict):
        return entry.get("value")
    return entry


@strawberry.type
class RunId:
    proposal: str
    run: int


@strawberry.type
class DamnitRun:
    # Identity trio: `database` is the addressing handle echoed back, while
    # `proposal` and `run` are facts from the row. Runs collide across
    # proposals within one file, so all three are needed to key a run.
    database: str
    proposal: str
    run: int
    _cells: strawberry.Private[list[Cell]]

    @strawberry.field
    def cells(self, names: list[str] | None = None) -> list[Cell]:
        if names is None:
            return self._cells
        requested = set(names)
        return [c for c in self._cells if c.name in requested]

    @classmethod
    def _iter_cells(cls, record, *, database, proposal, run):
        prefix = f"{database}:{proposal}:{run}:"
        for name, entry in record.items():
            if entry is None:
                continue
            if not isinstance(entry, dict):
                entry = {"value": entry}
            dtype = cls.get_dtype(name, entry)
            value, dtype = serialize(entry["value"], dtype=dtype)
            error = CellError.from_attrs(entry.get("attributes"))
            if error is not None:
                # A failed cell has no value to render, so its summary type is
                # not worth keeping. The client merges a cell's summary without
                # being able to see the error alongside it, so a heavy dtype
                # here would look like a value @lightweight held back and pin
                # whatever the cell held before it failed.
                dtype = DamnitType.STRING
            yield Cell(
                id=strawberry.ID(prefix + name),
                name=name,
                error=error,
                computed_at=entry.get("timestamp"),
                summary=CellSummary(value=Any(value), dtype=dtype),
                _database=database,
                _run_id=(int(proposal), run),
            )

    @classmethod
    def from_db(cls, record, *, database):
        database = str(database)
        # Cell ids join their parts with ":", so a part carrying one of its own
        # would let two different cells share an id and collide in the client's
        # cache. Only `database` can: it is the handle the client sent, and a
        # path handle is coming.
        if ":" in database:
            msg = f"Database handle may not contain ':': {database!r}"
            raise ValueError(msg)

        # Both callers key their rows on (proposal, run), so a record without
        # them is a bug upstream. Fail here rather than mint a `"None"`
        # proposal that quietly becomes a cache key on the client.
        proposal = _unwrap(record["proposal"])
        if proposal is None:
            msg = "Run record has no proposal."
            raise ValueError(msg)
        proposal = str(proposal)
        run = int(_unwrap(record["run"]))
        return cls(
            database=database,
            proposal=proposal,
            run=run,
            _cells=list(
                cls._iter_cells(record, database=database, proposal=proposal, run=run)
            ),
        )

    @staticmethod
    def known_variables():
        return create_map(
            [{"name": v.name, "title": v.title, "tags": []} for v in KNOWN_VARIABLES],
            key="name",
        )

    @staticmethod
    def get_dtype(name, entry):
        known = KNOWN_DTYPES.get(name)
        if known is not None:
            return known

        summary_type = entry.get("summary_type")
        if summary_type is not None:
            dtype = summary_type_to_damnit_type(summary_type)
            if dtype is not None:
                return dtype

        value = entry.get("value")
        dtype = python_type_to_damnit_type(type(value))
        if dtype is not None:
            return dtype

        return DamnitType.STRING


@strawberry.type
class TableMeta:
    runs: list[RunId]
    variables: JSON
    tags: JSON
    groups: JSON
    # Kept one release for tabs still open on a frontend that selects it.
    timestamp: Timestamp = strawberry.field(
        default=0, deprecation_reason="Always 0: live updates start from since: 0."
    )

    @classmethod
    def from_snapshot(cls, snapshot):
        return cls(
            runs=[
                RunId(proposal=str(proposal), run=int(run))
                for proposal, run in snapshot["runs"]
            ],
            variables=snapshot["variables"],
            tags=snapshot["tags"],
            groups=snapshot["groups"],
        )
