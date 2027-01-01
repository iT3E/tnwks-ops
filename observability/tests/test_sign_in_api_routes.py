"""The sign-in server answers 401 with no session at "/", and only there.

A proxy that asks it for a session at "/" (with or without a query) needs a
status, not a redirect. Each other path keeps its answer.
"""

import re
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / "kubernetes/apps/auth/oauth2-proxy/app/helmrelease.yaml"


def config() -> dict:
    release = yaml.safe_load(RELEASE.read_text())
    return tomllib.loads(release["spec"]["values"]["config"]["configFile"])


def routes() -> list[re.Pattern]:
    return [re.compile(route) for route in config()["api_routes"]]


def test_the_root_path_is_the_one_api_route():
    for uri in ("/", "/?", "/?allowed_groups=household"):
        assert any(route.search(uri) for route in routes()), uri


def test_each_other_path_keeps_its_answer():
    for uri in ("/oauth2/auth", "/oauth2/auth?allowed_groups=household", "/oauth2/start?rd=https://a.example/",
                "/oauth2/callback?code=1", "/oauth2/sign_in", "/oauth2/sign_out", "/page", "/page?x=/", "//", "/."):
        assert not any(route.search(uri) for route in routes()), uri


def test_flux_leaves_the_route_as_it_is():
    """Flux replaces only a variable in braces, and reads two dollar signs as one."""
    for route in config()["api_routes"]:
        assert "${" not in route and "$$" not in route
