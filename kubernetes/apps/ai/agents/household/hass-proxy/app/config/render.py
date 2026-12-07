"""Writes the config of the Home Assistant proxy with its token (effort
0013, Design Doc 4.1.5). The init container of hass-proxy runs it: it reads
the token from HASS_TOKEN (the Secret hass-proxy-token) and the config with
the placeholder from the ConfigMap, and writes the config with the token into
the volume in memory that agentgateway reads, with mode 0400.

A token of Home Assistant is a JWT: three parts of base64url. Anything else
stops the pod here, so no token can change the YAML around it.
"""

import os
import re
import sys

PLACEHOLDER = "__HASS_TOKEN__"
JWT = re.compile(r"\A[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\Z")

token = os.environ.get("HASS_TOKEN", "").strip()
if not JWT.match(token):
    sys.exit("HASS_TOKEN is not a token of Home Assistant (three base64url parts)")
with open("/template/config.yaml") as f:
    text = f.read()
# One placeholder for each route: the proxy serves household-hass and the
# ask route household-hass-ask (effort 0013 WS4), each with its backend.
routes = text.count("\n  - name: ")
if routes < 1 or text.count(PLACEHOLDER) != routes:
    sys.exit(f"want one {PLACEHOLDER} for each of the {routes} routes, found {text.count(PLACEHOLDER)}")
fd = os.open("/config/config.yaml", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o400)
with os.fdopen(fd, "w") as f:
    f.write(text.replace(PLACEHOLDER, token))
print("hass-proxy: config written", flush=True)
