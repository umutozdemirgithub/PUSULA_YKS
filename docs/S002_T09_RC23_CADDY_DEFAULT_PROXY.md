# S002-T09 RC23 — Locked Caddy default proxy

RC22 Linux amd64 exact binary `a480f722a09eede7c5d1800b783318f6ba3185f1f87ef79e2583c72b0ba4d15c` passed real Compose/TLS/backup and Trivy (32 Alpine, 149 Go records, zero findings). RC23 promotes that exact stage in source, not to a deployed environment. Production Compose explicitly selects linux/amd64 and caddy-jose-runtime; the final Dockerfile stage is also the locked runtime. Historical caddy-builder and caddy-runtime remain for audit reproduction, not a fallback. ARM64 is not accepted; it requires a separately verified native lock/binary. Do not select historical targets for deployment.

The native job builds the actual default Compose proxy, runs synthetic local acceptance with no candidate override, verifies exact running image and binary, then scans the same image and checks all Alpine/Go inventory, exact buildinfo, modules and capability. Any finding in Caddy blocks the Caddy evidence gate, with raw artifact retained. Existing calendar fix, application code, RC21 six lock files and previous application locks are unchanged.

No production deployment, public ACME certificate issuance, S002 closure or residual risk acceptance is implied. Smallstep Certificates is still a pinned upstream merge pseudo-version; future release migration requires fresh review. Historical RC19/RC21 risk workflows remain explicit historical audits.
