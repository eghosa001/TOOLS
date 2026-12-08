"""Interactive sign-in helper for an account owner's own Google Flow account."""
import argparse
import getpass
import json
import os
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("account", type=int, choices=range(20))
    args=parser.parse_args()
    os.umask(0o077)
    root=Path.home()/"flow-auth-export"
    root.mkdir(mode=0o700,exist_ok=True)
    output=root/f"account-{args.account}.json"
    if output.exists():
        raise SystemExit("Existing account state is present; move it to private storage before replacing it.")
    with sync_playwright() as p:
        executable=shutil.which("chromium") or shutil.which("google-chrome")
        browser=p.chromium.launch(headless=False, executable_path=executable,
                                  args=["--disable-dev-shm-usage"])
        try:
            context=browser.new_context()
            page=context.new_page()
            try:
                page.goto("https://flow.google.com/",wait_until="commit",timeout=8000)
            except PlaywrightTimeout:
                print("Navigation pending; continue in the browser or reload manually.")
            print("Sign in directly on the official Google page. Finish any Google verification normally.")
            print("When you can see the signed-in Flow workspace, return to this terminal.")
            if input("Type SAVE to retain your browser state (anything else cancels): ").strip() != "SAVE":
                return
            # Browser state must never be printed or committed.
            from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            import base64
            phrase=getpass.getpass("Choose a strong backup encryption passphrase: ")
            if len(phrase)<16 or phrase!=getpass.getpass("Confirm passphrase: "):
                raise SystemExit("Passphrase too short or mismatched; nothing saved.")
            salt=os.urandom(16); nonce=os.urandom(12)
            key=Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(phrase.encode())
            state=context.storage_state(indexed_db=True)
            encrypted=AESGCM(key).encrypt(nonce,json.dumps(state).encode(),f"flow-account-{args.account}".encode())
            record={"format":"flow-state-v1","account":args.account,"salt":base64.b64encode(salt).decode(),"nonce":base64.b64encode(nonce).decode(),"ciphertext":base64.b64encode(encrypted).decode()}
            with output.open("x") as f: json.dump(record,f)
            print("Encrypted account backup saved:",output)
            print("Keep the backup in private storage outside this station. Do not send the passphrase or state in chat.")
        finally:
            browser.close()
if __name__=="__main__":
    main()
