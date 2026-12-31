"""Each host of an internal Ingress of site 1 has a router record.

The router answers each name of the internal ingress with a shared VIP
(infrastructure/terraform/environments/prod/mikrotik/dns-sites.tf,
docs/wsl/multi-site.md). A name with no record there falls to the
internal.tnwks.us wildcard (modules/mikrotik/dns.tf), the old way through
the desktop (docs/wsl/lan-exposure.md), and not to the ingress of the
shared VIP. This test walks the apps that site 1 applies, the way
test_ai_inventory.py does, takes the host of each Ingress of the class
nginx-internal (in a manifest or in the values of a HelmRelease), and
holds each one to a record of that name, except the site-local UIs that
reach site 1 through the wildcard on purpose (WILDCARD_ONLY).
"""

import functools
import json
import re
from pathlib import Path

import pytest
import yaml
from test_ai_inventory import walk

import inventory

ROOT = Path(__file__).resolve().parents[2]
DNS = ROOT / "infrastructure/terraform/environments/prod/mikrotik/dns-sites.tf"
INVENTORY = ROOT / "observability/generated/inventory.json"
SITES = {"homelab-wsl": "wsl", "homelab-wsl-02": "wsl-02"}
CLASS = "nginx-internal"
# The hosts of site 1 with no record on purpose: the UIs of the site-local
# Prometheus, Alertmanager and Pyrra, which must not follow a shared VIP to
# the other site. Their names resolve through the wildcard to the ingress of
# site 1 only (docs/operations/observability-operations.md, "Access per
# site"). The list is exact: a host on it with a record fails too.
WILDCARD_ONLY = {
    "alertmanager.internal.tnwks.us",
    "prometheus.internal.tnwks.us",
    "pyrra.internal.tnwks.us",
}


def substitute(text: str, site: str = "wsl", keep_unknown: bool = False) -> str:
    """The Flux variables of a site. SECRET_DOMAIN in cluster-settings.yaml
    has no effect: the Secret that comes after it gives the apex, which is
    INTERNAL_DOMAIN without its first label (the comment in the file of
    site 1)."""
    settings = yaml.safe_load((ROOT / "kubernetes/clusters" / site / "cluster-settings.yaml").read_text())["data"]
    values = {**settings, "SECRET_DOMAIN": settings["INTERNAL_DOMAIN"].removeprefix("internal.")}

    def one(match: re.Match) -> str:
        if match[1] in values:
            return str(values[match[1]])
        if match[3] is None and keep_unknown:
            return match[0]  # a secret variable (the public hosts): no app name matches it
        assert match[3] is not None, f"no value for {match[0]}"
        return match[3]

    return re.sub(r"\$\{([A-Z0-9_]+)(:=([^}]*))?\}", one, text)


def chart_hosts(node, cls: str = CLASS):
    """The hosts of each ingress of the class in chart values: app-template
    (className and hosts of dicts) and other charts (ingressClassName and
    hosts of names)."""
    if isinstance(node, dict):
        if cls in (node.get("className"), node.get("ingressClassName")) and isinstance(node.get("hosts"), list):
            for host in node["hosts"]:
                yield host["host"] if isinstance(host, dict) else host
        for value in node.values():
            yield from chart_hosts(value, cls)
    elif isinstance(node, list):
        for value in node:
            yield from chart_hosts(value, cls)


@functools.cache
def ingress_hosts(site: str = "wsl", cls: str = CLASS) -> frozenset[str]:
    """The hosts of the Ingresses of a class in the apps that a site applies."""
    found = set()
    for _, doc in walk(ROOT / "kubernetes/clusters" / site / "apps"):
        if doc.get("kind") == "Ingress" and doc["spec"].get("ingressClassName") == cls:
            found |= {substitute(rule["host"], site, cls != CLASS) for rule in doc["spec"]["rules"] if "host" in rule}
        elif doc.get("kind") == "HelmRelease":
            release = doc["spec"].get("releaseName") or doc["metadata"]["name"]
            found |= {substitute(str(host), site, cls != CLASS).replace("{{ .Release.Name }}", release)
                      for host in chart_hosts(doc["spec"].get("values") or {}, cls)}
    return frozenset(found)


def internal_hosts(site: str = "wsl") -> frozenset[str]:
    """The hosts of the class in the apps that a site applies."""
    return ingress_hosts(site, CLASS)


def switched_off_hosts(site: str) -> set[str]:
    """The hosts of the HelmReleases whose Ingress a patch of the site switches
    off (/spec/values/ingress/enabled): walk gives the apps without them."""
    overlay = yaml.safe_load((ROOT / "kubernetes/clusters" / site / "apps/kustomization.yaml").read_text())
    off = set()
    for patch in overlay["patches"]:
        body = yaml.safe_load(patch["patch"])
        for inner in body.get("spec", {}).get("patches", []) if isinstance(body, dict) else []:
            ops = yaml.safe_load(inner["patch"])
            if isinstance(ops, list) and {"op": "replace", "path": "/spec/values/ingress/enabled", "value": False} in ops:
                off.add(inner["target"]["name"])
    return {substitute(str(host), site) for _, doc in walk(ROOT / "kubernetes/clusters" / site / "apps")
            if doc.get("kind") == "HelmRelease" and doc["metadata"]["name"] in off
            for host in chart_hosts(doc["spec"].get("values") or {})}


def block(text: str, name: str) -> str:
    """The body of a local of the file, from its line to its closing line
    (two spaces in, as terraform fmt writes them)."""
    match = re.search(rf"^  {name} = (.*?)^  \}}\)?$", text, re.MULTILINE | re.DOTALL)
    assert match, f"no {name} in {DNS.name}"
    return match[1]


