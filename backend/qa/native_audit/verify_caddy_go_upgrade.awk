# Inputs: exact compiled upgrade policy, original binary inventory, rebuilt inventory, verified go.sum.
# No unlisted additions, removals, version changes or checksum changes are accepted.
function fail(msg) { print "Caddy dependency policy: " msg > "/dev/stderr"; bad=1 }
function validhash(s) { return length(s)==47 && s ~ /^h1:[A-Za-z0-9+\/]+=$/ }
FILENAME==ARGV[1] {
    if (NF!=3 || $1 in target || $2==$3 || $2 !~ /^v[0-9]/ || $3 !~ /^v[0-9]/) fail("invalid policy record: " $0)
    else { prior[$1]=$2; target[$1]=$3; np++ }
    next
}
FILENAME==ARGV[2] {
    if (NF!=3 || $1 in orig || !validhash($3)) fail("invalid original record: " $0)
    else { orig[$1]=$2 " " $3; ov[$1]=$2; no++ }
    next
}
FILENAME==ARGV[3] {
    if (NF!=3 || $1 in rebuilt || !validhash($3)) fail("invalid rebuilt record: " $0)
    else { rebuilt[$1]=$2 " " $3; rv[$1]=$2; rh[$1]=$3; nr++ }
    next
}
FILENAME==ARGV[4] {
    if ($1 in target && $2==target[$1]) {
        if (NF!=3 || !validhash($3) || $1 in sums) fail("invalid target checksum: " $0)
        else sums[$1]=$3
    }
    next
}
END {
    if (np!=14 || no==0 || no!=nr) fail("policy or inventory count mismatch")
    for (p in target) {
        if (!(p in orig) || ov[p]!=prior[p]) fail("original pin mismatch: " p)
        if (!(p in rebuilt) || rv[p]!=target[p]) fail("target pin mismatch: " p)
        if (!(p in sums) || rh[p]!=sums[p]) fail("target checksum mismatch: " p)
    }
    for (p in orig) {
        if (!(p in rebuilt)) fail("missing dependency: " p)
        else if (!(p in target) && orig[p]!=rebuilt[p]) fail("unexpected version or checksum change: " p)
    }
    for (p in rebuilt) if (!(p in orig)) fail("unexpected additional dependency: " p)
    if (bad) exit 1
    print "Caddy dependency policy PASS: " np " exact upgrades; " no-np " unchanged; no additions/removals"
}
