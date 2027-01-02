"""Run measure.py and then stay for some hours, so that its log stays too.

The cluster deletes a finished pod, and its log, within about 20 seconds
(docs/apps/ski-elevation.md). A stop from the cluster ends this at once.
"""

import signal
import subprocess
import sys

MEASURE = "/scripts/measure.py"
STAY_S = 3 * 3600


def main() -> int:
    code = subprocess.run([sys.executable, MEASURE], check=False).returncode
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    print(f"END measure.py ended with code {code}. The log stays for {STAY_S // 3600} hours.", flush=True)
    signal.sigtimedwait({signal.SIGTERM}, STAY_S)
    return code


if __name__ == "__main__":
    sys.exit(main())
