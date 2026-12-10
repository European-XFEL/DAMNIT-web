# Deployment

The API runs under the `xdamnprd` account on two hosts. Each serves its own
checkout with Podman Compose, builds the image from source and serves the
API over HTTPS on port 8443.

| Environment | Host          | Checkout                           | Compose file           |
| ----------- | ------------- | ---------------------------------- | ---------------------- |
| Production  | `max-exfl457` | `~/srv/damnit-web/damnit-web-prod` | `api/compose.prod.yml` |
| Test        | `max-exfl458` | `~/srv/damnit-web/damnit-web-test` | `api/compose.test.yml` |

## Deploy a new version

SSH to the host. Check out the code. Rebuild the image. The build takes the
version it reports as `DAMNIT_WEB_VERSION`, which `scripts/version.sh` prints
from the git tag. A build stops at the Dockerfile's check when
`DAMNIT_WEB_VERSION` is unset or empty. Every other compose command runs
without it.

### Production

Production runs the newest release tag on `main`:

```sh
ssh xdamnprd@max-exfl457.desy.de
cd ~/srv/damnit-web/damnit-web-prod
git fetch --tags --prune --prune-tags origin &&
  tag=$(git describe --tags --abbrev=0 --match '[0-9]*.[0-9]*.[0-9]*' origin/main) &&
  git checkout "$tag" &&
  DAMNIT_WEB_VERSION=$(scripts/version.sh) podman compose \
    -f api/compose.prod.yml \
    --podman-build-args="--network=host" \
    up -d --build
```

`api/compose.prod.yml` sets `DW_API_VIEWS_READ_ONLY=true`, so the API
refuses every change to a saved view and stores no login. Its `environment`
list wins over `api/.env`, so turning saved views on takes a commit that
removes the line, once the data protection officer has answered.

### Test

```sh
ssh xdamnprd@max-exfl458.desy.de
cd ~/srv/damnit-web/damnit-web-test
git pull
DAMNIT_WEB_VERSION=$(scripts/version.sh) podman compose \
  -f api/compose.test.yml \
  --podman-build-args="--network=host" \
  up -d --build
```

`--build` rebuilds the image from the checked-out code. Without it, the container
keeps running the old image.

Podman's default network (pasta) fails on these hosts with
`Failed to open() /dev/net/tun: No such device`.
`--podman-build-args="--network=host"` makes the build use the host's
network instead; `network_mode: host` in the compose file does the same for
the running container.

## Quick restart

To restart the running service without pulling or rebuilding:

```sh
damnit-web-up
```

The helper runs this line, here in production's checkout:

```sh
cd ~/srv/damnit-web/damnit-web-prod
podman compose -f api/compose.prod.yml up -d
```

A plain `up` reuses the image it has, so it needs no `DAMNIT_WEB_VERSION`,
and neither do `logs` or `down`. Each still names its file with `-f`, since
podman-compose reads the compose file for every command and cannot manage a
stack with `-p` alone.

## Housekeeping

Past rebuilds leave old, untagged images behind. Clean them up every now and
then:

```sh
podman image prune -f
```

To rebuild from scratch and ignore the layer cache, run your environment's
deploy command with `--no-cache` added to the build args:
`--podman-build-args="--network=host --no-cache"`.
