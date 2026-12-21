"""Writes calendar.md, the calendar guidance of the coordinator, into the
guidance volume of the household agent pod (tnwks-coe effort 0014, task
3.2). The init container calendar-guidance runs it after prepare; the Agent
Guidance plugin then adds the file to each prompt of the agents it lists
(plugins.entries.agent-guidance of openclaw.json).

It reads the family calendar ID from the file FAMILY_CALENDAR_ID of the
optional Secret volume /calendar-id (calendar-mcp-calendar-id, the SOPS Secret
of the calendar proxy, made by the owner) and writes calendar.md (in git with
a placeholder) with the ID in its place. The checks are those of
calendar-mcp/app/config/render.py: an ID is refused when the Secret is not
there or is empty, holds the placeholder, or is not of the form of a Google
calendar ID (a local part, @ and a domain; no quote, no space and no new line,
so no value can add text to the prompt).

Fail safe: the plugin needs each file that it lists, and the household agent
pod must start without the calendar. So on a refusal it writes
calendar-unset.md (no ID: the coordinator is told the calendar is not set up)
as calendar.md, and exits 0. It logs one line either way, never the ID:

    calendar-render result=rendered reason=none
    calendar-render result=refused reason=<missing|empty|placeholder|invalid|template>
"""

import os
import re

PLACEHOLDER = "__FAMILY_CALENDAR_ID__"
SECRET = "/calendar-id/FAMILY_CALENDAR_ID"
TEMPLATE = "/guidance-src/calendar.md"
UNSET = "/guidance-src/calendar-unset.md"
TARGET = "/guidance/calendar.md"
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


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(text):
    # A new file, then a rename: the plugin takes a regular file with one
    # link, and a file of an earlier start in the volume has mode 0400.
    new = TARGET + ".new"
    try:
        os.unlink(new)
    except FileNotFoundError:
        pass
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(new, TARGET)


def main():
    value, reason = calendar_id()
    template = read(TEMPLATE)
    if value is not None and template.count(PLACEHOLDER) != 1:
        value, reason = None, "template"
    if value is None:
        write(read(UNSET))
        print(f"calendar-render result=refused reason={reason}", flush=True)
        return
    write(template.replace(PLACEHOLDER, value))
    print("calendar-render result=rendered reason=none", flush=True)


main()
