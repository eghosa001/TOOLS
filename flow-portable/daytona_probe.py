"""Opt-in Daytona smoke test. Creates no sandbox unless explicitly invoked."""
import argparse
import base64
import os
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True, help="Existing Node/Playwright/Chromium snapshot")
    parser.add_argument("--run", action="store_true", help="Authorize a short, billable sandbox probe")
    args = parser.parse_args()
    if not args.run:
        parser.error("Use --run only when ready to spend compute credits.")
    if not os.getenv("DAYTONA_API_KEY"):
        parser.error("Configure DAYTONA_API_KEY securely in the controller environment.")
    from daytona import Daytona
    from daytona.v0 import CreateSandboxFromSnapshotParams
    client = Daytona()
    code = base64.b64encode(Path(__file__).with_name("runtime-check.cjs").read_bytes()).decode()
    sandbox = client.v0.create(CreateSandboxFromSnapshotParams(
        snapshot=args.snapshot, ephemeral=True, auto_stop_interval=5
    ))
    try:
        command = (
            "set -eu; d=$(mktemp -d); trap 'rm -rf \"$d\"' EXIT; "
            f"printf %s '{code}' | base64 -d > \"$d/runtime-check.cjs\"; "
            'NODE_PATH="$(npm root -g)" node "$d/runtime-check.cjs"'
        )
        result = sandbox.process.exec(command, timeout=90)
        print(result.result)
        return int(result.exit_code)
    finally:
        client.v0.delete(sandbox)

if __name__ == "__main__":
    raise SystemExit(main())
