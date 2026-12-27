#!/usr/bin/env bash
# Prepares a Home Assistant config directory: makes sure the UI-owned include
# files exist, and installs the pinned custom integrations and frontend cards.
#
# Runs as the home-assistant init container against the /config PVC, and in
# .github/workflows/home-assistant.yaml against a scratch copy of config/ so
# check_config sees the same integrations. Versions come from the environment
# (pinned, with Renovate comments, in helmrelease.yaml):
#   HASS_OIDC_AUTH_VERSION        christiaangoossens/hass-oidc-auth
#   FRIGATE_INTEGRATION_VERSION   blakeblackshear/frigate-hass-integration
#   ADVANCED_CAMERA_CARD_VERSION  dermotduffy/advanced-camera-card
#   KIOSK_MODE_VERSION            NemesisRE/kiosk-mode
#   XIAOMI_MAP_EXTRACTOR_VERSION  PiotrMachowski/Home-Assistant-custom-components-Xiaomi-Cloud-Map-Extractor
#   XIAOMI_VACUUM_MAP_CARD_VERSION PiotrMachowski/lovelace-xiaomi-vacuum-map-card
#   PACIFIC_POWER_VERSION        nkcx/ha-pacific-power
#   VOICE_SATELLITE_VERSION      jxlarrea/voice-satellite-card-integration
#   HA_MCP_TOOLS_VERSION         homeassistant-ai/ha-mcp (custom_components/ha_mcp_tools)
#
# Each install records its version in a .tnwks-version file and is skipped
# when that already matches, so a plain restart needs no network.
#
# HTTP_TRUSTED_PROXIES (comma-separated CIDRs): the reverse proxies HA trusts
# for X-Forwarded-For. Since 2026.x HA keeps its HTTP settings in
# .storage/http (YAML is imported once, then ignored), so this adds any
# missing CIDR there before HA starts. It only adds: a proxy set in the UI
# stays.
set -euo pipefail

config="${1:-/config}"

# The UI automation/script/scene editors write these; configuration.yaml
# includes them, so they must exist (as empty lists/maps) on a fresh volume.
[[ -e "${config}/automations.yaml" ]] || echo "[]" >"${config}/automations.yaml"
[[ -e "${config}/scripts.yaml" ]] || echo "{}" >"${config}/scripts.yaml"
[[ -e "${config}/scenes.yaml" ]] || echo "[]" >"${config}/scenes.yaml"

# Trusted proxies: every site's pod network, where ingress-nginx runs. HA
# isn't running yet, so editing its store is safe; a fresh volume has no
# store until HA's first start, and the next start fills it in.
if [[ -n "${HTTP_TRUSTED_PROXIES:-}" && -f "${config}/.storage/http" ]]; then
    python3 - "${config}/.storage/http" "${HTTP_TRUSTED_PROXIES}" <<'EOF'
import json, os, sys, tempfile

path, want = sys.argv[1], [c.strip() for c in sys.argv[2].split(",") if c.strip()]
with open(path) as f:
    store = json.load(f)
changed = []
for key in ("stable", "pending"):
    conf = (store.get("data") or {}).get(key)
    if not conf:
        continue
    have = conf.get("trusted_proxies") or []
    missing = [c for c in want if c not in have]
    if missing:
        conf["trusted_proxies"] = have + missing
        changed.append(f"{key}: +{','.join(missing)}")
    if not conf.get("use_x_forwarded_for"):
        conf["use_x_forwarded_for"] = True
        changed.append(f"{key}: use_x_forwarded_for")
if not changed:
    print("trusted proxies: already set")
    sys.exit(0)
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".http.")
with os.fdopen(fd, "w") as f:
    json.dump(store, f, indent=2)
os.chmod(tmp, os.stat(path).st_mode & 0o777)
os.replace(tmp, path)
print("trusted proxies: " + "; ".join(changed))
EOF
fi

