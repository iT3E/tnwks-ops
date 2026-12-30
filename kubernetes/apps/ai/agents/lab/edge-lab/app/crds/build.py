"""Makes crds.json.xz: the CRDs of Envoy Gateway that the edge proxy lab
loads into its private API server. The descriptions go, the rules stay.

  git clone --depth 1 --branch v1.10.1 https://github.com/envoyproxy/gateway.git
  python3 build.py gateway           writes crds.json.xz
  python3 build.py gateway --check   compares it with the clone

One CRD per line. Read it with: xz -dc crds.json.xz"""

import json
import lzma
import pathlib
import sys

import yaml

WANTED = {
    "gateway.networking.k8s.io": ("gatewayclasses", "gateways", "httproutes", "referencegrants"),
    "gateway.envoyproxy.io": ("clienttrafficpolicies", "envoyextensionpolicies", "envoyproxies", "securitypolicies"),
}


def strip(node, names=False):
    """names: the keys of node are field names, so "description" is a field."""
    if isinstance(node, dict):
        return {
            key: strip(value, key == "properties" and not names)
            for key, value in node.items()
            if names or key != "description"
        }
    return [strip(item) for item in node] if isinstance(node, list) else node


def main():
    folder = pathlib.Path(sys.argv[1]) / "charts/gateway-crds-helm/templates"
    found = {}
    for path in [folder / "standard-gatewayapi-crds.yaml", *sorted(folder.glob("generated/*.yaml"))]:
        text = "\n".join(row for row in path.read_text().splitlines() if not row.lstrip().startswith("{{"))
        for doc in yaml.safe_load_all(text):
            if doc and doc["kind"] == "CustomResourceDefinition":
                found[doc["metadata"]["name"]] = strip(doc)
    names = [f"{plural}.{group}" for group, plurals in WANTED.items() for plural in plurals]
    lines = "".join(json.dumps(found[name], separators=(",", ":"), sort_keys=True) + "\n" for name in names)
    target = pathlib.Path(__file__).with_name("crds.json.xz")
    if "--check" in sys.argv:
        same = lzma.decompress(target.read_bytes()).decode() == lines
        sys.exit(0 if same else "crds.json.xz differs from the clone")
    target.write_bytes(lzma.compress(lines.encode(), preset=9))


if __name__ == "__main__":
    main()
