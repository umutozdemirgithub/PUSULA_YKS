#!/bin/sh
# Isolated RC21 candidate only. No mutable resolution or production promotion.
set -eu
stage=baseline
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "Locked candidate failed at $stage ($rc)" >&2; fi' 0
export PATH=/opt/pusula-go/go/bin:$PATH
export GOTOOLCHAIN=local GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org
export GOPRIVATE= GONOSUMDB= GONOPROXY= GOENV=off GOWORK=off GOFLAGS=
export CGO_ENABLED=0 GOOS=linux GOARCH=amd64 GOAMD64=v1 GOPATH=/tmp/pusula-gopath GOCACHE=/tmp/pusula-gocache
[ "$(uname -m)" = x86_64 ]
go version | grep -Fx 'go version go1.27.5 linux/amd64'
sha256sum -c /tmp/rc19-baseline.sha256
mkdir -p /tmp/pusula-migration /out/jose-evidence
cp /tmp/pusula-caddy-main/main.go /tmp/pusula-migration/main.go
cp /tmp/rc21-locks/go.mod /tmp/rc21-locks/go.sum /tmp/pusula-migration/
cd /tmp/pusula-migration
stage=locked-compile
go build -mod=readonly -tags=nobadger,nomysql,nopgx -trimpath -ldflags='-s -w' -o /tmp/pusula-candidate-caddy .
go mod verify
go list -mod=readonly -m all > /tmp/candidate-graph.txt
stage=exact-candidate-identity
cmp go.mod /tmp/rc21-locks/go.mod
cmp go.sum /tmp/rc21-locks/go.sum
cmp /tmp/candidate-graph.txt /tmp/rc21-locks/module-graph.txt
go version -m /tmp/pusula-candidate-caddy > /out/jose-evidence/buildinfo.txt
cmp /out/jose-evidence/buildinfo.txt /tmp/rc21-locks/buildinfo.txt
/tmp/pusula-candidate-caddy list-modules > /out/jose-evidence/modules.txt
cmp /out/jose-evidence/modules.txt /tmp/rc21-locks/modules.txt
sha256sum -c /tmp/rc21-locks/binary.sha256
sha256sum /tmp/pusula-candidate-caddy | awk '{print $1}' > /out/jose-evidence/binary.sha256
cp /out/evidence/original-capability.txt /out/jose-evidence/original-capability.txt
sha256sum -c /tmp/rc19-baseline.sha256
cp /tmp/pusula-candidate-caddy /out/jose-caddy
echo 'RC21 exact locked candidate: PASS'
