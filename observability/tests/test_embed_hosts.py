"""The kiosk hosts of the internal ingress and the other Ingresses that had
a snippet, with no snippet (task 9.8 of effort 0004).

grafana-embed (monitoring/grafana/app/ingress-embed.yaml): Grafana must
never get an identity header of the sign-in proxy or an Authorization
header through this host, and /login is refused. The controller sets each
header of auth-response-headers from the answer of the auth-url check, and
the check is its own health location on its loopback, which answers 200 and
carries none of them; so none is sent (ingress-nginx v1.15.1, nginx.tmpl and
buildAuthResponseHeaders). The firefly-api Ingress clears the three
identity headers the same way.

mealie-embed (production/mealie/app/ingress-embed.yaml): the logins are
refused, and /kiosk-login goes to a small nginx pod (kiosk-login/) that
sets the cookie and redirects. The container test runs the pinned image
with that config, as its user and with a read-only root, and a client asks
it each case. It needs Docker: without it the test is skipped, except in
CI, where it fails.

The old name of Ombi is a permanent redirect of its own Ingress.
"""

import json
import re
import subprocess
import uuid
from pathlib import Path

import pytest
import yaml
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
APPS = ROOT / "kubernetes/apps"
GRAFANA = APPS / "monitoring/grafana/app/ingress-embed.yaml"
MEALIE = APPS / "production/mealie/app"
LOGIN = MEALIE / "kiosk-login"
FIREFLY = APPS / "production/firefly/app/helmrelease.yaml"
OMBI = APPS / "production/ombi/app/helmrelease.yaml"
PYTHON = "docker.io/library/python:3.13-alpine"
A = "nginx.ingress.kubernetes.io/"
# The check of the cleared headers: the controller's own health location
# (status port 10246 and health path /healthz, the defaults of v1.15.1).
SELF_CHECK = "http://127.0.0.1:10246/healthz"
DENY_ALL = "0.0.0.0/0,::/0"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def by_name(path: Path) -> dict[str, dict]:
    return {d["metadata"]["name"]: d for d in docs(path)}


def names(app: str) -> list[str]:
    """The internal name of a kiosk host and its name under the apex."""
    return [app + ".${INTERNAL_DOMAIN}", app + ".${SECRET_DOMAIN}"]


def paths(ingress: dict) -> list[tuple[str, str, str, str]]:
    return [(rule["host"], p["path"], p["pathType"], p["backend"]["service"]["name"])
            for rule in ingress["spec"]["rules"] for p in rule["http"]["paths"]]


def headers(ingress: dict) -> list[str]:
    return [h.strip() for h in ingress["metadata"]["annotations"][A + "auth-response-headers"].split(",")]


def no_snippet(ingress: dict) -> bool:
    return not any(key.endswith("-snippet") for key in ingress["metadata"].get("annotations", {}))


def test_grafana_embed_clears_the_sign_in_headers_and_authorization_with_no_snippet():
    ingresses = by_name(GRAFANA)
    assert set(ingresses) == {"grafana-embed", "grafana-embed-login"}
    embed = ingresses["grafana-embed"]
    annotations = embed["metadata"]["annotations"]
    assert no_snippet(embed)
    assert annotations[A + "auth-url"] == SELF_CHECK
    assert A + "auth-signin" not in annotations
    # Each header that Grafana's auth.proxy reads, and Authorization.
    release = yaml.safe_load((APPS / "monitoring/grafana/app/helmrelease.yaml").read_text())
    proxy = release["spec"]["values"]["grafana.ini"]["auth.proxy"]
    read = {proxy["header_name"]} | {h.split(":", 1)[1] for h in proxy["headers"].split()}
    assert read <= set(headers(embed))
    assert set(headers(embed)) == {"X-Auth-Request-User", "X-Auth-Request-Email",
                                   "X-Auth-Request-Groups", "Authorization"}
    assert paths(embed) == [(host, "/", "Prefix", "grafana") for host in names("grafana-embed")]
    assert embed["spec"]["ingressClassName"] == "nginx-internal"


def test_grafana_embed_refuses_login_on_the_same_host():
    ingresses = by_name(GRAFANA)
    embed, login = ingresses["grafana-embed"], ingresses["grafana-embed-login"]
    annotations = login["metadata"]["annotations"]
    assert no_snippet(login)
    assert annotations[A + "denylist-source-range"] == DENY_ALL
    # Regex paths on the host: ^/login, case-insensitive, as the snippet's
    # `$uri ~* "^/login"`.
    assert annotations[A + "use-regex"] == embed["metadata"]["annotations"][A + "use-regex"] == "true"
    assert paths(login) == [(host, "/login", "ImplementationSpecific", "grafana") for host in names("grafana-embed")]
    assert login["spec"]["ingressClassName"] == "nginx-internal"
    assert login["spec"]["tls"] == embed["spec"]["tls"]


