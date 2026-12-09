"""The parts of site 2 as Flux applies them (moved from
test_main_read_servers_site2.py, removed with the main agent on 2026-12-09)."""

import yaml
from test_ai_inventory import SITES, resource


def site_docs(site: str):
    entries = yaml.safe_load((SITES[site] / "kustomization.yaml").read_text())["resources"]
    for entry in entries:
        yield from resource((SITES[site] / entry).resolve())


def namespaces_of_site_2() -> set[str]:
    return {
        d["metadata"]["name"]
        for _, d in site_docs("homelab-wsl-02")
        if d.get("kind") == "Namespace" and d.get("apiVersion") == "v1"
    }
