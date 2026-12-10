#!/bin/sh
# Prints the version a build takes: DAMNIT_WEB_VERSION=$(../scripts/version.sh) docker compose ... --build
cd "$(dirname "$0")" && exec git describe --tags --match '[0-9]*.[0-9]*.[0-9]*' --always
