#!/bin/sh
# Build a Caddy candidate with an explicit compiler; never use a moving Go tag.
set -eu
stage=initialization
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "Caddy build failed at stage: $stage (exit $rc)" >&2; fi' 0
case "$(uname -m)" in
    x86_64) arch=amd64; digest=174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91 ;;
    aarch64) arch=arm64; digest=6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb ;;
    *) echo 'Unsupported Caddy build architecture' >&2; exit 1 ;;
esac
stage=compiler-download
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
stage=original-binary-inventory
# Capture the actual old binary and its registered modules before replacement.
go version > /out/evidence/go-version.txt
grep -Fx "go version go1.27.5 linux/$arch" /out/evidence/go-version.txt
printf '%s  %s\n' "$digest" "go1.27.5.linux-$arch.tar.gz" > /out/evidence/go-archive.sha256
go version -m /usr/bin/caddy > /out/evidence/original-buildinfo.txt
/usr/bin/caddy list-modules > /out/evidence/original-modules.txt
getcap /usr/bin/caddy > /tmp/caddy-original-cap.txt
awk '{print $2}' /tmp/caddy-original-cap.txt > /out/evidence/original-capability.txt
sha256sum /usr/bin/caddy | awk '{print $1}' > /out/evidence/original-binary.sha256
# Caddy Version() reads the dependency list, not debug.BuildInfo.Main.
# Use its authenticated upstream entrypoint in a dedicated main module.
stage=upstream-module-download
mkdir -p /tmp/pusula-caddy-main
cd /tmp/pusula-caddy-main
go mod init pusula.local/caddy-build
go mod edit -require=github.com/caddyserver/caddy/v2@v2.11.9
go mod download github.com/caddyserver/caddy/v2@v2.11.9
go mod verify
upstream="$(go env GOMODCACHE)/github.com/caddyserver/caddy/v2@v2.11.9/cmd/caddy/main.go"
test -s "$upstream"
cp "$upstream" main.go
stage=module-graph-resolution
# Apply only the reviewed version pins. x/tools and x/mod are graph-only requirements of x/text.
while read -r module previous target; do
    go mod edit -require="$module@$target"
done < /tmp/caddy_go_upgrade.tsv
go mod edit -require=golang.org/x/tools@v0.52.0 -require=golang.org/x/mod@v0.42.0
go mod tidy
stage=module-pin-verification
while read -r module previous target; do
    test "$(go list -m -f '{{.Version}}' "$module")" = "$target" || { echo "Resolved pin mismatch: $module@$target" >&2; exit 1; }
done < /tmp/caddy_go_upgrade.tsv
test "$(go list -m -f '{{.Version}}' golang.org/x/tools)" = v0.52.0
test "$(go list -m -f '{{.Version}}' golang.org/x/mod)" = v0.42.0
go mod verify
go list -m all > /out/evidence/wrapper-module-graph.txt
cp /tmp/caddy_go_upgrade.tsv /out/evidence/upgrade-policy.txt
# No implicit module changes during compilation.
cp go.mod /out/evidence/wrapper-go-mod.txt
cp go.sum /out/evidence/wrapper-go-sum.txt
stage=compile
# Match upstream v2.11.9 .goreleaser.yml builds.tags (not optional database drivers).
go build -mod=readonly -tags=nobadger,nomysql,nopgx -trimpath -ldflags='-s -w' -o /out/caddy .
stage=rebuilt-binary-inventory
go version -m /out/caddy > /out/evidence/rebuilt-buildinfo.txt
/out/caddy list-modules > /out/evidence/rebuilt-modules.txt
/out/caddy version > /out/evidence/rebuilt-version.txt
# BEGIN BINARY ACCEPTANCE
stage=compiler-and-caddy-version
# The wrapper is the main module; upstream Caddy must be a unique, authenticated dependency.
awk 'NR==1 { compiler=($NF=="go1.27.5") } $1=="dep" && $2=="github.com/caddyserver/caddy/v2" { n++; if ($3=="v2.11.9" && $4 ~ /^h1:.+/) ok++ } END {exit !(compiler && n==1 && ok==1)}' /out/evidence/rebuilt-buildinfo.txt || { echo 'Compiler or Caddy dependency buildinfo mismatch' >&2; exit 1; }
grep -E '^v2\.11\.9([[:space:]]|$)' /out/evidence/rebuilt-version.txt || { echo 'Caddy CLI version mismatch:' >&2; cat /out/evidence/rebuilt-version.txt >&2; exit 1; }
stage=caddy-source-equality
for kind in original rebuilt; do
    awk '$1=="dep" && $2=="github.com/caddyserver/caddy/v2" { n++; if ($3=="v2.11.9" && $4 ~ /^h1:.+/) {ok++; print $2, $3, $4} } END {exit !(n==1 && ok==1)}' "/out/evidence/$kind-buildinfo.txt" > "/tmp/$kind-caddy-source.txt" || { echo "Invalid Caddy source evidence: $kind" >&2; exit 1; }
done
cmp /tmp/original-caddy-source.txt /tmp/rebuilt-caddy-source.txt || { echo "Caddy source checksum drift" >&2; exit 1; }
stage=module-replacement-check
if grep -Eq '^[[:space:]]*=>' /out/evidence/original-buildinfo.txt /out/evidence/rebuilt-buildinfo.txt; then echo 'Module replacement requires separate review' >&2; exit 1; fi
stage=dependency-inventory
for kind in original rebuilt; do
    awk '$1=="dep" && $2!="github.com/caddyserver/caddy/v2" {print $2, $3, $4}' "/out/evidence/$kind-buildinfo.txt" > "/tmp/$kind-deps.unsorted"
    test -s "/tmp/$kind-deps.unsorted"
    LC_ALL=C sort "/tmp/$kind-deps.unsorted" > "/out/evidence/$kind-dependencies.txt"
    LC_ALL=C sort "/out/evidence/$kind-modules.txt" > "/tmp/$kind-modules.sorted"
    test -s "/tmp/$kind-modules.sorted"
done
stage=dependency-upgrade-policy
awk -f /tmp/verify_caddy_go_upgrade.awk /tmp/caddy_go_upgrade.tsv /out/evidence/original-dependencies.txt /out/evidence/rebuilt-dependencies.txt /out/evidence/wrapper-go-sum.txt > /out/evidence/upgrade-verification.txt || { diff -u /out/evidence/original-dependencies.txt /out/evidence/rebuilt-dependencies.txt >&2 || :; exit 1; }
cat /out/evidence/upgrade-verification.txt
stage=module-registry-equality
cmp /tmp/original-modules.sorted /tmp/rebuilt-modules.sorted || { echo 'Caddy module registry drift' >&2; diff -u /tmp/original-modules.sorted /tmp/rebuilt-modules.sorted >&2 || :; exit 1; }
stage=binary-hash
sha256sum /out/caddy | awk '{print $1}' > /out/evidence/rebuilt-binary.sha256
echo 'Caddy binary acceptance: PASS'
# END BINARY ACCEPTANCE
# Final image receives only executable and evidence, not compiler/caches.