def record_names() -> set[str]:
    """The names of local.site_dns_records: the fixed records, and one for
    each app of the generated map (its ${app}.internal.tnwks.us)."""
    text = DNS.read_text()
    fixed = re.findall(r'^\s+name\s+= "([^"]+)"', block(text, "site_fixed_dns_records"), re.MULTILINE)
    generated = block(text, "site_dns_records")
    apps = re.findall(r"^\s+([a-z0-9-]+)\s+= ", block(text, "wsl_app_ingress_vips"), re.MULTILINE)
    head, loop, _ = generated.partition("}) :")
    assert loop, "the generated map has changed its form"
    apps += re.findall(r"^\s+([a-z0-9-]+)\s+= local\.", head, re.MULTILINE)
    assert 'name            = "${app}.internal.tnwks.us"' in generated
    return set(fixed) | {f"{app}.internal.tnwks.us" for app in apps}


def test_the_walk_finds_the_internal_hosts_of_site_1():
    hosts = internal_hosts()
    # Hosts of three forms: a manifest, app-template with a Flux variable,
    # and app-template with the release name.
    assert {"agents.internal.tnwks.us", "grafana.internal.tnwks.us", "frigate.internal.tnwks.us"} <= hosts
    assert all(re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host) for host in hosts), hosts


def test_the_names_of_the_records_are_those_of_the_file():
    """A fixed record, a generated one of the VIP map and one of the merge.
    The parse gave the list of terraform console for local.site_dns_records
    (the way infrastructure/mikrotik/tools/tests/test_dns_records.py reads
    it) when it was written; each record name is in the file once."""
    names = record_names()
    assert {"grafana.internal.tnwks.us", "oauth2.internal.tnwks.us", "radarr.internal.tnwks.us"} <= names
    text = DNS.read_text()
    fixed = re.findall(r"^    (\w+) = \{$", block(text, "site_fixed_dns_records"), re.MULTILINE)
    assert len(names) == len(fixed) + len(re.findall(r"^    [a-z0-9-]+ +=", block(text, "wsl_app_ingress_vips"),
                                                     re.MULTILINE)) + 3


def test_each_internal_host_of_site_1_has_a_record():
    missing = internal_hosts() - record_names() - {f"{app}.{APEX}" for app in apex_apps()}
    assert missing == WILDCARD_ONLY, (
        f"no record in {DNS.relative_to(ROOT)} for {sorted(missing - WILDCARD_ONLY)}; "
        f"a record now for {sorted(WILDCARD_ONLY - missing)}: take it off WILDCARD_ONLY")


def test_the_control_ui_of_the_household_has_the_record_of_the_shared_vip_of_site_1():
    ingress = yaml.safe_load((ROOT / "kubernetes/apps/ai/agents/household/agent/app/ingress.yaml").read_text())
    (rule,) = ingress["spec"]["rules"]
    host = substitute(rule["host"])
    match = re.search(r"^\s*vip_agents = \{(.*?)^\s*\}", DNS.read_text(), re.MULTILINE | re.DOTALL)
    assert match, "no record vip_agents"
    record = dict(re.findall(r'^\s*(\w+)\s*=\s*"?([^"\n]*)"?\s*$', match[1], re.MULTILINE))
    assert record == {
        "name": host,
        "address": "local.vip_wsl",
        "type": "A",
        "ttl": "5m",
        "match_subdomain": "true",
        "comment": "shared VIP (homelab-wsl first): household agents Control UI",
    }
    assert DNS.read_text().count(f'"{host}"') == 1
    # The Control UI of main is gone (its agent runs no pod): no record.
    assert "openclaw.internal.tnwks.us" not in DNS.read_text()


def test_each_name_on_a_shared_vip_is_probed_at_the_sites_that_serve_it():
    """The collector of each site probes the names of the shared VIPs as a
    client of that site, which reaches the ingress of its own site
    (docs/wsl/multi-site.md). So a name is probed at the sites whose apps
    have an internal Ingress of that host (INGRESS_CLUSTERS in
    observability/inventory.py), or the other site answers 404."""
    hosts = {cluster: internal_hosts(site) - switched_off_hosts(site) for cluster, site in SITES.items()}
    names = json.loads(INVENTORY.read_text())["ingress"]
    assert "agents.internal.tnwks.us" in {name["host"] for name in names}
    for name in names:
        probed = name.get("clusters", list(SITES))
        assert probed == [cluster for cluster in SITES if name["host"] in hosts[cluster]], name


def test_a_name_that_is_never_probed_has_a_record_and_no_probe():
    records = set(re.findall(r'name\s*=\s*"([^".]+)\.', DNS.read_text()))
    assert inventory.UNPROBED <= records, "a stale entry of UNPROBED"
    probed = {name["name"] for name in json.loads(INVENTORY.read_text())["ingress"]}
    assert not inventory.UNPROBED & probed


# Names under the apex (effort 0016, docs/wsl/multi-site.md "Names under the
# apex"). The six checks of the record test are functions of their inputs, so
# a test case can give each one a bad input and see it fail. The tests run
# each check on the files of both sites, and once on a bad input.

LOCALS = DNS.parent / "locals.tf"
CLOUDFLARE = ROOT / "infrastructure/terraform/environments/prod/cloudflare"
PUBLIC_CLASS = "nginx"
DUMMY_AAAA = "::ffff"
# The test name of the first entry: it names no app and has no Ingress.
TEST_NAME = "apex-test"
# Check 6: the entries with no Ingress, by name: the services that are not
# HTTP, and the test name. The list is exact: a name on it with an Ingress
# fails too.
NO_INGRESS = {"mqtt", "wazuh-agents", "valheim", TEST_NAME}
# Check 1 skips these apps: the apps with a public path that keep their LAN
# path through the tunnel (option 2 of the ECH question of effort 0016).
# Empty unless that option is chosen.
OPTION_2: set[str] = set()
ENTRY = re.compile(r"^    ([a-z0-9-]+) += \{ address = (.+), lan_only = (true|false) \}$")
# The loops of local.apex_app_records: the two that apex_records() writes, and
# the CNAMEs of local.apex_cnames (check 7).
APEX_APP_RECORDS = '''merge(
    { for app, a in local.apex_apps : "apex_${replace(app, "-", "_")}" => {
      name            = "${app}.${local.apex}"
      address         = a.address
      type            = "A"
      ttl             = "5m"
      match_subdomain = false
      comment         = "app name under the apex"
    } },
    { for app, a in local.apex_apps : "apex_${replace(app, "-", "_")}_aaaa" => {
      name            = "${app}.${local.apex}"
      address         = "::ffff"
      type            = "AAAA"
      ttl             = "5m"
      match_subdomain = false
      comment         = "dummy AAAA: no NXDOMAIN for a LAN-only name"
    } if a.lan_only },
    { for name, target in local.apex_cnames : "apex_${replace(name, "-", "_")}_cname" => {
      name            = "${name}.${local.apex}"
      cname           = "${target}.${local.apex}"
      type            = "CNAME"
      ttl             = "5m"
      match_subdomain = false
      comment         = "CNAME to a LAN-only name under the apex"
    } },
  )'''


