#!/usr/bin/env python3
"""Renders the house dashboards as the home agent does (docs/apps/home-assistant.md,
"Dashboard screenshots"): Home Assistant, HA-MCP and Puppet of the pinned
images, with the environment, the user and the limits of their manifests, on a
Docker network with no way out, under the names of their Services.

    render_check.py <config folder> <image of Home Assistant> <output folder>

The config folder is the one that home-assistant.yaml fills with
prepare-config.sh and the mounts of infra. Home Assistant runs with the real
dashboards and cards, and with a component of this test that gives each camera
of a dashboard a picture in one color. It has none of the entities, so
the test shows that the pages, the cards and the camera pictures render, not
what they look like in the house.

Needs docker and yq. Prints no token.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[7]
HOUSEHOLD = ROOT / "kubernetes/apps/ai/agents/household"
HA_CONFIG = ROOT / "kubernetes/apps/home-automation/home-assistant/app/config"
HA_HOST = "home-assistant.home-automation.svc.cluster.local"
MCP_HOST = "ha-mcp.agents-household.svc.cluster.local"
NET = "screenshots"
CONTAINERS = ["shots-ha", "shots-mcp", "shots-puppet"]

COMPONENT = {
    "__init__.py": "",
    "manifest.json": json.dumps(
        {
            "domain": "ci_camera",
            "name": "CI camera",
            "version": "1.0.0",
            "documentation": "",
            "codeowners": [],
            "iot_class": "calculated",
            "requirements": [],
        }
    ),
    "camera.py": """from homeassistant.components.camera import Camera

PICTURE = (b'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360">'
           b'<rect width="640" height="360" fill="#ff00ff"/></svg>')


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    async_add_entities([Pink(e) for e in config["entities"].split()])


class Pink(Camera):
    _attr_should_poll = False

    def __init__(self, entity_id):
        super().__init__()
        self.entity_id = entity_id
        self.content_type = "image/svg+xml"

    async def async_camera_image(self, width=None, height=None):
        return PICTURE
""",
}

CONFIG = """
homeassistant:
  name: CI
  latitude: 0
  longitude: 0
  elevation: 0
  time_zone: America/Los_Angeles
  unit_system: us_customary
  country: US
  currency: USD
frontend:
history:
logbook:
recorder:
  db_url: sqlite:////tmp/ci.db
kitchen_lists:
camera:
  - platform: ci_camera
    entities: {cameras}
