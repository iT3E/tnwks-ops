"""The browser opens the one site inside over plain http (docs/apps/browserless.md,
"The one site inside").

Chromium turns an http address into https by itself. The ski planner has no
https on this way: the fetch proxy refuses CONNECT to a private name, and
Chromium then blocks the page. The policy HttpAllowlist takes one name out of
that, from a file in the policy folder of the browser.

- The file names the ski planner only, the one name that the fetch proxy of
  infra lets through, and it holds no other policy.
- The release mounts it in the folder that this browser reads.
- The lab starts the image of the pod by the command of the pod and opens a
  session with the launch of infra. A small proxy in the container notes what
  the browser asks for. The container has no network.
"""

import json
import subprocess
import urllib.parse
import warnings

import pytest
import yaml
from infra_native_browser_lab import APP, PROXY, config, kustomize
from test_hand_written_rules import docker, scratch

SITE = "ski.internal.tnwks.us"
# Another name inside, not in the policy: the browser still asks for https.
OTHER = "other.internal.tnwks.us"
# The folder of Chrome for Testing, the build that the image installs
# (Chromium: components/policy/core/common/policy_paths.cc). A plain Chromium
# reads /etc/chromium/policies: the lab fails if an update changes the build.
FOLDER = "/etc/opt/chrome_for_testing/policies/managed"
MAP = "browserless-site2-policy"
ENVOY = APP.parents[2] / "agents/infra/fetch-proxy/app/envoy.yaml"

CLIENT = r"""
import http from 'node:http';
import puppeteer from 'puppeteer-core';

const asked = [];
const proxy = http.createServer((req, res) => {
  asked.push(req.method + ' ' + req.url);
  res.writeHead(200, { 'content-type': 'text/html' });
  res.end('<title>lab page</title>');
});
proxy.on('connect', (req, socket) => {
  asked.push('CONNECT ' + req.url);
  socket.on('error', () => {});
  socket.end('HTTP/1.1 503 Service Unavailable\r\ncontent-length: 0\r\n\r\n');
});
await new Promise((done) => proxy.listen(8080, '127.0.0.1', done));

const wait = (ms) => new Promise((done) => setTimeout(done, ms));
let browser;
for (let i = 0; !browser; i++) {
  try {
    browser = await puppeteer.connect({
      browserWSEndpoint: process.env.LAB_ENDPOINT, defaultViewport: null });
  } catch (e) {
    if (i >= 60) throw e;
    await wait(1000);
  }
}
const out = { version: await browser.version(), pages: {} };
for (const name of process.env.LAB_NAMES.split(',')) {
  const page = await browser.newPage();
  const seen = { title: null, error: null };
  try {
    await page.goto('http://' + name + '/next/', { timeout: 30000 });
    seen.title = await page.title();
  } catch (e) {
    seen.error = String(e.message);
  }
  seen.asked = asked.filter((a) => a.includes(name));
  out.pages[name] = seen;
}
console.log('LAB-RESULT ' + JSON.stringify(out));
process.exit(0);
"""


def rendered() -> dict[str, dict]:
    result = subprocess.run([*kustomize(), str(APP)], capture_output=True, text=True,
                            timeout=120, check=False)
    assert result.returncode == 0, result.stderr[-4000:]
    return {d["kind"]: d for d in yaml.safe_load_all(result.stdout)
            if d and d["kind"] in ("ConfigMap", "HelmRelease")}


def values() -> dict:
    return rendered()["HelmRelease"]["spec"]["values"]


def test_the_policy_names_the_ski_planner_only():
    policy = rendered()["ConfigMap"]
    assert policy["metadata"]["name"] == MAP
    (text,) = policy["data"].values()
    assert json.loads(text) == {"HttpAllowlist": [SITE]}
    # The same name in the two other parts of the way.
    assert SITE in config()["browser"]["ssrfPolicy"]["allowedHostnames"]
    assert f"exact: {SITE}\n" in ENVOY.read_text()


def test_the_release_mounts_the_policy_in_the_folder_of_the_browser():
    (name,) = rendered()["ConfigMap"]["data"]
    assert name.endswith(".json")  # Chromium reads each file of the folder
    assert values()["persistence"]["policy"] == {
        "type": "configMap", "name": MAP,
        "advancedMounts": {"browserless-site2": {"app": [
            {"path": FOLDER, "readOnly": True}]}},
    }


def browse(with_policy: bool) -> dict:
    """What the browser of the pod asks its proxy for, for each name."""
    app = values()["controllers"]["browserless-site2"]["containers"]["app"]
    launch = urllib.parse.urlsplit(config()["browser"]["profiles"]["cluster"]["cdpUrl"])
    query = launch.query.replace("${BROWSERLESS_TOKEN}", "lab")
    assert "$" not in query
    tmp = scratch()
    (tmp / "client.mjs").write_text(CLIENT)
    assert app["command"][:2] == ["sh", "-c"]
    (tmp / "start.sh").write_text(app["command"][2])
    args = [docker(), "run", "--rm", "--quiet", "--network", "none", "--user", "999:999",
            "--tmpfs", "/tmp:mode=1777", "-v", f"{tmp}:/lab:ro",
            # The proxy of the launch options is the one of the lab.
            "--add-host", f"{urllib.parse.urlsplit(PROXY).hostname}:127.0.0.1",
            "-e", "TOKEN=lab", "-e", f"LAB_NAMES={SITE},{OTHER}",
            "-e", f"LAB_ENDPOINT=ws://127.0.0.1:3000{launch.path}?{query}"]
    for k, v in app["env"].items():
        if "$" not in str(v):  # Flux fills these in
            args += ["-e", f"{k}={v}"]
    if with_policy:
        folder = scratch()
        for name, text in rendered()["ConfigMap"]["data"].items():
            (folder / name).write_text(text)
            (folder / name).chmod(0o644)
        args += ["-v", f"{folder}:{FOLDER}:ro"]
    image = f"{app['image']['repository']}:{app['image']['tag']}"
    # The client reads its modules from the folder of the image.
    command = ("sh /lab/start.sh >/tmp/server.log 2>&1 & "
               "node --input-type=module - < /lab/client.mjs; code=$?; "
               "[ $code = 0 ] || tail -n 40 /tmp/server.log; exit $code")
    result = subprocess.run([*args, "--entrypoint", "sh", image, "-c", command],
                            capture_output=True, text=True, timeout=600, check=False)
    lines = [x for x in result.stdout.splitlines() if x.startswith("LAB-RESULT ")]
    assert result.returncode == 0 and lines, (result.stdout + result.stderr)[-6000:]
    warnings.warn(f"policy={with_policy} {lines[0]}", stacklevel=1)
    return json.loads(lines[0].removeprefix("LAB-RESULT "))["pages"]


@pytest.mark.parametrize("with_policy", [True, False])
def test_the_browser_asks_for_the_site_over_plain_http(with_policy):
    pages = browse(with_policy)
    site = pages[SITE]
    if with_policy:
        assert site["error"] is None, site
        assert site["title"] == "lab page"
        assert f"GET http://{SITE}/next/" in site["asked"]
        assert not [a for a in site["asked"] if a.startswith("CONNECT")], site
    else:
        # The fault that the policy repairs. If this fails, Chromium does not
        # change the address any more, and the policy can go.
        assert site["asked"][0] == f"CONNECT {SITE}:443", site
    # Each other name is as before: https first.
    assert pages[OTHER]["asked"][0] == f"CONNECT {OTHER}:443", pages[OTHER]