def locals_of(text: str) -> dict[str, str]:
    """The string locals of the file, two spaces in (vip_wsl, apex, ...)."""
    return dict(re.findall(r'^  ([a-z0-9_]+) += "([^"]*)"', text, re.MULTILINE))


def app_vips(text: str) -> dict[str, str]:
    """The apps of local.wsl_app_ingress_vips and their VIPs."""
    body = block(text, "wsl_app_ingress_vips")
    return dict(re.findall(r'^\s+([a-z0-9-]+) += "([0-9.]+)"', body, re.MULTILINE))


def generated_vips(text: str) -> dict[str, str]:
    """The apps of the generated records of local.site_dns_records and the
    expression of their VIP: the VIP map, and the apps of site 2 next to it."""
    head, _, _ = block(text, "site_dns_records").partition("}) :")
    found = {app: f'local.wsl_app_ingress_vips["{app}"]' for app in app_vips(text)}
    found |= dict(re.findall(r"^\s+([a-z0-9-]+)\s+= (local\.\w+)", head, re.MULTILINE))
    return found


def address_of(expr: str, text: str) -> str:
    """The address of an HCL expression of the file: a literal, a string
    local, or an app of local.wsl_app_ingress_vips."""
    expr = expr.strip()
    if literal := re.fullmatch(r'"([^"]+)"', expr):
        return literal[1]
    if vip := re.fullmatch(r'local\.wsl_app_ingress_vips(?:\.([a-z0-9_]+)|\["([a-z0-9-]+)"\])', expr):
        return app_vips(text)[vip[1] or vip[2]]
    if local := re.fullmatch(r"local\.([a-z0-9_]+)", expr):
        return locals_of(text)[local[1]]
    raise AssertionError(f"no address for {expr} in {DNS.name}")


APEX = locals_of(DNS.read_text())["apex"]
INTERNAL = f"internal.{APEX}"
# Check 4: until the clean-up of effort 0016, the default certificate also
# names the internal wildcard (Design Doc of effort 0016, section 5.1.1). The
# internal subdomain stays allowed by name, but the overlap check below refuses
# it next to the apex wildcard.
INTERNAL_UNTIL_CLEANUP = {INTERNAL, f"*.{INTERNAL}"}
ALLOWED_CERTIFICATE_NAMES = {APEX, f"*.{APEX}"} | INTERNAL_UNTIL_CLEANUP
SHARED_CERTIFICATES = ROOT / "kubernetes/apps/networking/ingress-nginx/certificates"


def apex_apps(text: str | None = None) -> dict[str, dict]:
    """The entries of local.apex_apps, one on each line."""
    text = DNS.read_text() if text is None else text
    apps = {}
    for line in block(text, "apex_apps").splitlines()[1:]:
        if not line.strip() or line.strip().startswith("#"):
            continue
        entry = ENTRY.match(line)
        assert entry, f"an entry of apex_apps is not on one line: {line!r}"
        apps[entry[1]] = {"expr": entry[2], "address": address_of(entry[2], text),
                          "lan_only": entry[3] == "true"}
    return apps


def apex_records(apps: dict[str, dict]) -> list[dict]:
    """The records of local.apex_app_records for the entries, as its two loops
    write them (test_the_records_of_the_map_are_those_of_the_file)."""
    records = []
    for app, entry in sorted(apps.items()):
        records.append({"name": f"{app}.{APEX}", "type": "A", "address": entry["address"]})
        if entry["lan_only"]:
            records.append({"name": f"{app}.{APEX}", "type": "AAAA", "address": DUMMY_AAAA})
    return records


def internal_records(text: str | None = None) -> dict[str, str]:
    """The internal records of local.site_dns_records and their addresses."""
    text = DNS.read_text() if text is None else text
    pairs = re.findall(r'^\s+name\s+= "([^"]+)"\s*\n\s+address\s+= ([^\n#]+)',
                       block(text, "site_fixed_dns_records"), re.MULTILINE)
    records = {name: address_of(expr, text) for name, expr in pairs if name.endswith(f".{INTERNAL}")}
    records |= {f"{app}.{INTERNAL}": address_of(expr, text) for app, expr in generated_vips(text).items()}
    return records


def wildcard_address() -> str:
    """The site 1 address of the internal wildcard (locals.tf)."""
    match = re.search(rf'^\s+name\s+= "{re.escape(INTERNAL)}"\s*\n\s+address\s+= "([0-9.]+)"',
                      LOCALS.read_text(), re.MULTILINE)
    assert match, f"no internal wildcard in {LOCALS.name}"
    return match[1]


def apex_label(host: str) -> str | None:
    """The app name of a host directly under the apex, or None."""
    label, _, rest = host.partition(".")
    return label if rest == APEX else None


def hosts_of_both_sites() -> dict[str, frozenset[str]]:
    return {cluster: internal_hosts(site) for cluster, site in SITES.items()}