"""

# Runs in the image of Home Assistant: the first user (an administrator, as
# agent-household is), and a long-lived token, printed for this script only.
SETUP = r"""
import asyncio, json, os, secrets, sys
import aiohttp
URL = os.environ["HASS_URL"]
ID = URL + "/"
async def main():
    async with aiohttp.ClientSession() as s:
        for _ in range(120):
            try:
                async with s.get(URL + "/api/onboarding") as r:
                    if r.status == 200:
                        break
            except aiohttp.ClientError:
                pass
            await asyncio.sleep(2)
        else:
            sys.exit("Home Assistant does not answer")
        user = {"client_id": ID, "name": "ci", "username": "ci", "password": secrets.token_hex(16), "language": "en"}
        async with s.post(URL + "/api/onboarding/users", json=user) as r:
            code = (await r.json())["auth_code"]
        form = {"grant_type": "authorization_code", "code": code, "client_id": ID}
        async with s.post(URL + "/auth/token", data=form) as r:
            token = (await r.json())["access_token"]
        head = {"Authorization": "Bearer " + token}
        for step in ("core_config", "analytics", "integration"):
            body = {"client_id": ID, "redirect_uri": ID} if step == "integration" else {}
            async with s.post(URL + "/api/onboarding/" + step, json=body, headers=head) as r:
                if r.status != 200:
                    sys.exit(f"onboarding {step}: HTTP {r.status}")
        async with s.ws_connect(URL + "/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token})
            await ws.receive_json()
            await ws.send_json({"id": 1, "type": "auth/long_lived_access_token", "client_name": "ci", "lifespan": 1})
            print(json.dumps((await ws.receive_json())["result"]))
asyncio.run(main())
"""

# Runs there too: the calls of the agent, straight to HA-MCP, with no gateway
# between (test_hamcp_tools.py sends the calls of G-G through the gateway).
CALLS = r"""
import asyncio, base64, io, json, os, sys
import aiohttp
from PIL import Image
URL = os.environ["MCP_URL"]
def answer(text):
    for line in text.splitlines():
        if line.startswith("data:"):
            text = line[5:]
    return json.loads(text) if text.strip() else {}
async def main():
    head = {"Accept": "application/json, text/event-stream"}
    out = {}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=170)) as s:
        async def post(body):
            async with s.post(URL, json={"jsonrpc": "2.0", **body}, headers=head) as r:
                if "mcp-session-id" in r.headers:
                    head["mcp-session-id"] = r.headers["mcp-session-id"]
                if body.get("method") == "tools/call" and r.content_type != "text/event-stream":
                    # test_hamcp_tools.py sends a large picture through the
                    # gateway in this form: a JSON answer has a limit there.
                    sys.exit(f"HA-MCP answers a call with {r.content_type}, not with an event stream")
                return answer(await r.text())
        for _ in range(60):
            try:
                await post({"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18",
                            "capabilities": {}, "clientInfo": {"name": "ci", "version": "1"}}})
                break
            except aiohttp.ClientError:
                await asyncio.sleep(2)
        else:
            sys.exit("HA-MCP does not answer")
        await post({"method": "notifications/initialized"})
        for i, (name, (tool, arguments)) in enumerate(json.loads(sys.argv[1]).items()):
            got = await post({"id": i + 2, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})
            result = got.get("result") or {"isError": True, "content": [{"type": "text", "text": json.dumps(got)}]}
            row = {"error": bool(result.get("isError")),
                   "text": " ".join(c.get("text", "") for c in result["content"])[:600]}
            warnings = (result.get("structuredContent") or {}).get("warnings")
            if warnings:
                row["warnings"] = [str(w)[:200] for w in warnings]
            for c in result["content"]:
                if c["type"] == "image":
                    raw = base64.b64decode(c["data"])
                    open(f"/out/{name}.png", "wb").write(raw)
                    im = Image.open(io.BytesIO(raw)).convert("RGB")
                    n = im.width * im.height
                    pink = sum(k for k, (r, g, b) in im.getcolors(n) if r > 200 and g < 60 and b > 200)
                    row.update(size=list(im.size), bytes=len(raw), colors=len(im.getcolors(n)), pink=round(pink / n, 4))
            out[name] = row
    print(json.dumps(out))
asyncio.run(main())
"""

# The share of the pixels that differ between two pictures of one size.
DIFFER = r"""
import json, sys
from PIL import Image, ImageChops
out = {}
for a, b in json.loads(sys.argv[1]):
    x, y = (Image.open(f"/out/{n}.png").convert("RGB") for n in (a, b))
    d = ImageChops.difference(x, y).convert("L").point(lambda v: 255 if v > 24 else 0)
    out[a] = round(d.histogram()[255] / (d.width * d.height), 4)
