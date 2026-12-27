"""Writes the policies of ../app/workspace-share.yaml and
../app/household-share.yaml as JSON for run.sh.

The tests run in a plain Python image with no YAML parser, so
this runs first, in the Python of the repository.
"""

import json
import sys
from pathlib import Path

import yaml

APP = Path(__file__).resolve().parents[1] / "app"


def main(out: Path) -> None:
    policies = [d for d in yaml.safe_load_all((APP / "workspace-share.yaml").read_text()) if d]
    (out / "policies.json").write_text(json.dumps(policies))
    household = [d for d in yaml.safe_load_all((APP / "household-share.yaml").read_text()) if d]
    (out / "household.json").write_text(json.dumps(household))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
