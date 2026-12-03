# DAMNIT - Web client

This is a prototype web client for DAMNIT.

## Description

The application enables visualization and interaction with the DAMNIT table.

### Technologies

- React (web framework)
- Redux (global storage)
- Apollo Client (GraphQL client)
- Mantine UI (styled components)
- Glide Data Grid (table component)
- Plotly.js (plotting library)
- Vite (build tool)
- Vitest (testing)

### Architecture

`packages/ui` holds the product; the apps are thin shells around it. The tree is
layered, and ESLint enforces the layering, so a mistake fails lint rather than
review:

```
packages/ui/src/
  app/          wiring: providers, routes, pages, store (the only layer that
                knows everything)
  features/     auth, context-file, dashboard, plots, proposals, table
  components/   presentational only: no store, auth, or Apollo
  graphql/      Apollo client, shared documents, operation names
  hooks/  lib/  utils/  styles/   shared leaves
  data/         the table slice and the proposal queries: the server state
                still held outside Apollo
```

Imports run one way: `components / lib / utils / graphql` <- `features` <-
`app`. Two rules are worth knowing before you write an import:

- **Features do not import each other.** The single exception is `dashboard`,
  which is the workspace composite: it may compose `table`, `plots`,
  `context-file`, and `auth`. That exception is enumerated in the boundaries
  config; leaf-to-leaf stays banned. Cross-feature reactions belong in
  `app/store/listeners.ts`, next to the existing ones.
- **A feature may only reach the store's typed surface**
  (`app/store/hooks|selectors|thunks|actions|types`), never the reducer
  assembly or the store itself. Read another feature's state through the
  selectors it exports, never with an inline `useAppSelector((s) => s.other)`:
  ESLint sees imports, not state reads, so that one is on you.

Imports outside a file's own folder use the `#src/*` subpath import
(`#src/utils/format`), never `../`. Same-folder imports stay relative (`./`).
That keeps a file's imports stable when the tree moves, and it is enforced.

### Data flow

Every GraphQL fetch goes through an Apollo hook, and the Apollo cache is the
render source. `DamnitRun` carries an identity trio (`database`, `proposal`,
`run`) and the cache keys it on all three, since run numbers collide across
proposals in one file (`typePolicies` in `graphql/type-policies.ts`).

- **Table rows and summary plots** render from the cache. The row layout is the
  server-ordered `metadata.runs`; a cell's value is looked up by the run's
  identity. `useTableRuns` owns one watched lightweight query and `fetchMore`s
  the pages the user scrolls to; the `Query.runs` field policy (`keyArgs`
  `['database']`) dedups every page, deferred fill, and pushed run into one
  list. The heavy pass still runs: after a page lands, its blanked heavy values
  are refetched (`network-only`, throttled by the priority link) and merge into
  the same runs. The `DamnitRun.cells` field policy (`keyArgs: false`) merges
  the lightweight, deferred, and pushed cell sets into one bag per run, keyed by
  name; a held-back blank (an errorless null) never overwrites a value already
  in place.
- **Preview plots** read each run's `Cell.preview` through `runs(ids:)`, in
  two kinds of request. The meta request asks each run for its metadata,
  which the API reads from the file headers. The data requests then fetch
  only the runs the plot displays: every run of a line, one run of an image or a
  heatmap. Each request has its own `PreviewLoader`, and a data request takes
  50 runs. The priority link sends the data requests one at a time, ahead of
  the table's deferred pass. Both kinds write into the cache, where the
  `Cell.preview` field policy merges them. `usePreviewPlotData` watches the
  cache with `returnPartialData`, so the plot fills in as requests land. A
  line arrives as base64 of float64 bytes, and a heatmap as float32.

Liveness comes from the cache. The `run_updates` subscription (`use-proposal`)
writes changed runs into the normalized cache and, when the run list, variables,
or tags change, replaces the `TableMeta` entry. It subscribes with `since: 0`,
as the server reads only rows newer than its last-seen timestamp. Leaving a
proposal drops its cached fields and collects the runs they referenced
(`app/store/listeners.ts`), deferred until the departing page's watchers have
unsubscribed so the eviction cannot send them back to the network. There is no
stale-proposal guard: the three-part key makes a departed proposal's runs
unreadable by the next one.

## Installation

Clone the project and run the following on the root folder:

```sh
pnpm install
```

## Usage

After the installation, start the app with a development server:

```sh
pnpm run dev:app
```

and navigate to `localhost:5173` on your favorite browser.

You might need to supply a couple of environment variables to connect to a
running web server. Add an `.env` file on `apps/app` with the following:

```ini
# .env
VITE_API = "http://127.0.0.1:30200"
```

## Testing

The frontend has five levels of tests, told apart by what is real in each.
Run every command from the `frontend` folder.

| Level                  | What is real                                                                     | Where it lives                               | Command                                    | CI check               |
| ---------------------- | -------------------------------------------------------------------------------- | -------------------------------------------- | ------------------------------------------ | ---------------------- |
| `*.test.ts`            | Logic in Node, with no DOM                                                       | `packages/ui/tests`, `packages/shared/tests` | `pnpm test:unit:node`                      | `unit`                 |
| `*.test.tsx`           | Components with the store and the Apollo cache, in Chromium, with no app started | `packages/ui/tests`                          | `pnpm test:unit:browser`                   | `unit`                 |
| Mocked spec            | The whole app in Chromium; the test answers every request                        | `apps/app/tests/integration`                 | `pnpm test:integration`                    | `integration`          |
| App e2e spec           | The app's production build against the real API; the test answers nothing        | `apps/app/tests/e2e`                         | `pnpm test:e2e:app`                        | `e2e-app`              |
| Site and demo e2e spec | Each app's production build; the test answers nothing                            | `apps/site/tests/e2e`, `apps/demo/tests/e2e` | `pnpm test:e2e:site`, `pnpm test:e2e:demo` | `e2e-site`, `e2e-demo` |

