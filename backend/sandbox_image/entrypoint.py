"""Wait for the API to finish uploading a private workspace volume, then run tests."""
from __future__ import annotations

import os
import sys
import time

READY_FILE = "/workspace/.devpilot-ready"
DEADLINE_SECONDS = 20

deadline = time.monotonic() + DEADLINE_SECONDS
while time.monotonic() < deadline:
    if os.path.isfile(READY_FILE):
        os.execv(sys.executable, [sys.executable, "/opt/devpilot/run_tests.py"])
    time.sleep(0.1)

print("Sandbox workspace upload timed out.", file=sys.stderr)
raise SystemExit(75)