def test_firefly_api_clears_the_identity_headers_with_no_snippet():
    api = yaml.safe_load(FIREFLY.read_text())["spec"]["values"]["ingress"]["api"]
    annotations = api["annotations"]
    assert not any(key.endswith("-snippet") for key in annotations)
    assert annotations[A + "auth-url"] == SELF_CHECK
    assert set(headers({"metadata": {"annotations": annotations}})) == {
        "X-Auth-Request-Email", "X-Auth-Request-User", "X-Auth-Request-Groups"}
    # The tokens of the API still pass.
    assert "Authorization" not in annotations[A + "auth-response-headers"]


def test_mealie_embed_refuses_the_logins_and_sends_kiosk_login_to_its_pod():
    ingresses = by_name(MEALIE / "ingress-embed.yaml")
    assert set(ingresses) == {"mealie-embed", "mealie-embed-refused", "mealie-embed-kiosk-login"}
    hosts = names("mealie-embed")
    for ingress in ingresses.values():
        assert no_snippet(ingress)
        assert ingress["spec"]["ingressClassName"] == "nginx-internal"
        assert ingress["metadata"]["annotations"][A + "use-regex"] == "true"
        assert ingress["spec"]["tls"] == [{"hosts": hosts}]
    assert paths(ingresses["mealie-embed"]) == [(host, "/", "Prefix", "mealie") for host in hosts]
    refused = ingresses["mealie-embed-refused"]
    assert refused["metadata"]["annotations"][A + "denylist-source-range"] == DENY_ALL
    assert paths(refused) == [(host, "/(login|api/auth/(token|oauth|reverse-proxy))",
                               "ImplementationSpecific", "mealie") for host in hosts]
    assert paths(ingresses["mealie-embed-kiosk-login"]) == [
        (host, "/kiosk-login", "ImplementationSpecific", "mealie-kiosk-login") for host in hosts]
    # The regexes are what the controller makes of the paths (~* "^<path>"):
    # the refused one takes the logins and not /kiosk-login or the app.
    refused_re = re.compile("^" + paths(refused)[0][1], re.IGNORECASE)
    for path in ("/login", "/LOGIN", "/api/auth/token", "/api/auth/oauth/callback", "/api/auth/reverse-proxy"):
        assert refused_re.match(path), path
    for path in ("/kiosk-login", "/g/home", "/api/recipes", "/api/auth/refresh"):
        assert not refused_re.match(path), path


def test_the_kiosk_login_pod_reaches_nothing_and_takes_the_internal_edge_only():
    deployment, service, policy = docs(LOGIN / "kiosk-login.yaml")
    pod = deployment["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False
    (container,) = pod["containers"]
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert "env" not in container and "envFrom" not in container
    assert service["metadata"]["name"] == "mealie-kiosk-login"
    assert service["spec"]["ports"] == [{"name": "http", "port": 8080, "targetPort": "http", "protocol": "TCP"}]
    # A Kubernetes NetworkPolicy: the role of the apply of this app (outside
    # the class) holds networkpolicies and not the Cilium kind.
    assert (policy["apiVersion"], policy["kind"]) == ("networking.k8s.io/v1", "NetworkPolicy")
    assert policy["spec"]["podSelector"] == {"matchLabels": {"app.kubernetes.io/name": "mealie-kiosk-login"}}
    # Egress with no rule: all of it is denied.
    assert policy["spec"]["policyTypes"] == ["Ingress", "Egress"]
    assert "egress" not in policy["spec"]
    assert policy["spec"]["ingress"] == [{
        "from": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "networking"}},
                  "podSelector": {"matchLabels": {
                      "app.kubernetes.io/name": "ingress-nginx", "app.kubernetes.io/instance": "ingress-nginx-internal",
                      "app.kubernetes.io/component": "controller"}}},
                 {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "networking"}},
                  "podSelector": {"matchLabels": {
                      "app.kubernetes.io/name": "envoy", "app.kubernetes.io/component": "proxy",
                      "gateway.envoyproxy.io/owning-gateway-name": "internal"}}}],
        "ports": [{"port": 8080, "protocol": "TCP"}]}]
    text = (LOGIN / "default.conf").read_text()
    assert "proxy_pass" not in text
    assert "./kiosk-login" in yaml.safe_load((MEALIE / "kustomization.yaml").read_text())["resources"]


def test_the_old_ombi_name_redirects_with_no_snippet():
    ingress = yaml.safe_load(OMBI.read_text())["spec"]["values"]["ingress"]
    assert set(ingress) == {"main", "redirect"}
    # Helm updates the Ingresses in the order of their keys, so main gives
    # up the old name before redirect takes it.
    assert sorted(ingress) == ["main", "redirect"]
    for value in ingress.values():
        assert not any(key.endswith("-snippet") for key in value["annotations"])
    assert [h["host"] for h in ingress["main"]["hosts"]] == ["requests.${SECRET_DOMAIN}"]
    assert [h["host"] for h in ingress["redirect"]["hosts"]] == ["request.${SECRET_DOMAIN}"]
    assert ingress["redirect"]["annotations"] == {A + "permanent-redirect": "https://requests.${SECRET_DOMAIN}"}
    assert ingress["redirect"]["ingressClassName"] == ingress["main"]["ingressClassName"] == "nginx"


