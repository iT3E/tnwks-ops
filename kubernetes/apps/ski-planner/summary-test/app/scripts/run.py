"""Measure four models for the summary of the ski planner, one time.

Runs in the image of the app. It waits until the gateway knows the key, checks
that the key lists the four names of MODELS and nothing else, and then runs the test
set of the app (docs/summary.md in tnwks-ski-planner) for each model in turn: the
three local ones share one GPU. The last one is Claude Sonnet on the model bridge.
The cases are made up, so no data of a person goes to it or into the log.

The last line has one word for each model: passed, not-passed (measured),
limit-reached (the plan refused, so it was not measured) or did-not-run. Exit code
0 means that no model has did-not-run. Read the log.

With RUN_DAY set, a run on any other day (UTC) asks nothing.
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

# The hosted name is here only while the app has one user. Take it out here and off
# the key (DECLARED in ensure_keys.py) before a second person uses the app.
MODELS = ("gemma3:12b", "qwen3:8b", "llama3.1:8b", "claude-sonnet-bridge-infra")
WAIT_S = 5 * 60
STEP_S = 30
OUT = Path("/tmp/readings")
# The exit codes of ski_planner.summary_eval. All else, 2 (wrong settings) too, is
# a test that did not run.
WORDS = {0: "passed", 1: "not-passed", 3: "limit-reached"}


def today() -> str:
    return datetime.now(UTC).date().isoformat()


def names_of_the_key(url: str, key: str) -> set[str]:
    request = urllib.request.Request(url.rstrip("/") + "/v1/models", headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(request, timeout=20) as answer:
        return {row["id"] for row in json.load(answer)["data"]}


def wait_for_the_key(url: str, key: str, clock=time.monotonic, sleep=time.sleep) -> set[str] | None:
    """The gateway makes the key after its own restart, so a refusal is normal at first."""
    end = clock() + WAIT_S
    while True:
        try:
            return names_of_the_key(url, key)
        except urllib.error.HTTPError as e:
            why = f"http_{e.code}"
        except (OSError, ValueError, LookupError, TypeError) as e:
            why = type(e).__name__  # its text can hold the address
        if clock() >= end:
            print(f"summary-test result=failed reason=no-key last={why}", flush=True)
            return None
        print(f"summary-test waiting last={why}", flush=True)
        sleep(STEP_S)


def main() -> int:
    day = os.environ.get("RUN_DAY", "")
    if day and day != today():
        print("summary-test result=failed reason=other-day", flush=True)
        return 1
    names = wait_for_the_key(os.environ["SUMMARY_MODEL_URL"], os.environ["SUMMARY_MODEL_KEY"])
    if names is None:
        return 1
    if names != set(MODELS):
        # Never the names: any other list means a wrong key, so nothing is asked.
        print(f"summary-test result=failed reason=other-models count={len(names)}", flush=True)
        return 1
    codes = {}
    for model in MODELS:
        print(f"=== {model}", flush=True)
        folder = OUT / model.replace(":", "-")
        command = [sys.executable, "-m", "ski_planner.summary_eval", "--blind", str(folder)]
        codes[model] = subprocess.run(command, env={**os.environ, "SUMMARY_MODEL": model}, check=False).returncode
    # The readings first and the keys last, so a reader can stop before the keys.
    for name in ("readings.md", "key.json"):
        for model in MODELS:
            path = OUT / model.replace(":", "-") / name
            if path.is_file():
                print(f"=== {name} of {model}\n{path.read_text(encoding='utf-8')}", flush=True)
    print("summary-test result=" + " ".join(f"{m}={WORDS.get(c, 'did-not-run')}" for m, c in codes.items()))
    # A reached limit is a known end, so it raises no alert. Nothing tries again.
    return 0 if set(codes.values()) <= set(WORDS) else 1


if __name__ == "__main__":
    sys.exit(main())