# install <name> <version> <destination dir> <url> <subpath in archive>
# Downloads <url> (.zip or .tar.gz), and replaces <destination dir> with the
# archive's <subpath> ("." for the archive root). A plain .js <url> is a
# single-file card: it lands in <destination dir> under its own name (subpath ".").
install() {
    local name="$1" version="$2" dest="$3" url="$4" subpath="$5"
    if [[ "$(cat "${dest}/.tnwks-version" 2>/dev/null)" == "${version}" ]]; then
        echo "${name} ${version}: already installed"
        return
    fi
    echo "${name} ${version}: installing from ${url}"
    local work
    work="$(mktemp -d)"
    curl -fsSL --retry 3 --retry-all-errors -o "${work}/archive" "${url}"
    mkdir "${work}/x"
    case "${url}" in
        *.zip) unzip -q "${work}/archive" -d "${work}/x" ;;
        *.tar.gz) tar -xzf "${work}/archive" -C "${work}/x" ;;
        *.js) cp "${work}/archive" "${work}/x/$(basename "${url}")" ;;
        *) echo "unsupported archive: ${url}" >&2; return 1 ;;
    esac
    # GitHub source tarballs wrap everything in <repo>-<version>/.
    local root="${work}/x"
    if [[ "${url}" == */archive/refs/tags/* ]]; then
        root="$(find "${work}/x" -mindepth 1 -maxdepth 1 -type d)"
    fi
    [[ -d "${root}/${subpath}" ]] || { echo "${name}: ${subpath} not in archive" >&2; return 1; }
    rm -rf "${dest}"
    mkdir -p "$(dirname "${dest}")"
    cp -r "${root}/${subpath}" "${dest}"
    # Preserve a repository-root license when installing an archive subfolder.
    if [[ -f "${root}/LICENSE" && ! -e "${dest}/LICENSE" ]]; then
        cp "${root}/LICENSE" "${dest}/LICENSE"
    fi
    echo "${version}" >"${dest}/.tnwks-version"
    rm -rf "${work}"
}

install auth_oidc "${HASS_OIDC_AUTH_VERSION}" \
    "${config}/custom_components/auth_oidc" \
    "https://github.com/christiaangoossens/hass-oidc-auth/releases/download/${HASS_OIDC_AUTH_VERSION}/hass-oidc-auth.zip" \
    .

install frigate "${FRIGATE_INTEGRATION_VERSION}" \
    "${config}/custom_components/frigate" \
    "https://github.com/blakeblackshear/frigate-hass-integration/archive/refs/tags/${FRIGATE_INTEGRATION_VERSION}.tar.gz" \
    custom_components/frigate

install pacific_power "${PACIFIC_POWER_VERSION}" \
    "${config}/custom_components/pacific_power" \
    "https://github.com/nkcx/ha-pacific-power/archive/refs/tags/${PACIFIC_POWER_VERSION}.tar.gz" \
    custom_components/pacific_power

install advanced-camera-card "${ADVANCED_CAMERA_CARD_VERSION}" \
    "${config}/www/advanced-camera-card" \
    "https://github.com/dermotduffy/advanced-camera-card/releases/download/${ADVANCED_CAMERA_CARD_VERSION}/advanced-camera-card.zip" \
    dist

install kiosk-mode "${KIOSK_MODE_VERSION}" \
    "${config}/www/kiosk-mode" \
    "https://github.com/NemesisRE/kiosk-mode/releases/download/${KIOSK_MODE_VERSION}/kiosk-mode.js" \
    .

install xiaomi_cloud_map_extractor "${XIAOMI_MAP_EXTRACTOR_VERSION}" \
    "${config}/custom_components/xiaomi_cloud_map_extractor" \
    "https://github.com/PiotrMachowski/Home-Assistant-custom-components-Xiaomi-Cloud-Map-Extractor/releases/download/${XIAOMI_MAP_EXTRACTOR_VERSION}/xiaomi_cloud_map_extractor.zip" \
    .

# The Map Extractor asks the vacuum for its state every 10 s on the event loop
# of HA. A vacuum that is off does not answer, so each poll froze all of HA for
# the 5 s timeout (2026-12-26). Run both calls in a thread, as the upstream pull
# request 769 does. A release with the fix, or with other code there, stops this
# script (CI runs it too): then remove or adapt this step.
python3 - "${config}/custom_components/xiaomi_cloud_map_extractor/connector" <<'EOF'
import pathlib, sys

root = pathlib.Path(sys.argv[1])
for name, old, new in (
    ("__init__.py", "if self._should_get_map():",
     "if await asyncio.to_thread(self._should_get_map):"),
    ("vacuums/vacuum_roborock.py", "map_name = self._vacuum.map()[0]  # todo async",
     "map_name = (await asyncio.to_thread(self._vacuum.map))[0]"),
):
    path = root / name
    text = path.read_text()
    if new in text:
        print(f"map extractor {name}: already patched")
        continue
    if text.count(old) != 1:
        sys.exit(f"map extractor {name}: the code to patch is not there; see the comment in prepare-config.sh")
    path.write_text("import asyncio\n" + text.replace(old, new))
    print(f"map extractor {name}: patched")
EOF

install xiaomi-vacuum-map-card "${XIAOMI_VACUUM_MAP_CARD_VERSION}" \
    "${config}/www/xiaomi-vacuum-map-card" \
    "https://github.com/PiotrMachowski/lovelace-xiaomi-vacuum-map-card/releases/download/${XIAOMI_VACUUM_MAP_CARD_VERSION}/xiaomi-vacuum-map-card.js" \
    .

# The release asset holds the component itself, with its wake word models.
install voice_satellite "${VOICE_SATELLITE_VERSION}" \
    "${config}/custom_components/voice_satellite" \
    "https://github.com/jxlarrea/voice-satellite-card-integration/releases/download/${VOICE_SATELLITE_VERSION}/voice-satellite-card.zip" \
    .

# The ha-mcp release has no asset of the component: take it from the tag's
# source tarball. It must be of the release of the ha-mcp image.
install ha_mcp_tools "${HA_MCP_TOOLS_VERSION}" \
    "${config}/custom_components/ha_mcp_tools" \
    "https://github.com/homeassistant-ai/ha-mcp/archive/refs/tags/${HA_MCP_TOOLS_VERSION}.tar.gz" \
    custom_components/ha_mcp_tools
