# S002-T09 Caddy Go HF03 (RC17)

RC16 runs 48862165896 and 48862165429 stopped at dependency-equality after compiling Caddy v2.11.9 with Go 1.27.5. The new binary included database drivers excluded from the official release. Upstream v2.11.9 `.goreleaser.yml` (https://github.com/caddyserver/caddy/blob/v2.11.9/.goreleaser.yml) explicitly specifies `nobadger`, `nomysql`, `nopgx`. Use those exact tags. No dependency version or checksum exceptions are allowed. The upstream entrypoint and source checksum equality, compiler archive pins, module registry equality and OS pins remain strict.

The official Docker template uses a permitted-only bind-service capability (`setcap cap_net_bind_service=+p`). Preserve either observed permitted-only or effective+permitted bind-service capability exactly; reject every other nonempty capability. Collect final runtime capability evidence.

Real Linux Docker/Go build and Trivy rescan remain open remote gates. Local tests are source/shell simulations, not real compiler or kernel capability verification. No production acceptance.
