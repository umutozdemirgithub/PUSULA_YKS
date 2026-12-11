# S002-T08-RC05 — Multi-platform dependency candidates

Base: RC04 QA-HF02 SHA-256 `a01234a7cfc19e44fd5670a19daae8569608c227a8320f1669f5a3d3b0ecb516` (226 manifest files; Windows QA 35/35 combined, not a new execution). Existing Windows lock pairs, application sources and schema 10015 are unchanged. No Linux/Docker/Flutter locks are shipped until real target resolution and review.

## Exact candidate scopes
- Linux Ubuntu 24.04 x86_64 CPython 3.13.17: `dev`, `qa`.
- Linux amd64 in the exact digest from backend/Dockerfile, CPython 3.12: `runtime`, `runtime-push`.
- Flutter 3.47.9 on Ubuntu x86_64: `pubspec.lock` candidate, enforced without change. SDK revision is recorded; Gradle, CocoaPods, Android/iOS builds are outside this gate.

The manual workflow `.github/workflows/lock-candidates.yml` performs actual generation, check, hash-locked installation and installed set verification in separate temporary environments for Python. It never replaces existing locks, reruns accepted Windows profiles or commits anything. Flutter candidate generation and enforcement are recorded. The workflow uses read-only repository permissions. Each job uploads separately named evidence (including failure logs when created). Docker pull and image inspect logs are separately included. Upload the five artifacts, including any failures, for independent review. `PASS_CANDIDATE` is not S002 or production acceptance.

## Repository layout
Extract the **contents of Kaynak Kodlar** to the root of a new, private Git repository (not the outer ZIP folder). Preserve raw bytes; `.gitattributes` disables text normalization, because source manifests hash exact bytes. Verify source before committing. Never add existing real databases, secrets, credentials or generated build files. Use your own authorized repository; no remote repository was created or modified here.

After the initial push, open Actions → **Pusula S002-T08 lock candidates (not acceptance)** → Run workflow on the default branch. The pre-existing source-quality workflow can fail while lock files are missing; that is correct fail-closed behavior and does not affect prior Windows evidence. Do not bypass it, merge missing locks, or lower dependency versions to obtain a green status. Candidate job success is separate from full quality CI.

Download artifacts `t08-linux-dev`, `t08-linux-qa`, `t08-docker-runtime`, `t08-docker-runtime-push`, `t08-flutter`; submit them as ZIPs plus the run URL. Evidence includes source-manifest hash, target, job commit/run identifiers, lock hashes and logs. The Docker artifact includes image inspection outside its per-profile evidence directory. No real student data is needed.

## Targeted QA changes
`compose_local_acceptance.sh` previously expected obsolete `1.17.0` from `/api/ready`, now expects actual release 10.0.1. Docker execution remains open. No runtime behavior changed. Existing Windows source QA is inherited, not rerun for RC05. Actual runner availability and candidate resolution still require execution; no unverified lock files generated. S002 and production gates remain NO-GO.
