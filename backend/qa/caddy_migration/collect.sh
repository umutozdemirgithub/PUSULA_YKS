#!/bin/sh
# Candidate only. Never overwrite /out/caddy or the accepted builder graph.
set -eu
stage=baseline
trap 'rc=$?; echo "$stage exit=$rc" > /evidence/candidate-stage.txt; if [ "$rc" -ne 0 ]; then echo "Candidate failed: $stage ($rc)" >&2; fi' 0
export PATH=/opt/pusula-go/go/bin:$PATH
export GOTOOLCHAIN=local GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org
export GOPRIVATE= GONOSUMDB= GONOPROXY= GOENV=off GOWORK=off GOFLAGS=
export CGO_ENABLED=0 GOOS=linux GOARCH=amd64 GOPATH=/tmp/pusula-gopath GOCACHE=/tmp/pusula-gocache
sha256sum -c /baseline/rc19-baseline.sha256 > /evidence/baseline-before.txt
mkdir -p /tmp/pusula-migration
cp /tmp/pusula-caddy-main/main.go /tmp/pusula-caddy-main/go.mod /tmp/pusula-caddy-main/go.sum /tmp/pusula-migration/
cp /out/evidence/rebuilt-buildinfo.txt /evidence/baseline-buildinfo.txt
cp /out/evidence/rebuilt-modules.txt /evidence/baseline-modules.txt
cp /out/evidence/rebuilt-dependencies.txt /evidence/baseline-dependencies.txt
cd /tmp/pusula-migration
stage=upstream-candidate-resolution
cert=github.com/smallstep/certificates
commit=6d5a251fbe010383c93ead1ab451a329986b80ca
# Resolve the exact merged upstream commit, never a floating branch.
go mod download -json "$cert@$commit" > /evidence/cert-download.json
version=$(go list -m -f '{{.Version}}' "$cert@$commit")
case "$version" in *20261105213751-6d5a251fbe01) ;; *) echo "Unexpected certificates pseudo-version: $version" >&2; exit 1;; esac
printf '%s\n' "$version" > /evidence/cert-version.txt
go mod edit -require="$cert@$version" -require=go.step.sm/crypto@v0.92.0 -require=github.com/go-jose/go-jose/v4@v4.1.9 -require=github.com/go-chi/chi/v5@v5.5.0
go mod tidy
go mod verify
go list -m all > /evidence/candidate-module-graph.txt
cp go.mod /evidence/candidate-go.mod.txt
cp go.sum /evidence/candidate-go.sum.txt
stage=compile
go list -mod=readonly -deps -tags=nobadger,nomysql,nopgx -json . > /evidence/candidate-package-graph.json
go build -mod=readonly -tags=nobadger,nomysql,nopgx -trimpath -ldflags='-s -w' -o /tmp/pusula-candidate-caddy .
go version -m /tmp/pusula-candidate-caddy > /evidence/candidate-buildinfo.txt
/tmp/pusula-candidate-caddy list-modules > /evidence/candidate-modules.txt
/tmp/pusula-candidate-caddy version > /evidence/candidate-version.txt
sha256sum /tmp/pusula-candidate-caddy > /evidence/candidate-binary.sha256
stage=configuration-validation
PUSULA_DOMAIN=localhost /tmp/pusula-candidate-caddy validate --config /baseline/Caddyfile --adapter caddyfile > /evidence/candidate-config.stdout.txt 2> /evidence/candidate-config.stderr.txt
stage=upstream-unit-tests
# Test only locally runnable upstream packages; a failure blocks this candidate.
go test -mod=readonly -tags=nobadger,nomysql,nopgx -timeout=180s go.step.sm/crypto/jose github.com/smallstep/certificates/acme/api github.com/caddyserver/caddy/v2/modules/caddypki > /evidence/candidate-tests.txt 2>&1
stage=scan
GOBIN=/tmp/pusula-migration-tools go install golang.org/x/vuln/cmd/govulncheck@v1.11.0
scanner=/tmp/pusula-migration-tools/govulncheck
go version -m "$scanner" > /evidence/scanner-buildinfo.txt
sha256sum "$scanner" > /evidence/scanner.sha256
awk '$1=="mod" && $2=="golang.org/x/vuln" && $3=="v1.11.0" {n++} END {exit !(n==1)}' /evidence/scanner-buildinfo.txt
"$scanner" -json -tags=nobadger,nomysql,nopgx . > /evidence/source-scan.jsonl 2> /evidence/source-scan.stderr.txt
"$scanner" -json -mode=binary /tmp/pusula-candidate-caddy > /evidence/binary-scan.jsonl 2> /evidence/binary-scan.stderr.txt
stage=baseline-recheck
sha256sum -c /baseline/rc19-baseline.sha256 > /evidence/baseline-after.txt
stage=completed