def public_names() -> set[str]:
    """The names under the apex with a public path: the hosts of the public
    Ingresses of both sites (the tunnel sends the apex and its wildcard to the
    public controller), and the records of the Cloudflare root."""
    names = {host for site in SITES.values() for host in ingress_hosts(site, PUBLIC_CLASS)}
    for tf in sorted(CLOUDFLARE.glob("*.tf")):
        for name in re.findall(r'^\s+name\s+= "([^"$]+)"', tf.read_text(), re.MULTILINE):
            names.add(name if name.endswith(APEX) else f"{name}.{APEX}")
    return names


def find_key(node, key: str):
    """Each value of a key, anywhere in a tree of chart values."""
    if isinstance(node, dict):
        if key in node:
            yield node[key]
        for value in node.values():
            yield from find_key(value, key)
    elif isinstance(node, list):
        for value in node:
            yield from find_key(value, key)


def asks_cert_manager(annotations) -> bool:
    """An annotation of cert-manager (cert-manager.io/cluster-issuer, ...): the
    part of the key before its slash."""
    return any(str(key).partition("/")[0] == "cert-manager.io" for key in annotations)


def chart_issued_hosts(node):
    """The TLS hosts of each ingress of the class in chart values that asks
    cert-manager for a certificate of its own."""
    if isinstance(node, dict):
        annotations = node.get("annotations") if isinstance(node.get("annotations"), dict) else {}
        if CLASS in (node.get("className"), node.get("ingressClassName")) and asks_cert_manager(annotations):
            for tls in node.get("tls") or []:
                yield from tls.get("hosts", [])
        for value in node.values():
            yield from chart_issued_hosts(value)
    elif isinstance(node, list):
        for value in node:
            yield from chart_issued_hosts(value)


def parent_certificate_patches(site: str) -> dict[str, list[dict]]:
    """The JSON patches that the parent of the apps of a site gives to a
    Certificate, through a patch of a child Kustomization, by the name of the
    Certificate (WS4 of effort 0016: the name set of site 1 first)."""
    text = (ROOT / "kubernetes/clusters" / site / "apps.yaml").read_text()
    parent = next(d for d in yaml.safe_load_all(text) if d)
    found: dict[str, list[dict]] = {}
    for patch in parent["spec"].get("patches") or []:
        body = yaml.safe_load(patch["patch"])
        spec = body.get("spec") if isinstance(body, dict) else None
        for inner in (spec or {}).get("patches") or []:
            target = inner.get("target") or {}
            if target.get("kind") == "Certificate":
                found.setdefault(target["name"], []).extend(yaml.safe_load(inner["patch"]))
    return found


# The fields that a patch of the parent may replace in a Certificate. It
# replaces the whole list of names and never appends to it (task 4.1 of the
# plan of effort 0016): the first try appended the apex and its wildcard next
# to the internal subdomain, and the certificate authority refused that order.
REPLACEABLE_FIELDS = {"/spec/commonName": "commonName", "/spec/dnsNames": "dnsNames"}


def patched_spec(spec: dict, ops: list[dict]) -> dict:
    """The spec of a Certificate after the JSON patch of the parent."""
    spec = dict(spec)
    for op in ops:
        assert op.get("op") == "replace" and op.get("path") in REPLACEABLE_FIELDS, op
        spec[REPLACEABLE_FIELDS[op["path"]]] = op["value"]
    return spec


def certificate_names(spec: dict, site: str) -> tuple[str | None, tuple[str, ...]]:
    """The common name and the names of a Certificate, with the variables of a site."""
    common = spec.get("commonName")
    names = tuple(substitute(name, site) for name in spec.get("dnsNames", []))
    return (substitute(common, site) if common else None), names


@functools.cache
def default_certificates(site: str) -> dict[str, tuple[str | None, tuple[str, ...]]]:
    """The default certificate of the internal controller on a site: the
    common name and the names of each Certificate of its Secret, after the
    patches of the parent of the apps of the site."""
    docs = [doc for _, doc in walk(ROOT / "kubernetes/clusters" / site / "apps")]
    secrets = {secret for doc in docs if doc.get("kind") == "HelmRelease"
               and CLASS in {c.get("name") for c in find_key(doc["spec"].get("values") or {}, "ingressClassResource")
                             if isinstance(c, dict)}
               for secret in find_key(doc["spec"]["values"], "default-ssl-certificate")}
    assert len(secrets) == 1, f"the default certificate of the internal controller on {site}: {secrets}"
    namespace, secret = substitute(secrets.pop(), site).split("/")
    patches = parent_certificate_patches(site)
    found = {}
    for doc in docs:
        spec, metadata = doc.get("spec") or {}, doc.get("metadata") or {}
        if doc.get("kind") == "Certificate" and spec.get("secretName") == secret \
                and metadata.get("namespace", namespace) == namespace:
            found[metadata["name"]] = certificate_names(patched_spec(spec, patches.get(metadata["name"], [])), site)
    return found


@functools.cache
def internal_certificates(site: str) -> dict[str, frozenset[str]]:
    """The input of check 4 on a site: the names of the default certificate of
    the internal controller, and the hosts of each internal Ingress that asks
    cert-manager for a certificate of its own."""
    certificates = {f"Certificate {name}": frozenset(n for n in [common, *names] if n)
                    for name, (common, names) in default_certificates(site).items()}
    for _, doc in walk(ROOT / "kubernetes/clusters" / site / "apps"):
        spec, metadata = doc.get("spec") or {}, doc.get("metadata") or {}
        if doc.get("kind") == "Ingress" and spec.get("ingressClassName") == CLASS and asks_cert_manager(
                metadata.get("annotations") or {}):
            certificates[f"Ingress {metadata['name']}"] = frozenset(
                substitute(host, site) for tls in spec.get("tls", []) for host in tls.get("hosts", []))
        elif doc.get("kind") == "HelmRelease":
            hosts = frozenset(substitute(str(host), site) for host in chart_issued_hosts(spec.get("values") or {}))
            if hosts:
                certificates[f"HelmRelease {metadata['name']}"] = hosts
    assert any(key.startswith("Certificate ") for key in certificates), f"no default certificate on {site}"
    return certificates


