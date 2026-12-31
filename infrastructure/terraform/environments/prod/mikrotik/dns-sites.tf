## ---------------------------------------------------------------------------------------------------------------------
## Site DNS records for internal ingress and services with their own BGP VIPs (docs/wsl/multi-site.md).
## RouterOS checks match_subdomain records before plain names. The module orders the most specific names first,
## so these entries override the internal.tnwks.us wildcard in locals.tf. The short TTL helps during switchovers.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  wsl02_lan_address = "10.10.91.112"

  # The shared VIPs of the internal ingress (docs/wsl/multi-site.md, site-tunnels.tf): announced by both sites over
  # BGP, each preferred by the site that runs its apps, taken over by the other while it doesn't announce it. Either
  # site's ingress serves every app deployed on both (global Services), so a switchover needs no DNS change.
  vip_wsl    = "10.10.95.10"  # homelab-wsl first
  vip_wsl_02 = "10.10.95.200" # homelab-wsl-02 first

  # Frontends deployed alongside the single-site web apps (app-vips.yaml in
  # the cluster overlay). Their DNS names survive moving the frontends.
  wsl_app_ingress_vips = {
    oauth2            = "10.10.95.12"
    frigate           = "10.10.95.13"
    zwave             = "10.10.95.14"
    obsidian-couchdb  = "10.10.95.15"
    blackbox-exporter = "10.10.95.16"
    hajimari          = "10.10.95.17"
  }
  unifi_inform_vip = "10.10.95.203"

  # Fencing leases (docs/wsl/multi-site.md, "Fencing"): per warm app, the site
  # fenced from writing it, or "none". Set it to the dead site BEFORE an
  # unplanned promote (bin/site-failover --promote refuses otherwise), and
  # back to "none" once that site's database has been rebuilt as a replica.
  site_leases = {
    mealie         = "none"
    transcriber    = "none"
    firefly        = "none"
    home-assistant = "none"
    grafana        = "none"
  }

  site_fixed_dns_records = {
    vip_hass = {
      name            = "hass.internal.tnwks.us"
      address         = local.vip_wsl
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl first): home-assistant"
    }
    vip_mqtt = {
      name            = "mqtt.internal.tnwks.us"
      address         = "10.10.95.11"
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl first): mosquitto"
    }
    vip_grafana = {
      name            = "grafana.internal.tnwks.us"
      address         = local.vip_wsl
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl first): grafana"
    }
    vip_grafana_embed = {
      name            = "grafana-embed.internal.tnwks.us"
      address         = local.vip_wsl
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl first): grafana (kiosk frames)"
    }
    vip_mealie_embed = {
      name            = "mealie-embed.internal.tnwks.us"
      address         = local.vip_wsl
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl first): mealie (kiosk frames)"
    }
    vip_firefly = {
      name            = "firefly.internal.tnwks.us"
      address         = local.vip_wsl
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl first): firefly"
    }
    # The host of the Ingress agents-household/openclaw (kubernetes/apps/ai/agents/household/agent/app/ingress.yaml).
    vip_agents = {
      name            = "agents.internal.tnwks.us"
      address         = local.vip_wsl
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl first): household agents Control UI"
    }
    # The host of the Ingress agents-infra/openclaw (kubernetes/apps/ai/agents/infra/agent/app/ingress.yaml).
    vip_infra_agents = {
      name            = "infra-agents.internal.tnwks.us"
      address         = local.vip_wsl
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl first): infra agent Control UI"
    }
    # The host of the Ingress agents-infra/openclaw-sandbox (kubernetes/apps/ai/agents/infra/agent/app/sandbox-ingress.yaml).
    vip_infra_agents_sandbox = {
      name            = "infra-agents-sandbox.internal.tnwks.us"
      address         = local.vip_wsl
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl first): infra agent dashboard widget sandbox"
    }
    # The host of the Ingress agents-household/openclaw-sandbox (kubernetes/apps/ai/agents/household/agent/app/sandbox-ingress.yaml).
    vip_agents_sandbox = {
      name            = "agents-sandbox.internal.tnwks.us"
      address         = local.vip_wsl
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl first): household agents dashboard widget sandbox"
    }
    wsl02_transcriber = {
      name            = "transcriber.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): transcriber"
    }
    wsl02_changedetection = {
      name            = "changedetection.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): changedetection"
    }
    wsl02_immich = {
      name            = "immich.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): immich"
    }
    wsl02_immichframe = {
      name            = "immichframe.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): immichframe"
    }
    wsl02_kitchen_screensaver = {
      name            = "kitchen-screensaver.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): kitchen-screensaver"
    }
    wsl02_unifi = {
      name            = "unifi.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): unifi"
    }
    wsl02_jellyfin = {
      name            = "jellyfin.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): jellyfin"
    }
    wsl02_qbittorrent = {
      name            = "qbittorrent.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): qbittorrent"
    }
    # The Control UI of the lab (agents-lab), which runs at site 2 only (docs/apps/agent-platform.md, "The lab").
    wsl02_lab_agents = {
      name            = "lab-agents.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): lab agents Control UI"
    }
    # The test version of the ski planner, which runs at site 2 only (docs/apps/ski-planner.md).
    wsl02_ski = {
      name            = "ski.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): ski planner"
    }
    # The preview site of the ski planner (docs/apps/ski-preview.md). Its code is not reviewed, so its name is outside
    # tnwks.us, where the browser would send it the cookie of the sign-in proxy.
    wsl02_ski_preview = {
      name            = "ski-preview.home.arpa"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): ski planner preview"
    }
    # The manager of Wazuh for the agents, on a VIP of its own (TCP 1517, not the ingress), as mqtt: the name and the
    # address are WAZUH_AGENTS_HOST and WAZUH_AGENTS_LB_ADDR of kubernetes/clusters/wsl-02/cluster-settings.yaml
    # (kubernetes/apps/security/wazuh/README.md; security/tests/test_wazuh_manifests.py checks that they match).
    vip_wazuh_dashboard = {
      name            = "wazuh.internal.tnwks.us"
      address         = local.vip_wsl_02
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 first): wazuh dashboard"
    }
    vip_wazuh_agents = {
      name            = "wazuh-agents.internal.tnwks.us"
      address         = "10.10.95.201"
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 only): wazuh agents, 1517"
    }
    vip_valheim = {
      name            = "valheim.internal.tnwks.us"
      address         = "10.10.95.202" # VALHEIM_LB_ADDR in kubernetes/clusters/wsl-02/cluster-settings.yaml
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "shared VIP (homelab-wsl-02 only): Valheim, UDP 2456-2457"
    }
    # Override the generated record while keeping its resource identity.
    unifi = {
      name    = "unifi"
      address = local.unifi_inform_vip
      type    = "A"
      ttl     = "5m"
      comment = "shared VIP for UniFi AP inform and STUN"
    }
  }

  # Names under the apex (effort 0016, docs/wsl/multi-site.md "Names under the apex"). One entry for each app
  # name, on one line: name = { address = <VIP of the app, or the site 1 address>, lan_only = <true or false> }.
  # An app with a VIP local reads its address from it (local.vip_wsl, local.wsl_app_ingress_vips["zwave"]).
  # lan_only adds the dummy AAAA, so a LAN-only name gets no NXDOMAIN for AAAA. The records are plain names, not
  # match_subdomain, so each answers its own name only. observability/tests/test_internal_dns_records.py holds the
  # rules of an entry.
  apex = "tnwks.us"

  apex_apps = {
    # The apps with sign-in of site 1. Pyrra is a UI of site 1: its address is the one of the internal wildcard.
    firefly = { address = local.vip_wsl, lan_only = true }
    frigate = { address = local.wsl_app_ingress_vips["frigate"], lan_only = true }
    grafana = { address = local.vip_wsl, lan_only = true }
    pyrra   = { address = "10.10.91.142", lan_only = true }
    zwave   = { address = local.wsl_app_ingress_vips["zwave"], lan_only = true }

    # The apps with sign-in of site 2, on its shared VIP.
    changedetection = { address = local.vip_wsl_02, lan_only = true }
    immich          = { address = local.vip_wsl_02, lan_only = true }
    transcriber     = { address = local.vip_wsl_02, lan_only = true }
    unifi           = { address = local.vip_wsl_02, lan_only = true }
    wazuh           = { address = local.vip_wsl_02, lan_only = true }

    # The apps with a public path too, so no dummy AAAA.
    agents         = { address = local.vip_wsl, lan_only = false }
    agents-sandbox = { address = local.vip_wsl, lan_only = false }
    hass           = { address = local.vip_wsl, lan_only = false }
    jellyfin       = { address = local.vip_wsl_02, lan_only = false }

    # The LAN-only apps of site 1. Alertmanager and Prometheus are UIs of site 1: their address is the one of the
    # internal wildcard (locals.tf), not a shared VIP.
    alertmanager      = { address = "10.10.91.142", lan_only = true }
    blackbox-exporter = { address = local.wsl_app_ingress_vips["blackbox-exporter"], lan_only = true }
    grafana-embed     = { address = local.vip_wsl, lan_only = true }
    hajimari          = { address = local.wsl_app_ingress_vips["hajimari"], lan_only = true }
    mealie-embed      = { address = local.vip_wsl, lan_only = true }
    obsidian-couchdb  = { address = local.wsl_app_ingress_vips["obsidian-couchdb"], lan_only = true }
    prometheus        = { address = "10.10.91.142", lan_only = true }

    # The test name of WS2 of effort 0016: it names no app and has no Ingress, so it is on NO_INGRESS of the
    # record test and never on APEX_PROBES. It goes when the checks of the owner pass (task 2.8).
    apex-test = { address = local.vip_wsl, lan_only = true }
  }

  # Static CNAMEs under the apex (WS3 of effort 0016): name = "<a LAN-only entry of apex_apps>", one on each line.
  # A CNAME is the only record of its name, so a resolver answers it for each query type, the HTTPS type too, and
  # the client then asks the LAN-only target, which has no public record. cname-probe names no app: it tests that
  # the router answers its CNAME for a type it holds no entry for (TXT, MX), and goes when the checks of the owner
  # pass. observability/tests/test_internal_dns_records.py (check 7) holds the rules of an entry.
  apex_cnames = {
    cname-probe = "apex-test"
  }

  apex_app_records = merge(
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
  )

  site_dns_records = merge(local.site_fixed_dns_records, local.apex_app_records, {
    for app, vip in merge(local.wsl_app_ingress_vips, {
      prowlarr = local.vip_wsl_02
      radarr   = local.vip_wsl_02
      sonarr   = local.vip_wsl_02
      }) : "vip_${replace(app, "-", "_")}" => {
      name            = "${app}.internal.tnwks.us"
      address         = vip
      type            = "A"
      ttl             = "5m"
      match_subdomain = true
      comment         = "internal ingress VIP for ${app}"
    }
  })
}
