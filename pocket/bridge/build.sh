#!/bin/bash
# Run from a Linux x86-64 build host with Go, gcc and gzip.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p dist
bash -n relay/install.sh
export GOFLAGS=-buildvcs=false
CGO_ENABLED=1 go build -tags 'netgo osusergo sqlite_omit_load_extension' -trimpath -ldflags='-s -w -linkmode external -extldflags -static' -o dist/pocketbridge ./relay
gzip -9nc dist/pocketbridge >tool/relay.gz
go build -trimpath -ldflags="-s -w" -tags "netgo osusergo" -o dist/setup-test ./tool
CGO_ENABLED=0 GOOS=windows GOARCH=amd64 go build -trimpath -ldflags="-s -w" -tags "netgo osusergo" -o desktop/BridgeWorker.exe ./tool
go test -tags 'netgo osusergo sqlite_omit_load_extension' ./...