def check_1_each_apex_host_has_an_entry(hosts: dict, apps: dict, option_2: set[str]) -> list[str]:
    """Check 1: each apex host of an internal Ingress has a router record."""
    return [f"{cluster}: {host} has no entry in apex_apps"
            for cluster, names in sorted(hosts.items()) for host in sorted(names)
            if (app := apex_label(host)) and app not in apps and app not in option_2]


def check_2_each_lan_only_name_has_its_dummy_aaaa(apps: dict, records: list[dict]) -> list[str]:
    """Check 2: each LAN-only name has its dummy AAAA."""
    dummies = {r["name"] for r in records if r["type"] == "AAAA" and r["address"] == DUMMY_AAAA}
    return [f"{app}.{APEX} is LAN-only and has no dummy AAAA"
            for app, entry in sorted(apps.items()) if entry["lan_only"] and f"{app}.{APEX}" not in dummies]


def check_3_no_lan_only_name_is_public(apps: dict, public: set[str]) -> list[str]:
    """Check 3: no LAN-only name is a tunnel host or a public record."""
    return [f"{app}.{APEX} is LAN-only and has a public path"
            for app, entry in sorted(apps.items()) if entry["lan_only"] and f"{app}.{APEX}" in public]


def covered_by_a_wildcard(names) -> list[str]:
    """The names of a set that a wildcard of the same set covers. A wildcard
    covers each name one label under its base, and the certificate authority
    refuses an order that names both ("400 malformed": redundant with a
    wildcard domain in the same request). A wildcard is not checked against
    another wildcard: the internal wildcard is two labels under the apex."""
    wildcards = {name.removeprefix("*.") for name in names if name.startswith("*.")}
    return sorted(name for name in names if not name.startswith("*.") and name.partition(".")[2] in wildcards)


def check_4_certificates_name_only_the_apex(certificates: dict, allowed: set[str]) -> list[str]:
    """Check 4: each certificate of the internal controller names only the
    apex and wildcards, and no name that a wildcard of the same certificate
    covers (Design Doc of effort 0016, section 5.1.1)."""
    return [f"{source} names {name}" for source, names in sorted(certificates.items())
            for name in sorted(names) if name not in allowed] + [
        f"{source} names {name}, which a wildcard of the same certificate covers"
        for source, names in sorted(certificates.items()) for name in covered_by_a_wildcard(names)]


def check_5_each_entry_keeps_the_address_of_today(apps: dict, records: dict, site_1_uis: frozenset[str],
                                                  wildcard: str, vip_site_1: str, vip_apps: set[str]) -> list[str]:
    """Check 5: an entry holds the address of the internal record of its app,
    or the site 1 address of the internal wildcard for a UI of site 1, or the
    shared VIP of site 1 for the test name, which has no internal record. An
    app with a VIP local reads its address from that local."""
    problems = []
    for app, entry in sorted(apps.items()):
        internal = f"{app}.{INTERNAL}"
        if internal in records:
            expected = records[internal]
        elif internal in site_1_uis:
            expected = wildcard
        elif app == TEST_NAME:
            expected = vip_site_1
        else:
            problems.append(f"{app}: no internal record and no UI of site 1 to compare with")
            continue
        if entry["address"] != expected:
            problems.append(f"{app}: {entry['address']}, and its internal name answers {expected}")
        if app in vip_apps and not entry["expr"].startswith("local."):
            problems.append(f"{app}: read the address from its VIP local, not {entry['expr']}")
    return problems


def check_6_each_entry_with_no_ingress_is_listed(apps: dict, hosts: dict, no_ingress: set[str]) -> list[str]:
    """Check 6: each entry with no Ingress is on the named list, and no name on
    the list has an Ingress."""
    served = {host.partition(".")[0] for names in hosts.values() for host in names
              if host.partition(".")[2] in (APEX, INTERNAL)}
    return ([f"{app} has no Ingress and is not on NO_INGRESS" for app in sorted(apps) if app not in served | no_ingress]
            + [f"{app} is on NO_INGRESS and has an Ingress" for app in sorted(no_ingress & served)])


def chart_ingresses(node):
    """Each ingress of the class in chart values, in the forms of chart_hosts."""
    if isinstance(node, dict):
        if CLASS in (node.get("className"), node.get("ingressClassName")) and isinstance(node.get("hosts"), list):
            yield node
        for value in node.values():
            yield from chart_ingresses(value)
    elif isinstance(node, list):
        for value in node:
            yield from chart_ingresses(value)


@functools.cache
def ingresses_by_host(site: str) -> tuple[tuple[str, dict, frozenset[str]], ...]:
    """Each internal Ingress of a site: a label, its hosts with what each one
    serves, and the hosts that its TLS block lists."""
    found = []

    def add(label: str, rules: list, tls: list, release: str = "") -> None:
        def name(host) -> str:
            return substitute(str(host), site).replace("{{ .Release.Name }}", release)
        hosts = {name(r["host"] if isinstance(r, dict) else r): r.get("http", r.get("paths")) if isinstance(r, dict) else None
                 for r in rules}
        found.append((label, hosts, frozenset(name(h) for part in tls for h in part.get("hosts", []))))

    for namespace, doc in walk(ROOT / "kubernetes/clusters" / site / "apps"):
        label = f"{namespace}/{doc.get('metadata', {}).get('name')}"
        if doc.get("kind") == "Ingress" and doc["spec"].get("ingressClassName") == CLASS:
            add(label, doc["spec"]["rules"], doc["spec"].get("tls") or [])
        elif doc.get("kind") == "HelmRelease":
            release = doc["spec"].get("releaseName") or doc["metadata"]["name"]
            for part in chart_ingresses(doc["spec"].get("values") or {}):
                add(label, part["hosts"], part.get("tls") or [], release)
    return tuple(found)


