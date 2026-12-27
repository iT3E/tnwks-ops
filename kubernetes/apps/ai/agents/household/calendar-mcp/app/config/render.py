"""Writes the agentgateway config with the family calendar ID (tnwks-coe
effort 0014, Design Doc 4.1.1, G-1). The init containers render of
calendar-mcp (agents-household) and of mcp-gateway (ai) run it, as hass-proxy
runs its own render.py. Git holds a placeholder for the ID. This reads the ID
from the file FAMILY_CALENDAR_ID of the optional Secret volume /calendar-id
(a SOPS Secret of the namespace, made by the owner) and writes the config
into the volume in memory that agentgateway reads, with mode 0400.

An ID is refused when the Secret is not there or is empty, holds the
placeholder, or is not of the form of a Google calendar ID (a local part, @
and a domain; no quote and no space, so no value can change the CEL rule
around it). The second argument says what a refusal does:
- fail (the proxy): exit 1 and write nothing, so the proxy never runs with a
  rule that names no calendar; only the calendar is down (KubePodNotReady).
- keep (the gateway, shared, one replica): write the config with the
  placeholder and exit 0; G-1 then refuses each call of the calendar route
  and no other route changes. The probe of the household finds it
  (CalendarRenderFailed).
It logs one line either way, never the ID:

    calendar-render result=rendered reason=none
    calendar-render result=refused reason=<missing|empty|placeholder|invalid>

With an ID, the placeholder must be in the config as many times as the first
argument says (its count in git, test_calendar_mcp.py), else it stops the
pod: that config is not the one that git tested. The two copies of this file
are the same.
"""

import os
import re
import sys

PLACEHOLDER = "__FAMILY_CALENDAR_ID__"
SECRET = "/calendar-id/FAMILY_CALENDAR_ID"
TEMPLATE = "/template/config.yaml"
TARGET = "/config/config.yaml"
CALENDAR_ID = re.compile(r"\A[A-Za-z0-9._%+#-]{1,128}@[A-Za-z0-9.-]{1,128}\.[A-Za-z]{2,63}\Z")


def calendar_id():
    """The ID and "none", or None and the reason of the refusal."""
    try:
        with open(SECRET, encoding="utf-8") as f:
            value = f.read(4096).strip()
    except OSError:
        return None, "missing"
    except UnicodeDecodeError:
        return None, "invalid"
    if not value:
        return None, "empty"
    if PLACEHOLDER in value:
        return None, "placeholder"
    if not CALENDAR_ID.match(value):
        return None, "invalid"
    return value, "none"


def write(text):
    # A new file, then a rename: a file of an earlier start in the volume has
    # mode 0400 and can not be opened for writing.
    new = TARGET + ".new"
    try:
        os.unlink(new)
    except FileNotFoundError:
        pass
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(new, TARGET)


def main():
    expected = int(sys.argv[1])
    keep = {"keep": True, "fail": False}[sys.argv[2]]
    with open(TEMPLATE, encoding="utf-8") as f:
        text = f.read()
    value, reason = calendar_id()
    if value is None:
        if keep:
            write(text)
        print(f"calendar-render result=refused reason={reason}", flush=True)
        sys.exit(0 if keep else 1)
    found = text.count(PLACEHOLDER)
    if found != expected:
        sys.exit(f"calendar-render: want {expected} placeholders in the config, found {found}")
    write(text.replace(PLACEHOLDER, value))
    print("calendar-render result=rendered reason=none", flush=True)


main()