print(json.dumps(out))
"""


def run(*args: str, **kwargs) -> str:
    env = {**os.environ, **kwargs.pop("env", {})}
    got = subprocess.run(
        args, check=False, stdout=subprocess.PIPE, text=True, env=env, timeout=600, **kwargs
    )
    if got.returncode:
        raise SystemExit(f"{args[0]} {args[1]} failed ({got.returncode}): {got.stdout[-1500:]}")
    return got.stdout


def docs(path: Path) -> list[dict]:
    return json.loads(run("yq", "ea", "-o=json", "[.]", str(path)))


def walls(uid: int, tmp: list[str], memory: str) -> list[str]:
    """The security context and the limit of a pod as options of docker."""
    out = [
        "--user",
        f"{uid}:{uid}",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--memory",
        memory.replace("Mi", "m").replace("Gi", "g"),
    ]
    for path in tmp:
        out += ["--tmpfs", f"{path}:uid={uid},gid={uid},mode=0700"]
    return out


def main() -> None:
    config, image, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    work = out / "config"
    shutil.copytree(config, work)
    dashboards = [work / "dashboards" / f"{n}.yaml" for n in ("house", "security")]
    cameras = sorted(
        set(re.findall(r"\bcamera\.[a-z0-9_]+", "".join(p.read_text() for p in dashboards)))
    )
    lovelace = re.search(
        r"(?ms)^lovelace:\n.*?(?=^\S)", (HA_CONFIG / "configuration.yaml").read_text()
    ).group(0)
    (work / "configuration.yaml").write_text(CONFIG.format(cameras=" ".join(cameras)) + lovelace)
    for name, text in COMPONENT.items():
        (work / "custom_components/ci_camera").mkdir(exist_ok=True)
        (work / "custom_components/ci_camera" / name).write_text(text)
    pictures = out / "pictures"
    pictures.mkdir()
    options = out / "options"
    options.mkdir()
    options.chmod(0o777)

    run("docker", "network", "create", "--internal", NET)
    me = f"{os.getuid()}:{os.getgid()}"
    run(
        "docker",
        "run",
        "-d",
        "--name",
        "shots-ha",
        "--network",
        NET,
        "--network-alias",
        HA_HOST,
        "--user",
        me,
        "-e",
        "HOME=/tmp",
        "-e",
        "HASS_GRAFANA_URL=https://grafana.example.test/",
        "-e",
        "HASS_MEALIE_EMBED_URL=https://mealie.example.test/",
        "-e",
        "KITCHEN_ADULT1_NAME=Adult1",
        "-e",
        "KITCHEN_ADULT2_NAME=Adult2",
        "-e",
        "KITCHEN_KID1_NAME=Kid1",
        "-e",
        "KITCHEN_KID2_NAME=Kid2",
        "-v",
        f"{work}:/config",
        "--entrypoint",
        "python3",
        image,
        "-m",
        "homeassistant",
        "--config",
        "/config",
        "--skip-pip",
    )

    def inside(script: str, *args: str, env: dict | None = None) -> str:
        flags = [x for k in env or {} for x in ("-e", k)]
        return run(
            "docker",
            "run",
            "--rm",
            "--network",
            NET,
            "--user",
            me,
            *flags,
            "-v",
            f"{pictures}:/out",
            "--entrypoint",
            "python3",
            image,
            "-I",
            "-c",
            script,
            *args,
            env=env or {},
        )

    token = json.loads(inside(SETUP, env={"HASS_URL": f"http://{HA_HOST}:8123"}).splitlines()[-1])

    # Puppet, with its init container, as deployment.yaml has them.
    (deployment,) = [
        d for d in docs(HOUSEHOLD / "puppet/app/deployment.yaml") if d["kind"] == "Deployment"
    ]
    pod = deployment["spec"]["template"]["spec"]
    (render,), (app,) = pod["initContainers"], pod["containers"]
    uid = pod["securityContext"]["runAsUser"]
    url = next(e["value"] for e in render["env"] if e["name"] == "HASS_URL")
    print(
        run(
            "docker",
            "run",
            "--rm",
            *walls(uid, [], "64Mi"),
            "--network",
            "none",
            "-e",
            "HASS_URL",
            "-e",
            "HASS_TOKEN",
            "-v",
            f"{HOUSEHOLD}/puppet/app/config:/template:ro",
            "-v",
            f"{options}:/data",
            render["image"],
            *render["command"],
            env={"HASS_URL": url, "HASS_TOKEN": token},
        ).strip()
    )
    run("docker", "pull", "-q", app["image"])
    about = json.loads(run("docker", "image", "inspect", app["image"]))[0]
    print(
        "puppet image:",
        about["Architecture"],
        (about["Config"].get("Labels") or {}).get("org.opencontainers.image.revision"),
        f"{about['Size'] / 1e6:.0f} MB",
    )
    assert about["Architecture"] == "amd64"
    run(
        "docker",
        "run",
        "-d",
        "--name",
        "shots-puppet",
        *walls(uid, ["/tmp"], app["resources"]["limits"]["memory"]),
        "--network",
        NET,
        "--network-alias",
        "puppet.agents-household.svc.cluster.local",
        *[x for e in app["env"] for x in ("-e", f"{e['name']}={e['value']}")],
        "-v",
        f"{options}:/data:ro",
        app["image"],
    )

    # HA-MCP, as its HelmRelease has it.
    (release,) = [
        d for d in docs(HOUSEHOLD / "ha-mcp/app/helmrelease.yaml") if d["kind"] == "HelmRelease"
    ]
    values = release["spec"]["values"]
    app = values["controllers"]["ha-mcp"]["containers"]["app"]
    env = {e["name"]: e.get("value", token) for e in app["env"]}
    run(
        "docker",
        "run",
        "-d",
        "--name",
        "shots-mcp",
        *walls(
            values["defaultPodOptions"]["securityContext"]["runAsUser"],
            ["/tmp", "/home/mcpuser"],
            app["resources"]["limits"]["memory"],
        ),
        "--network",
        NET,
        "--network-alias",
        MCP_HOST,
        *[x for k in env for x in ("-e", k)],
        f"{app['image']['repository']}:{app['image']['tag']}",
        *app["command"],
        env=env,
    )

    shot = "ha_get_dashboard_screenshot"
    wall = {"url_path": "kitchen-display", "width": 720, "height": 1280, "wait_ms": 8000}
    alerts = {"url_path": "home-security", "view_path": "alerts", "wait_ms": 8000}
    probe = [
        "docker",
        "exec",
        "shots-puppet",
        *pod["containers"][0]["readinessProbe"]["exec"]["command"],
    ]

    def calls(cases: dict) -> dict:
        got = json.loads(
            inside(
                CALLS, json.dumps(cases), env={"MCP_URL": f"http://{MCP_HOST}:8086/mcp"}
            ).splitlines()[-1]
        )
        for name, row in got.items():
            print(name, json.dumps(row))
        return got

    got = calls(
        {
            "home": (
                shot,
                {"url_path": "home-hub", "view_path": "home", "height": 2000, "wait_ms": 8000},
            ),
            # Printed only: a camera card loads its picture when it is on the
            # screen, and with "auto" the page is laid out 800 px high.
            "home-auto": (
                shot,
                {"url_path": "home-hub", "view_path": "home", "height": "auto", "wait_ms": 8000},
            ),
            "home-energy": (shot, {"url_path": "home-hub", "view_path": "energy"}),
            "wall": (shot, wall),
            "security": (shot, {"url_path": "home-security", "wait_ms": 8000}),
            "alerts": (shot, alerts),
            "presets": (
                shot,
                {"url_path": "home-hub", "viewport_presets": ["mobile", "tablet", "desktop"]},
            ),
            "side-door": (
                "ha_config_get_dashboard",
                {"url_path": "home-hub", "include_screenshot": True},
            ),
            # No dashboard: HA-MCP refuses it itself, behind G-G.
            "media-browser": (shot, {"url_path": "media-browser"}),
            "voice-satellite": (shot, {"url_path": "voice-satellite"}),
            "no-such-dashboard": (shot, {"url_path": "no-such-dashboard"}),
        }
    )
    run(*probe)
    print(
        "puppet memory:",
        run("docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", "shots-puppet").strip(),
    )

    # The same pages with empty card files: the pictures must differ, or the
    # cards of the house did not render before.
    for card in ("tnwks-kitchen/kitchen-cards.js", "tnwks-security/person-alerts-card.js"):
        (work / "www" / card).write_text("")
    run("docker", "restart", "shots-puppet")
    time.sleep(3)
    calls({"wall-no-cards": (shot, wall), "alerts-no-cards": (shot, alerts)})
    differ = json.loads(
        inside(DIFFER, json.dumps([["wall", "wall-no-cards"], ["alerts", "alerts-no-cards"]]))
    )
    print("differs without the card files:", differ)

    bad = []
    for name in ("home", "home-energy", "wall", "security", "alerts", "presets", "side-door"):
        if got[name]["error"] or got[name].get("colors", 0) < 50:
            bad.append(f"{name}: no picture, or an empty one")
    for name in ("media-browser", "voice-satellite", "no-such-dashboard"):
        if not got[name]["error"] or "size" in got[name]:
            bad.append(f"{name}: HA-MCP opened a page that is no dashboard")
    if got["wall"].get("size") != [720, 1280]:
        bad.append("wall: not the size of the wall display")
    if got["home"].get("pink", 0) < 0.02:
        bad.append("home: the camera cards show no picture")
    if differ["wall"] < 0.05 or differ["alerts"] < 0.005:
        bad.append("the cards of the house did not render")
    if bad:
        raise SystemExit("::error::" + "; ".join(bad))


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        for c in CONTAINERS:
            print(f"--- {c}", flush=True)
            subprocess.run(
                ["docker", "logs", "--tail", "40", c], stderr=subprocess.STDOUT, check=False
            )
        raise
    finally:
        subprocess.run(
            ["docker", "rm", "-f", *CONTAINERS],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        subprocess.run(
            ["docker", "network", "rm", NET],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