def check_8_both_names_of_an_app_are_on_each_ingress(ingresses, apps: dict) -> list[str]:
    """Check 8: each Ingress with the internal host of an app of the map has its
    apex host too, with the same paths and the same place in the TLS block. So a
    refused path is refused under both names."""
    problems = []
    for label, hosts, tls in ingresses:
        for app in sorted(apps):
            internal, apex = f"{app}.{INTERNAL}", f"{app}.{APEX}"
            if internal not in hosts:
                continue
            if apex not in hosts:
                problems.append(f"{label}: {internal} and no {apex}")
            elif hosts[internal] != hosts[apex]:
                problems.append(f"{label}: other paths for {apex}")
            elif (internal in tls) != (apex in tls):
                problems.append(f"{label}: one of the names of {app} is not in its TLS block")
    return problems


def entry(address: str, lan_only: bool = True, expr: str | None = None) -> dict:
    return {"expr": expr or f'"{address}"', "address": address, "lan_only": lan_only}


def test_the_apex_is_the_domain_of_both_sites():
    for site in SITES.values():
        settings = yaml.safe_load((ROOT / "kubernetes/clusters" / site / "cluster-settings.yaml").read_text())["data"]
        assert settings["INTERNAL_DOMAIN"] == INTERNAL


def test_the_records_of_the_map_are_those_of_the_file():
    text = DNS.read_text()
    match = re.search(r"^  apex_app_records = (merge\(.*?^  \))$", text, re.MULTILINE | re.DOTALL)
    assert match, f"no apex_app_records in {DNS.name}"
    assert " ".join(match[1].split()) == " ".join(APEX_APP_RECORDS.split())
    assert "merge(local.site_fixed_dns_records, local.apex_app_records, {" in text
    assert all(entry["address"] for entry in apex_apps().values())


def test_the_parse_reads_the_addresses_of_today():
    records = internal_records()
    vips = locals_of(DNS.read_text())
    assert records[f"grafana.{INTERNAL}"] == vips["vip_wsl"]
    assert records[f"radarr.{INTERNAL}"] == vips["vip_wsl_02"]
    assert records[f"zwave.{INTERNAL}"] == app_vips(DNS.read_text())["zwave"]
    assert records[f"mqtt.{INTERNAL}"] == "10.10.95.11"
    assert re.fullmatch(r"[0-9.]+", wildcard_address())


def test_check_1_each_apex_host_of_an_internal_ingress_has_an_entry():
    assert check_1_each_apex_host_has_an_entry(hosts_of_both_sites(), apex_apps(), OPTION_2) == []


def test_check_1_fails_on_purpose():
    hosts = {"homelab-wsl": frozenset({f"newapp.{APEX}", f"newapp.{INTERNAL}"})}
    assert check_1_each_apex_host_has_an_entry(hosts, {}, set()) == [
        f"homelab-wsl: newapp.{APEX} has no entry in apex_apps"]
    assert check_1_each_apex_host_has_an_entry(hosts, {"newapp": entry("10.10.95.10")}, set()) == []
    assert check_1_each_apex_host_has_an_entry(hosts, {}, {"newapp"}) == []


def test_check_2_each_lan_only_name_has_its_dummy_aaaa():
    apps = apex_apps()
    assert check_2_each_lan_only_name_has_its_dummy_aaaa(apps, apex_records(apps)) == []


def test_check_2_fails_on_purpose():
    apps = {"vault": entry("10.10.95.10"), "public": entry("10.10.95.10", lan_only=False)}
    records = apex_records(apps)
    assert check_2_each_lan_only_name_has_its_dummy_aaaa(apps, records) == []
    assert check_2_each_lan_only_name_has_its_dummy_aaaa(apps, [r for r in records if r["type"] == "A"]) == [
        f"vault.{APEX} is LAN-only and has no dummy AAAA"]


def test_check_3_no_lan_only_name_is_public():
    public = public_names()
    assert any(apex_label(name) for name in public), "the parse found no public name"
    assert check_3_no_lan_only_name_is_public(apex_apps(), public) == []


def test_check_3_fails_on_purpose():
    apps = {"lan-app": entry("10.10.95.10"), "public": entry("10.10.95.10", lan_only=False)}
    public = {f"lan-app.{APEX}", f"public.{APEX}"}
    assert check_3_no_lan_only_name_is_public(apps, public) == [f"lan-app.{APEX} is LAN-only and has a public path"]


def test_check_4_the_certificates_of_the_internal_controller_name_only_the_apex():
    for site in SITES.values():
        certificates = internal_certificates(site)
        assert check_4_certificates_name_only_the_apex(certificates, ALLOWED_CERTIFICATE_NAMES) == [], site


def test_an_annotation_of_cert_manager_is_read_by_its_key():
    assert asks_cert_manager({"cert-manager.io/cluster-issuer": "letsencrypt-production"})
    assert not asks_cert_manager({"nginx.ingress.kubernetes.io/cert-manager.io": "x"})


def test_check_4_fails_on_purpose():
    certificates = {"Certificate default": frozenset({APEX, f"*.{APEX}", f"*.{INTERNAL}"}),
                    "Ingress grafana": frozenset({f"grafana.{APEX}"})}
    assert check_4_certificates_name_only_the_apex(certificates, ALLOWED_CERTIFICATE_NAMES) == [
        f"Ingress grafana names grafana.{APEX}"]
    # After the clean-up the internal names fail too.
    assert check_4_certificates_name_only_the_apex(certificates, {APEX, f"*.{APEX}"}) == [
        f"Certificate default names *.{INTERNAL}", f"Ingress grafana names grafana.{APEX}"]


def check_5_on(apps: dict) -> list[str]:
    text = DNS.read_text()
    records = internal_records(text)
    return check_5_each_entry_keeps_the_address_of_today(
        apps, records, internal_hosts() - set(records), wildcard_address(), locals_of(text)["vip_wsl"],
        set(generated_vips(text)))


def test_check_5_each_entry_keeps_the_address_of_today():
    assert check_5_on(apex_apps()) == []


