#!/bin/sh
# Evidence only: no risk waiver or change to the accepted runtime.
set -eu
export PATH=/opt/pusula-go/go/bin:$PATH
export GOTOOLCHAIN=local GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org
export GOPRIVATE= GONOSUMDB= GONOPROXY= GOENV=off GOWORK=off
export CGO_ENABLED=0 GOOS=linux GOARCH=amd64 GOPATH=/tmp/pusula-gopath GOCACHE=/tmp/pusula-gocache
export GOFLAGS=-mod=readonly GOBIN=/tmp/pusula-risk-tools
cd /tmp/pusula-caddy-main
sha256sum -c /audit/rc19-baseline.sha256 > /evidence/baseline-verification.txt
cp /out/evidence/rebuilt-buildinfo.txt /evidence/buildinfo.txt
cp /out/evidence/rebuilt-dependencies.txt /evidence/dependencies.txt
cp /out/evidence/rebuilt-modules.txt /evidence/modules.txt
cp go.mod /evidence/go.mod.txt
cp go.sum /evidence/go.sum.txt
go version > /evidence/go-version.txt
# Installation uses a separate module context and authenticated module downloads.
GOFLAGS= go install golang.org/x/vuln/cmd/govulncheck@v1.11.0
scanner="$GOBIN/govulncheck"
go version -m "$scanner" > /evidence/scanner-buildinfo.txt
sha256sum "$scanner" > /evidence/scanner.sha256
awk '$1=="mod" && $2=="golang.org/x/vuln" && $3=="v1.11.0" {n++} END {exit !(n==1)}' /evidence/scanner-buildinfo.txt
go list -deps -tags=nobadger,nomysql,nopgx -json . > /evidence/package-graph.json
go mod why -m github.com/go-jose/go-jose/v3 > /evidence/go-jose-module-why.txt
# JSON mode reports vulnerabilities without using their count as the process exit status.
# Nonzero process status is a scanner failure, not a clean finding.
"$scanner" -json -tags=nobadger,nomysql,nopgx . > /evidence/source-scan.jsonl 2> /evidence/source-scan.stderr.txt
"$scanner" -json -mode=binary /out/caddy > /evidence/binary-scan.jsonl 2> /evidence/binary-scan.stderr.txt
sha256sum -c /audit/rc19-baseline.sha256 > /evidence/baseline-after.txt
