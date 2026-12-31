"""Makes the CRD files of this folder: the CRDs of Envoy Gateway that the
edge proxy lab loads into its private API server.

  git clone --depth 1 --branch v1.10.1 https://github.com/envoyproxy/gateway.git
  python3 build.py gateway           writes the files
  python3 build.py gateway --check   compares them with the clone

Each file is one CRD, as text to read. It is smaller than the original:
- no description, and no served version that is not the stored one;
- no rule over more than one field (x-kubernetes-validations);
- a large field that no object of the lab sets takes any content.
What the lab sets keeps its types, defaults and limits. This program checks
each object of the lab against the full schema first."""

import json
import pathlib
import re
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import objects

WANTED = {
    "gateway.networking.k8s.io": ("gatewayclasses", "gateways", "httproutes", "referencegrants", "backendtlspolicies"),
    "gateway.envoyproxy.io": (
        "backendtrafficpolicies",
        "clienttrafficpolicies",
        "envoyextensionpolicies",
        "envoyproxies",
        "httproutefilters",
        "securitypolicies",
    ),
}
OPEN = "x-kubernetes-preserve-unknown-fields"
LARGE = 300  # Characters of JSON.


def strip(node, names=False):
    """names: the keys of node are field names, so "description" is a field."""
    if isinstance(node, dict):
        return {
            key: strip(value, key == "properties" and not names)
            for key, value in node.items()
            if names or key not in ("description", "x-kubernetes-validations")
        }
    return [strip(item) for item in node] if isinstance(node, list) else node


def opened(schema):
    if schema.get("type") == "object":
        return {"type": "object", OPEN: True}
    if schema.get("type") == "array":
        return {"type": "array", "items": opened(schema["items"])}
    return schema


def narrow(schema, values):
    """The schema, open where none of the values goes."""
    if len(json.dumps(schema)) <= LARGE:
        return schema
    if not values:
        return opened(schema)
    out = dict(schema)
    if "properties" in schema:
        out["properties"] = {
            name: narrow(part, [value[name] for value in values if name in value])
            for name, part in schema["properties"].items()
        }
    if "items" in schema:
        out["items"] = narrow(schema["items"], [item for value in values for item in value])
    return out


def faults(schema, value, where):
    """What the full schema has against a value."""
    if schema.get("x-kubernetes-int-or-string"):
        return [] if isinstance(value, (int, str)) else [f"{where}: no number or text"]
    kinds = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "number": (int, float)}
    kind = schema.get("type")
    if kind and (not isinstance(value, kinds[kind]) or (kind != "boolean" and isinstance(value, bool))):
        return [f"{where}: not of the type {kind}"]
    found = []
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{where}: {value!r} is not in {schema['enum']}")
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        found.append(f"{where}: {value!r} does not match {schema['pattern']}")
    for low, high, size in (
        ("minimum", "maximum", value),
        ("minLength", "maxLength", None),
        ("minItems", "maxItems", None),
    ):
        size = len(value) if size is None and isinstance(value, (str, list)) else size
        if isinstance(size, (int, float)) and not schema.get(low, size) <= size <= schema.get(high, size):
            found.append(f"{where}: {size} is outside {low} and {high}")
    if isinstance(value, dict):
        fields = schema.get("properties", {})
        found += [f"{where}: no {name}" for name in schema.get("required", []) if name not in value]
        for name, part in value.items():
            if name in fields:
                found += faults(fields[name], part, f"{where}.{name}")
            elif isinstance(schema.get("additionalProperties"), dict):
                found += faults(schema["additionalProperties"], part, f"{where}.{name}")
            elif not schema.get(OPEN):
                found.append(f"{where}: no field {name}")
    if isinstance(value, list):
        for index, part in enumerate(value):
            found += faults(schema["items"], part, f"{where}[{index}]")
    return found


def show(node, depth=0):
    """JSON with one line for each part that fits on it."""
    line = json.dumps(node, sort_keys=True)
    if len(line) + depth <= 118 or not isinstance(node, (dict, list)) or not node:
        return line
    space = " " * (depth + 1)
    if isinstance(node, dict):
        rows = [f"{space}{json.dumps(key)}: {show(node[key], depth + 1)}" for key in sorted(node)]
        return "{\n" + ",\n".join(rows) + "\n" + " " * depth + "}"
    return "[\n" + ",\n".join(space + show(item, depth + 1) for item in node) + "\n" + " " * depth + "]"


def main():
    folder = pathlib.Path(sys.argv[1]) / "charts/gateway-crds-helm/templates"
    used = objects.envoy_objects("a certificate") + [item for name in objects.BROKEN for item in objects.broken(name)]
    used += [*objects.guard_objects("192.0.2.1"), objects.newer_policy()]
    texts, wrong = {}, []
    for path in [folder / "standard-gatewayapi-crds.yaml", *sorted(folder.glob("generated/*.yaml"))]:
        text = "\n".join(row for row in path.read_text().splitlines() if not row.lstrip().startswith("{{"))
        for full in yaml.safe_load_all(text):
            if not full or full["kind"] != "CustomResourceDefinition":
                continue
            spec = full["spec"]
            if spec["names"]["plural"] not in WANTED.get(spec["group"], ()):
                continue
            version = next(item for item in spec["versions"] if item["storage"])
            api = f"{spec['group']}/{version['name']}"
            mine = [i for i in used if i["apiVersion"] == api and i["kind"] == spec["names"]["kind"]]
            schema = version["schema"]["openAPIV3Schema"]
            for item in mine:
                wrong += faults(
                    schema["properties"]["spec"], item["spec"], f"{item['kind']}/{item['metadata']['name']}"
                )
            slim = strip(full)
            version = next(item for item in slim["spec"]["versions"] if item["storage"])
            fields = version["schema"]["openAPIV3Schema"]["properties"]
            fields["spec"] = narrow(fields["spec"], [item["spec"] for item in mine])
            if "status" in fields:
                fields["status"] = opened(fields["status"])
            slim["spec"]["versions"] = [version]
            texts[f"{spec['names']['plural']}.json"] = show(slim) + "\n"
    missing = {f"{plural}.json" for plurals in WANTED.values() for plural in plurals} - texts.keys()
    if wrong or missing:
        sys.exit("\n".join([*wrong, *sorted(missing)]))
    if "--check" in sys.argv:
        old = {path.name: path.read_text() for path in HERE.glob("*.json")}
        sys.exit(0 if old == texts else "the files differ from the clone")
    for name, text in texts.items():
        (HERE / name).write_text(text)


if __name__ == "__main__":
    main()