def test_check_5_fails_on_purpose():
    vips = locals_of(DNS.read_text())
    good = {"grafana": entry(vips["vip_wsl"], False, "local.vip_wsl"),
            "radarr": entry(vips["vip_wsl_02"], expr="local.vip_wsl_02"),
            "prometheus": entry(wildcard_address()),
            TEST_NAME: entry(vips["vip_wsl"], expr="local.vip_wsl")}
    assert check_5_on(good) == []
    zwave = app_vips(DNS.read_text())["zwave"]
    assert check_5_on({"grafana": entry(vips["vip_wsl_02"]), "zwave": entry(zwave), "nothing": entry("10.10.95.10")}) == [
        f"grafana: {vips['vip_wsl_02']}, and its internal name answers {vips['vip_wsl']}",
        "nothing: no internal record and no UI of site 1 to compare with",
        f"zwave: read the address from its VIP local, not \"{zwave}\""]


def test_check_6_each_entry_with_no_ingress_is_listed():
    assert check_6_each_entry_with_no_ingress_is_listed(apex_apps(), hosts_of_both_sites(), NO_INGRESS) == []


def test_check_6_fails_on_purpose():
    hosts = {"homelab-wsl": frozenset({f"grafana.{INTERNAL}"})}
    apps = {"grafana": entry("10.10.95.10"), "mqtt": entry("10.10.95.11"), "nothing": entry("10.10.95.10")}
    assert check_6_each_entry_with_no_ingress_is_listed(apps, hosts, {"mqtt"}) == [
        "nothing has no Ingress and is not on NO_INGRESS"]
    assert check_6_each_entry_with_no_ingress_is_listed({}, hosts, {"grafana"}) == [
        "grafana is on NO_INGRESS and has an Ingress"]


@pytest.mark.parametrize("site", SITES.values())
def test_check_8_both_names_of_an_app_are_on_each_ingress(site):
    assert check_8_both_names_of_an_app_are_on_each_ingress(ingresses_by_host(site), apex_apps()) == []
    # The walk sees the same hosts as the other checks.
    assert {host for _, hosts, _ in ingresses_by_host(site) for host in hosts} == internal_hosts(site)


def test_check_8_fails_on_purpose():
    apps = {"grafana-embed": entry("10.10.95.10")}
    internal, apex = f"grafana-embed.{INTERNAL}", f"grafana-embed.{APEX}"
    page, login = {"paths": ["/"]}, {"paths": ["/login"]}
    both = ("a", {internal: page, apex: page}, frozenset({internal, apex}))
    check = check_8_both_names_of_an_app_are_on_each_ingress
    assert check([both], apps) == []
    assert check([both, ("b", {internal: login}, frozenset())], apps) == [f"b: {internal} and no {apex}"]
    assert check([("c", {internal: login, apex: page}, frozenset())], apps) == [f"c: other paths for {apex}"]
    assert check([("d", {internal: page, apex: page}, frozenset({internal}))], apps) == [
        "d: one of the names of grafana-embed is not in its TLS block"]
    # An app that is not in the map keeps its internal name alone.
    assert check([("e", {internal: page}, frozenset())], {}) == []


def test_an_app_on_the_apex_probe_list_is_probed_under_the_apex(monkeypatch):
    monkeypatch.setattr(inventory, "APEX_PROBES", {"grafana"})
    _, names = inventory.shared_vips()
    assert [name["host"] for name in names if name["name"] == "grafana"] == [f"grafana.{APEX}"]


def test_each_app_on_the_apex_probe_list_has_an_entry_with_an_ingress():
    assert inventory.APEX_PROBES <= set(apex_apps()) - NO_INGRESS


def test_the_test_name_is_lan_only_on_the_shared_vip_of_site_1():
    """WS2 of effort 0016: the test name answers A with the shared VIP of site 1
    and AAAA with the dummy address. It has no Ingress, so it is never probed."""
    apps = apex_apps()
    assert apps[TEST_NAME]["expr"] == "local.vip_wsl"
    assert apps[TEST_NAME]["lan_only"]
    records = {(r["type"], r["address"]) for r in apex_records(apps) if r["name"] == f"{TEST_NAME}.{APEX}"}
    assert records == {("A", locals_of(DNS.read_text())["vip_wsl"]), ("AAAA", DUMMY_AAAA)}
    assert TEST_NAME in NO_INGRESS
    assert TEST_NAME not in inventory.APEX_PROBES


CERTIFICATE = "internal-tnwks-us-production"
# The name set of the first try on site 1, refused with "400 malformed".
REFUSED_NAME_SET = frozenset({INTERNAL, f"*.{INTERNAL}", APEX, f"*.{APEX}"})
OPTION_A = (APEX, f"*.{APEX}", f"*.{INTERNAL}")


def test_both_sites_read_the_name_set_of_option_a_from_the_shared_file():
    """WS4 of effort 0016, task 4.5 of its plan: the shared certificate file
    holds the name set of option A for both sites, and the patch of site 1 is
    gone. The spec is the one that the patch gave site 1 (the same common name,
    and the same names in the same order), so site 1 orders no new certificate."""
    assert shared_certificates("wsl")[f"internal-production.yaml {CERTIFICATE}"] == (APEX, OPTION_A)
    for site in SITES.values():
        assert parent_certificate_patches(site) == {}, site
        assert default_certificates(site)[CERTIFICATE] == (APEX, OPTION_A), site
        assert internal_certificates(site)[f"Certificate {CERTIFICATE}"] == set(OPTION_A), site


def test_the_reader_of_the_patch_replaces_and_refuses_an_appended_name():
    spec = {"commonName": INTERNAL, "dnsNames": [INTERNAL, f"*.{INTERNAL}"]}
    ops = [{"op": "replace", "path": "/spec/commonName", "value": APEX},
           {"op": "replace", "path": "/spec/dnsNames", "value": list(OPTION_A)}]
    assert patched_spec(spec, ops) == {"commonName": APEX, "dnsNames": list(OPTION_A)}
    assert spec == {"commonName": INTERNAL, "dnsNames": [INTERNAL, f"*.{INTERNAL}"]}
    with pytest.raises(AssertionError):
        patched_spec(spec, [{"op": "add", "path": "/spec/dnsNames/-", "value": APEX}])


