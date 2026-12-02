"""One-off: push this project's local .env secrets to the CF app 'mro-ai'
via `cf set-env`, without ever printing them. Run once after `cf push
--no-start`, before `cf start`."""
import shutil
import subprocess
import sys
from pathlib import Path

CF = shutil.which("cf") or shutil.which("cf8")
if not CF:
    sys.exit("cf CLI not found on PATH - install it first (see README).")

ENV_FILE = Path(__file__).resolve().parent / ".env"
APP = "mro-ai"

VARS_TO_SET = [
    "SECRET_KEY",
    "HANA_HOST",
    "HANA_PORT",
    "HANA_USER",
    "HANA_PASSWORD",
    "HANA_SCHEMA",
    "HANA_ENCRYPT",
    "HF_TOKEN",
]

env = {}
for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, _, value = line.partition("=")
    key = key.strip()
    value = value.strip()
    if value.startswith('"') and value.endswith('"') and len(value) >= 2:
        value = value[1:-1]
    env[key] = value

for key in VARS_TO_SET:
    value = env.get(key, "")
    if not value:
        print(f"SKIP {key} (empty in .env)")
        continue
    result = subprocess.run(
        [CF, "set-env", APP, key, value], capture_output=True, text=True
    )
    status = "OK" if result.returncode == 0 else f"FAILED ({result.returncode})"
    print(f"{key}: {status}")
    if result.returncode != 0:
        print("  ", result.stdout.strip().splitlines()[-1] if result.stdout else "")
        print("  ", result.stderr.strip().splitlines()[-1] if result.stderr else "")

print("\nDone. Run `cf start mro-ai` next.")
