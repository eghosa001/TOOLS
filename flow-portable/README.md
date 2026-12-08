# Portable Google Flow worker migration

Status: Higgsfield browser readiness passed (8 GiB, Chromium/Playwright 1.63.0, HTTP 200, Google Flow title). No authenticated session or generation has been tested. Daytona readiness is not executed; account access and a compatible snapshot are required.

## Readiness
Run `NODE_PATH="$(npm root -g)" node runtime-check.cjs` in a sandbox with Node, Playwright and Chromium installed. The probe uses a temporary unauthenticated profile and removes it afterwards.

For Daytona, install `daytona[v0-sdk]>=2,<3` in a secure controller, configure DAYTONA_API_KEY outside the repository, then run `python daytona_probe.py --snapshot YOUR_SNAPSHOT --run`. This is an opt-in ephemeral test with a five-minute auto-stop and deletion in finally; never use this probe to host a persistent authenticated session.

## Production migration gates
1. Obtain existing Oracle worker source through its authorized deployment interface. Current chat-control service only exposes generation, status, account selection, download and upload functions, not source export.
2. Extract provider-independent browser/Drive workflow, keep account profiles outside Git and logs. Use a dedicated user-authorized session per provider and account. Encrypt backups in approved private storage; portability is not assumed. Google may require reauthentication.
3. Use Higgsfield first for compatible short jobs, Daytona only when needed. Higgsfield workspace retention is limited and detached work is bounded to 15 minutes; do not rely on it as durable storage. Never launch the same account/job concurrently on two providers. Maintain durable job state with unique IDs, leases, and verified Drive file IDs.
4. Test each provider with a signed-in session, stop/restart, and a single generation/download/upload. Verify Drive before removing any temporary video.
5. Keep Oracle intact until the above tests pass. No background generation, new account creation, or provider spending is enabled by this branch.

No keys, cookies, passwords, or session profiles should be committed.