def test_check_4_refuses_the_name_set_that_the_certificate_authority_refused():
    """The first try on site 1 named the internal subdomain next to the apex
    wildcard. The certificate authority refused the order, and check 4
    refuses that set now. The set of option A passes."""
    refused = {f"Certificate {CERTIFICATE}": REFUSED_NAME_SET}
    assert covered_by_a_wildcard(REFUSED_NAME_SET) == [INTERNAL]
    assert check_4_certificates_name_only_the_apex(refused, ALLOWED_CERTIFICATE_NAMES) == [
        f"Certificate {CERTIFICATE} names {INTERNAL}, which a wildcard of the same certificate covers"]
    option_a = {f"Certificate {CERTIFICATE}": frozenset(OPTION_A)}
    assert check_4_certificates_name_only_the_apex(option_a, ALLOWED_CERTIFICATE_NAMES) == []
    assert covered_by_a_wildcard({APEX, f"*.{APEX}", f"grafana.{APEX}", f"a.grafana.{APEX}"}) == [f"grafana.{APEX}"]


def shared_certificates(site: str) -> dict[str, tuple[str | None, tuple[str, ...]]]:
    """The common name and the names of each Certificate of the shared
    certificate files, with the variables of a site."""
    found = {}
    for path in sorted(SHARED_CERTIFICATES.glob("*.yaml")):
        for doc in yaml.safe_load_all(path.read_text()):
            if doc and doc.get("kind") == "Certificate":
                found[f"{path.name} {doc['metadata']['name']}"] = certificate_names(doc["spec"], site)
    return found


def test_no_shared_certificate_names_a_name_that_its_wildcard_covers():
    for site in SITES.values():
        certificates = shared_certificates(site)
        assert f"internal-production.yaml {CERTIFICATE}" in certificates, certificates
        assert {source: covered_by_a_wildcard(names) for source, (_, names) in certificates.items()
                if covered_by_a_wildcard(names)} == {}, site


def test_the_common_name_is_one_of_the_names():
    """On both sites and in the shared files: after the patch of site 1 the
    common name of the default certificate is the apex, one of its names."""
    for site in SITES.values():
        for source, (common, names) in {**default_certificates(site), **shared_certificates(site)}.items():
            assert common is None or common in names, (site, source, common, names)


# Check 7: the static CNAMEs under the apex (local.apex_cnames, WS3 of effort
# 0016). The probe of the first one names no app and has no Ingress.
CNAME_PROBE = "cname-probe"
CNAME_ENTRY = re.compile(r'^    ([a-z0-9-]+) += "([a-z0-9-]+)"$')


def apex_cnames(text: str | None = None) -> dict[str, str]:
    """The entries of local.apex_cnames, one on each line: name -> target."""
    text = DNS.read_text() if text is None else text
    cnames = {}
    for line in block(text, "apex_cnames").splitlines()[1:]:
        if not line.strip() or line.strip().startswith("#"):
            continue
        entry = CNAME_ENTRY.match(line)
        assert entry, f"an entry of apex_cnames is not on one line: {line!r}"
        cnames[entry[1]] = entry[2]
    return cnames


def check_7_each_cname_points_at_a_lan_only_entry(cnames: dict, apps: dict, public: set[str]) -> list[str]:
    """Check 7: the target of each CNAME is a LAN-only entry of apex_apps with
    no public record, so a query of any type at the name ends on the LAN. The
    name of a CNAME is no entry of apex_apps (a CNAME is the only record of its
    name), and no target is a CNAME itself."""
    problems = []
    for name, target in sorted(cnames.items()):
        if name in apps:
            problems.append(f"{name} is a CNAME and an entry of apex_apps")
        if target in cnames:
            problems.append(f"{name}: its target {target} is a CNAME too")
        elif target not in apps:
            problems.append(f"{name}: its target {target} is no entry of apex_apps")
        elif not apps[target]["lan_only"]:
            problems.append(f"{name}: its target {target} is not LAN-only")
        if f"{target}.{APEX}" in public:
            problems.append(f"{name}: its target {target} has a public record")
    return problems


def test_check_7_each_cname_points_at_a_lan_only_entry():
    assert check_7_each_cname_points_at_a_lan_only_entry(apex_cnames(), apex_apps(), public_names()) == []


def test_check_7_fails_on_purpose():
    apps = {TEST_NAME: entry("10.10.95.10"), "grafana": entry("10.10.95.10"),
            "jellyfin": entry("10.10.95.10", lan_only=False)}
    cnames = {"a": "missing", "b": "jellyfin", "c": "a", "grafana": TEST_NAME}
    assert check_7_each_cname_points_at_a_lan_only_entry(cnames, apps, set()) == [
        "a: its target missing is no entry of apex_apps",
        "b: its target jellyfin is not LAN-only",
        "c: its target a is a CNAME too",
        "grafana is a CNAME and an entry of apex_apps",
    ]
    assert check_7_each_cname_points_at_a_lan_only_entry({"d": TEST_NAME}, apps, {f"{TEST_NAME}.{APEX}"}) == [
        "d: its target apex-test has a public record"]
    assert check_7_each_cname_points_at_a_lan_only_entry({"d": TEST_NAME}, apps, set()) == []


def test_the_cname_probe_points_at_the_test_name_and_is_lan_only():
    """WS3 of effort 0016: cname-probe is a static CNAME to the test name on the
    router of site 1. It has no entry of its own, no public record and no
    Ingress, and the loop of apex_app_records writes it as a CNAME."""
    assert apex_cnames() == {CNAME_PROBE: TEST_NAME}
    assert CNAME_PROBE not in apex_apps()
    assert f"{CNAME_PROBE}.{APEX}" not in public_names()
    assert all(not host.startswith(f"{CNAME_PROBE}.") for hosts in hosts_of_both_sites().values() for host in hosts)
    assert apex_apps()[TEST_NAME]["lan_only"]
    assert CNAME_PROBE not in inventory.APEX_PROBES
