"""Writes the agentgateway config with the family calendar ID (tnwks-coe
effort 0014, Design Doc 4.1.1, G-1). The init containers of calendar-mcp
(agents-household) and of mcp-gateway (ai) run it, as hass-proxy runs its
own render.py: it reads the ID from FAMILY_CALENDAR_ID (a SOPS Secret of the
namespace, made by the owner) and the config with the placeholder from the
ConfigMap, and writes the config with the ID into the volume in memory that
agentgateway reads, with mode 0400. Git holds the placeholder only.

The ID goes into a string of a CEL rule. A value that is not of the form of
a Google calendar ID (a local part, @ and a domain; no quote, no space)
stops the pod here, so no value can change the rule around it. It never
prints the ID. The two copies of this file are the same
(test_calendar_mcp.py).
"""

import os
import re
import sys

PLACEHOLDER = "__FAMILY_CALENDAR_ID__"
CALENDAR_ID = re.compile(r"\A[A-Za-z0-9._%+#-]{1,128}@[A-Za-z0-9.-]{1,128}\.[A-Za-z]{2,63}\Z")

calendar_id = os.environ.get("FAMILY_CALENDAR_ID", "").strip()
if not CALENDAR_ID.match(calendar_id):
    sys.exit("FAMILY_CALENDAR_ID is not a Google calendar ID (a local part, @ and a domain)")
with open("/template/config.yaml") as f:
    text = f.read()
found = text.count(PLACEHOLDER)
if found < 1:
    sys.exit(f"want {PLACEHOLDER} in the rules of the config, found none")
# A new file, then a rename: a file of an earlier start in the volume has
# mode 0400 and cannot be opened for writing.
target = "/config/config.yaml"
new = target + ".new"
try:
    os.unlink(new)
except FileNotFoundError:
    pass
fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
with os.fdopen(fd, "w") as f:
    f.write(text.replace(PLACEHOLDER, calendar_id))
os.replace(new, target)
print(f"config written: the family calendar ID in {found} rules", flush=True)
