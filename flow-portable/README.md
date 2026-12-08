> # CANONICAL FLOW + DAYTONA SETUP — USE THIS ONE
> 
> **The real Daytona connection is the Daytona MCP connection already attached to this ChatGPT project.** Do not substitute a disposable GitHub Actions sandbox, a Ninefold test, or a newly created worker for that connected instance.
>
> **Canonical repository path:** branch `flow-portable-sandbox`, directory `flow-portable/`.
> **Persistent worker name used by the helper workflow:** `flow-portable-worker`.
> **Do not run disposable Daytona commissioning tests for Google sign-in.** The misleading `ninefold-daytona-check.yml` and `ninefold-daytona-commission.yml` workflows have been removed from this branch and from `main`.
>
> GitHub workflows in this branch are helper/maintenance scripts; they are **not** the Daytona MCP connection itself. Always operate the existing connected Daytona instance first and verify its exact worker identity before making changes.
>
> ---
>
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

## Fast recovery design (target under five minutes, not yet certified)

- GitHub is the permanent source of the bootstrap and readiness scripts. A fresh Higgsfield workspace does not need to be configured manually: stage these two files and run `bash bootstrap.sh`.
- Daytona uses a single dedicated private worker named `flow-portable-worker`, not a new sandbox for every job. The provisioning workflow verifies a stop/start cycle with a non-sensitive marker and stops the worker afterwards. It never deletes the worker or logs credentials. Stopped disk can incur storage charges.
- A successful filesystem test does not establish Google session persistence. Sign in through a private, authorized browser interface and verify the session after restarting the same worker.
- Higgsfield's workspace expires. Do not keep the only copy of a Google session or pending job state there. A cross-provider restore needs an approved private encrypted storage destination, separate key management, and a real Google session restore test. Do not upload browser profiles to GitHub or public artifacts.
- The Daytona account check succeeded using the existing repository secret DAYTONA_API_KEY. No secret value was retrieved or printed.
- Existing Oracle worker stays unchanged until a real generation and verified Drive upload succeed on both alternatives.