`pnpm test:unit`, or `pnpm test` for short, runs both Vitest levels, and the
`unit` check runs it in CI. The mock API's own test lives in
`packages/shared/tests`. Shared runs Vitest with its defaults, so every test
there runs in Node, whatever its extension. Shared test helpers (the render
wrapper, the Node setup) live in `packages/ui/tests/support` and are imported
via `#tests/support/...`.

The mocked suite is called `integration` in its folder, its script and its CI
check. Here that word means the app against a mocked API.

### Which level a new test takes

A new test takes the first of these levels that can show its behavior:

1. `*.test.ts`: logic with no DOM.
2. `*.test.tsx`: one component or hook, with the store, the Apollo cache or a
   memory router when it reads them. A grid ref is faked.
3. A mocked spec: anything that needs the drawn grid, the app's route table,
   the HTTP or websocket client, or a whole page.
4. An e2e spec: one per workflow, to show that the API's real answers reach
   the page.

Only the app has a mocked suite. A site or demo test that needs a page is an
e2e spec in that app's suite.

The grid is tested only through Playwright, for two reasons. Its drivers send
Playwright's mouse events. Vitest draws in fallback fonts, so a column width
measured there is not the one users see.

Before the first Playwright run, install Chromium with
`pnpm playwright:install`. `pnpm test:e2e:app` also needs the API installed once.
For that install, how the app's two suites run and the integration suite's
layout, see [`apps/app/tests/README.md`](apps/app/tests/README.md). For the
drivers every suite shares, see [`packages/testing/README.md`](packages/testing/README.md).

## Deployment

Deployments are done on DMZ hosts, which server static files via nginx running in a docker container managed via compose.

The repository should be checked out under `/data/srv/damnit-web/{test,prod}`, the host is `exfldamnittest01.desy.de` for test and `exfldamnitprod01.desy.de` for prod.

Docker compose is used to manage the service, with files for the deployment `compose.{test,prod}.yml`. Select the file with the `-f` flag in docker compose:

```sh
# Build test's images from the checkout and start it in the background:
DAMNIT_WEB_VERSION=$(../scripts/version.sh) docker compose -f compose.test.yml up -d --build

# Check out the newest release tag on main. Then build prod's images and start it the same way:
git fetch --tags --prune --prune-tags origin &&
  tag=$(git describe --tags --abbrev=0 --match '[0-9]*.[0-9]*.[0-9]*' origin/main) &&
  git checkout "$tag" &&
  DAMNIT_WEB_VERSION=$(../scripts/version.sh) docker compose -f compose.prod.yml up -d --build
```

A build stops at the Dockerfile's check when `DAMNIT_WEB_VERSION` is unset or empty. Every other compose command runs without it.

The compose project will be named `damnit-web-{test,prod}`, which can then be used to manage the service:

```sh
# Then standard compose commands with the project, e.g.
docker compose -p damnit-web-test {ps,logs,restart,stop,down}
```

`up` needs the file, so start a stack again after `down` from its checkout, here prod's. A plain `up` reuses the images it has, so only `--build` makes a new version:

```sh
docker compose -f compose.prod.yml up -d
```

Before the first build, create `frontend/.env` beside the compose files. Compose reads it on its own. The test and prod files need these variables, shown here with example values for test:

```ini
# frontend/.env
PUBLIC_URL="https://damnit-test.xfel.eu"
APP_BASE_PATH="/app"
DEMO_BASE_PATH="/demo"
API_URL="http://127.0.0.1:30200"

# Optional, for analytics:
# UMAMI_WEBSITE_ID="..."
# UMAMI_HOST_URL="..."
```

The base paths take no trailing slash. For `compose.dev.yml` and `compose.local.yml`, also set the preview ports `APP_PREVIEW_PORT` and `SITE_PREVIEW_PORT`, such as `4173` and `4174`.

### Certificates

Certificates are managed via `getssl` script as per DESY's documentation, see the [DESY CA Documentation](https://www-ca.desy.de/acme/index_ger.html) and [getssl documentation](https://github.com/srvrco/getssl) for details. Key parts of the configuration are:

```env
# ~/.getssl/damnit-test.xfel.eu/getssl.cfg
# Include current host name as SAN
SANS="exfldamnittest01.desy.de"

# Certs for test:
DOMAIN_CERT_LOCATION="/data/certs/damnit-test.xfel.eu.pem"
DOMAIN_KEY_LOCATION="/data/certs/damnit-test.xfel.eu.key"
CA_CERT_LOCATION="/data/certs/damnit-test.xfel.eu-chain.pem"

# Restart test project so it uses new certs:
RELOAD_CMD="docker compose -p dw-test restart frontend"
```

With a similar config for prod.

The following crontab entry is used to check/refresh the certificates, which runs once a week:

```crontab
0 0 * * 0 root /root/.getssl/bin/getssl -u -a -q | logger -e -s -t getssl
```
