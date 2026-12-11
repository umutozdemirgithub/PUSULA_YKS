#!/bin/sh
# Build a Caddy candidate with an explicit compiler; never use a moving Go tag.
set -eu
case "$(uname -m)" in
    x86_64) arch=amd64; digest=174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91 ;;
    aarch64) arch=arm64; digest=6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb ;;
    *) echo 'Unsupported Caddy build architecture' >&2; exit 1 ;;
esac
mkdir -p /opt/pusula-go /out/evidence
archive=/tmp/go1.27.5.linux-$arch.tar.gz
curl --fail --show-error --silent --location --retry 3 --proto '=https' --proto-redir '=https' -o "$archive" "https://go.dev/dl/go1.27.5.linux-$arch.tar.gz"
printf '%s  %s\n' "$digest" "$archive" | sha256sum -c -
tar -xzf "$archive" -C /opt/pusula-go
export PATH=/opt/pusula-go/go/bin:$PATH
export GOTOOLCHAIN=local GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org
export GOPRIVATE= GONOSUMDB= GONOPROXY= GOFLAGS= GOENV=off GOWORK=off
export CGO_ENABLED=0 GOOS=linux GOARCH="$arch" GOBIN=/out
export GOPATH=/tmp/pusula-gopath GOCACHE=/tmp/pusula-gocache
# Capture the actual old binary and its registered modules before replacement.
go version > /out/evidence/go-version.txt
grep -Fx "go version go1.27.5 linux/$arch" /out/evidence/go-version.txt
printf '%s  %s\n' "$digest" "go1.27.5.linux-$arch.tar.gz" > /out/evidence/go-archive.sha256
go version -m /usr/bin/caddy > /out/evidence/original-buildinfo.txt
/usr/bin/caddy list-modules > /out/evidence/original-modules.txt
getcap /usr/bin/caddy > /tmp/caddy-original-cap.txt
awk '{print $2}' /tmp/caddy-original-cap.txt > /out/evidence/original-capability.txt
sha256sum /usr/bin/caddy | awk '{print $1}' > /out/evidence/original-binary.sha256
go install -trimpath -ldflags='-s -w' github.com/caddyserver/caddy/v2/cmd/caddy@v2.11.9
go version -m /out/caddy > /out/evidence/rebuilt-buildinfo.txt
/out/caddy list-modules > /out/evidence/rebuilt-modules.txt
/out/caddy version > /out/evidence/rebuilt-version.txt
# Fail closed on a compiler/source mismatch, replacement or dependency drift.
awk 'NR==1 { if ($NF != "go1.27.5") exit 1 } $1=="mod" && $2=="github.com/caddyserver/caddy/v2" && $3=="v2.11.9" {n++} END {if(n!=1) exit 1}' /out/evidence/rebuilt-buildinfo.txt
grep -E '^v2\.11\.9([[:space:]]|$)' /out/evidence/rebuilt-version.txt
if grep -Eq '^[[:space:]]*=>' /out/evidence/original-buildinfo.txt /out/evidence/rebuilt-buildinfo.txt; then echo 'Module replacement requires separate review' >&2; exit 1; fi
for kind in original rebuilt; do
    awk '$1=="dep" && $2!="github.com/caddyserver/caddy/v2" {print $2, $3, $4}' "/out/evidence/$kind-buildinfo.txt" > "/tmp/$kind-deps.unsorted"
    test -s "/tmp/$kind-deps.unsorted"
    LC_ALL=C sort "/tmp/$kind-deps.unsorted" > "/out/evidence/$kind-dependencies.txt"
    LC_ALL=C sort "/out/evidence/$kind-modules.txt" > "/tmp/$kind-modules.sorted"
done
cmp /out/evidence/original-dependencies.txt /out/evidence/rebuilt-dependencies.txt
cmp /tmp/original-modules.sorted /tmp/rebuilt-modules.sorted
sha256sum /out/caddy | awk '{print $1}' > /out/evidence/rebuilt-binary.sha256
# Final image receives only executable and evidence, not compiler/caches.
