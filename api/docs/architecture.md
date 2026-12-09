# Architecture

!!! warning

    This document summarises the **target** architectural pattern for the DAMNIT web API.

    Code may not have been refactored to match this pattern yet.

`damnit_api` is organized as vertical feature slices with port/adapter edges.

Vertical slices means that each capability owns a module containing everything from its HTTP/GraphQL surface down to its data access.

Port/adapter edges means that I/O boundaries (external databases, MyMdC, etc...) are abstracted behind repositories and ports.

For more information, see [ADR-000](adr/000-vertical-slice-architecture.md).

## Package map

| Package                           | Capability                              | What belongs there                                                                                                        | Status  | Today                                                                     |
| --------------------------------- | --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- | ------- | ------------------------------------------------------------------------- |
| `runs/`                           | Run/variable data - the core domain     | Domain models, repository interface + implementations, serialization, preview extraction, its GraphQL types and resolvers | Planned | `db.py` + `data.py`; resolvers in `graphql/queries.py`/`subscriptions.py` |
| `proposals/`                      | Proposal metadata and lookup            | Proposal models, MyMdC-backed metadata services, path locator                                                             | Planned | `metadata/`                                                               |
| `auth/`                           | Authentication and authorization        | OAuth flow, sessions, token store, `User`, permission classes, the access policy                                          | Partial | Policy still in `metadata/services.py`                                    |
| `contextfile/`                    | Context-file viewing                    | File reading, watching, its routes                                                                                        | Done    | As-is                                                                     |
| `views/`                          | Saved views of every kind               | The views and their change log, the change mutation, one sub-package per kind's layout model: `table/`                    | Done    | As-is                                                                     |
| `users/`                          | The people who change saved views       | Writing a person, or their newest name, inside the caller's transaction                                                   | Done    | As-is                                                                     |
| `graphql/`                        | GraphQL transport only                  | Schema assembly, context, directives, controller binding - no resolvers, no domain logic                                  | Partial | Assembly still in `shared/gql.py`; resolvers still here                   |
| `databases/`                      | The app's own DB files (infrastructure) | One subpackage per file with its engine, migrations, models: `views/` for `views.sqlite`, `proposals/` for `proposals.sqlite` | Partial | Library `libs/databases` (`damnit_web.databases`); the engine global and `DBSession` stay in `_db/` |
| `mymdc/`                          | MyMdC client (infrastructure)           | Ports, clients, vendored models                                                                                           | Partial | Library `libs/mymdc` (`damnit_web.mymdc`); the client global and its dependency stay in `_mymdc/`   |
| `core/`                           | Cross-cutting, framework-free           | Shared error classes (see [ADR-001](adr/001-error-classes.md)), `DamnitType`, value types, converters                     | Partial | Value types in library `libs/core` (`damnit_web.core.types`); the rest in `shared/` + `utils.py`    |
| `main.py` / `app.py` / `state.py` | Composition root                        | `AppState`, `create_*` factories, `create_app()` - the only place that may import everything and read settings            | Partial | `main.py` only                                                            |

The infrastructure and `core` code that the sync services share with the API lives in uv workspace libraries under `libs/`. A library never imports `damnit_api`, and takes its configuration as arguments. The API's composition root keeps the global client and engines that it builds from them.

Where new code goes:

- Business logic: the slice that owns the capability.
- Code (not tied to a specific framework) needed by several slices: `core/` (`shared/` for now).
- Code that talks to an external system: behind a port/repository in the infrastructure package.
- Wiring: the composition root.
- If none of these fit, check [ADR-000](adr/000-vertical-slice-architecture.md) rather than extending `utils.py`.

## Import direction

```mermaid
flowchart LR
    root["<b>composition root</b> (main/state)<br/>may import everything; nothing imports it"]
    slices["<b>slices</b>: runs, proposals, auth, contextfile, views, users, graphql (transport)<br/>no slice → slice imports, except via a slice's public interface"]
    infra["<b>infrastructure</b>: libs/databases, libs/mymdc<br/>never import slices"]
    core["<b>core</b>: libs/core types; errors, converters<br/>imports nothing app-specific"]

    root --> slices --> infra --> core
```

The key rules are:

1. **Downward only:** Slices import `core` and infrastructure
  - Slices never import the composition root or another slice's internals.
  - Importing another package's `_underscore` name is always wrong.
2. **Composition root is the top:** it may import everything, but nothing is allowed to import it.
  - If importing a slice from the composition root forces a function-body import to avoid cycles, the type probably belongs in `core/`.
3. **Composition root reads settings:** everything else receives configuration as parameters.
4. **Authorization applied at the edge:** routes and resolvers use dependencies and permission classes.
  - This means that services should not apply authorization rules themselves.
5. **No `if settings.is_local:` outside the composition root:** Local mode is selected by composition, not conditionals throughout the codebase.

Note that these are currently only enforced by convention/review. Import linter/architecture check tool is planned to be added. One edge is checked already: Ruff bans `damnit_api` imports under `libs/`, and CI imports each library in an environment without `damnit_api`.

!!! warning "Current issues"

    - `auth` <--> `metadata` import cycle
    - `shared/gql.py`'s import-everything role
    - Function-body imports working around circular imports
    - Imports 'across' many modules and their files