# The lab of the kiosk-login pod

CLIENT = r'''
import http.client, json, time
def ask(path, port=8080, method="GET"):
    for _ in range(60):
        try:
            c = http.client.HTTPConnection("login", port, timeout=10)
            c.request(method, path, headers={"Host": "mealie-embed.example.invalid"})
            r = c.getresponse()
            r.read()
            return {"status": r.status, "location": r.getheader("Location"),
                    "cookies": r.headers.get_all("Set-Cookie") or [],
                    "cache": r.getheader("Cache-Control"), "referrer": r.getheader("Referrer-Policy")}
        except OSError:
            time.sleep(0.5)
    raise SystemExit("no answer")
T = "aaa.bbb_b-b.ccc"
cases = {
    "token, next": f"/kiosk-login?t={T}&next=/g/home/r/soup-1",
    "token, no next": f"/kiosk-login?t={T}",
    "token, next to another host": f"/kiosk-login?t={T}&next=//evil.example.invalid/x",
    "token, next with a scheme": f"/kiosk-login?t={T}&next=https://evil.example.invalid",
    "token, next with dots": f"/kiosk-login?t={T}&next=/g/../x",
    "no token": "/kiosk-login",
    "token of two parts": "/kiosk-login?t=aaa.bbb",
    "token with a cookie attribute": f"/kiosk-login?t={T}%3B%20Domain%3Dexample.invalid",
    "other path": "/g/home",
    "kiosk-login with a slash": f"/kiosk-login/?t={T}",
}
out = {name: ask(path) for name, path in cases.items()}
out["health"] = ask("/healthz", port=8081)["status"]
out["health, other path"] = ask("/", port=8081)["status"]
print(json.dumps(out))
'''


def run(args: list[str]) -> str:
    result = subprocess.run(args, capture_output=True, text=True, timeout=300, check=False)
    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]
    return result.stdout


@pytest.fixture(scope="module")
def lab():
    tool = docker()
    work = scratch()
    (work / "client.py").write_text(CLIENT)
    (work / "client.py").chmod(0o644)
    deployment = docs(LOGIN / "kiosk-login.yaml")[0]
    pod = deployment["spec"]["template"]["spec"]
    (container,) = pod["containers"]
    user, gid = pod["securityContext"]["runAsUser"], pod["securityContext"]["runAsGroup"]
    tag = uuid.uuid4().hex[:8]
    net, name = f"kiosk-{tag}", f"kiosk-login-{tag}"
    try:
        run([tool, "network", "create", "--internal", net])
        tmpfs = [x for p in ("/tmp", "/var/cache/nginx") for x in ("--tmpfs", f"{p}:uid={user},gid={gid}")]
        run([tool, "run", "-d", "--name", name, "--network", net, "--network-alias", "login",
             "--read-only", *tmpfs, "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
             "--user", f"{user}:{gid}", "-v", f"{LOGIN / 'default.conf'}:/etc/nginx/conf.d/default.conf:ro",
             container["image"]])
        answer = run([tool, "run", "--rm", "--network", net, "--read-only", "--cap-drop", "ALL", "--user", "65534",
                      "-v", f"{work}/client.py:/client.py:ro", PYTHON, "python3", "-I", "/client.py"])
        logs = subprocess.run([tool, "logs", name], capture_output=True, text=True, check=False)
        yield {"answer": json.loads(answer.strip().splitlines()[-1]), "logs": logs.stdout + logs.stderr}
    finally:
        subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)


def test_the_kiosk_login_lab_sets_the_cookie_and_redirects_only_for_a_token(lab):
    answer, logs = lab["answer"], lab["logs"][-3000:]
    cookie = ("mealie.access_token=aaa.bbb_b-b.ccc; Path=/; Max-Age=31536000; Secure; SameSite=None; "
              "Partitioned")
    signed = {"status": 302, "cookies": [cookie], "cache": "no-store", "referrer": "no-referrer"}
    assert answer["token, next"] == {**signed, "location": "/g/home/r/soup-1"}, (answer, logs)
    for case in ("token, no next", "token, next to another host", "token, next with a scheme",
                 "token, next with dots"):
        assert answer[case] == {**signed, "location": "/g/home"}, (case, answer[case], logs)
    for case in ("no token", "token of two parts", "token with a cookie attribute"):
        assert answer[case]["status"] == 400 and answer[case]["cookies"] == [], (case, answer[case], logs)
        assert answer[case]["location"] is None, case
    for case in ("other path", "kiosk-login with a slash"):
        assert answer[case]["status"] == 404 and answer[case]["cookies"] == [], (case, answer[case], logs)
    assert (answer["health"], answer["health, other path"]) == (200, 404), (answer, logs)
