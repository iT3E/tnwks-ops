"""Writes /data/options.json, the settings of Puppet, with the token of the
Home Assistant user agent-household. The init container of puppet runs it, as
hass-proxy/app/config/render.py does for the proxy: it reads the token from
HASS_TOKEN (the Secret hass-proxy-token) and writes the file with mode 0400
into the volume in memory. Puppet runs as the same user, so it can read it.

A token of Home Assistant is a JWT: three parts of base64url. Anything else
stops the pod here. Nothing of the token is printed.
"""

import json
import os
import re
import sys

JWT = re.compile(r"\A[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\Z")
OPTIONS = "/data/options.json"

token = os.environ.get("HASS_TOKEN", "").strip()
if not JWT.match(token):
    sys.exit("HASS_TOKEN is not a token of Home Assistant (three base64url parts)")
options = {
    "access_token": token,
    "home_assistant_url": os.environ["HASS_URL"],
    # The browser stops 30 seconds after the last screenshot.
    "keep_browser_open": False,
}
# A restart of the init container finds the file of the first run, mode 0400.
if os.path.exists(OPTIONS):
    os.unlink(OPTIONS)
fd = os.open(OPTIONS, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
with os.fdopen(fd, "w") as f:
    json.dump(options, f)
print("puppet: options written", flush=True)
