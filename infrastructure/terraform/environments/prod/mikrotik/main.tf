## ---------------------------------------------------------------------------------------------------------------------
## MAIN
## Thin root module. Everything structural lives in modules/mikrotik; everything
## site-specific is generated into locals.tf from the VyOS config, and secrets
## come from secrets.sops.yaml.
##
## No terraform.tfvars here on purpose: this repo's other root modules
## (environments/prod/aws, environments/prod/cloudflare,
## environments/bootstrap/aws-init) all inline their values and read secrets from
## SOPS. Same pattern, so `task mikrotik:plan` needs no -var-file. The one
## variable (variables.tf) is optional and only CI sets it.
## ---------------------------------------------------------------------------------------------------------------------

module "mikrotik" {
  source = "../../../modules/mikrotik"

  identity = local.identity
  domain   = local.domain
  timezone = local.timezone

  wan_interface       = local.wan_interface
  lan_trunk_interface = local.lan_trunk_interface
  bridge_name         = local.bridge_name
  bridge_ports        = local.bridge_ports

  # Out-of-band mgmt port (never bridged). The WAN port is the transit-10
  # zone, so VyOS's `X -> transit-10` internet-egress rules apply to it; that
  # zone's own VLAN (the retired EdgeRouter hop) is disabled, and there is no
  # fallback route (upstream_gateway is null).
  mgmt             = local.mgmt
  native_vlan      = local.native_vlan
  outside_zone     = local.outside_zone
  upstream_gateway = local.upstream_gateway

  vlans         = local.vlans
  static_routes = local.static_routes

  # The WSL site tunnels' lists, zone pairs and input accepts are hand-written
  # (site-tunnels.tf) and merged into the generated ones.
  address_lists = merge(local.address_lists, local.site_address_lists)
  port_lists    = local.port_lists
  zone_policies = merge(local.zone_policies, local.site_zone_policies)

  input_rules = merge(local.input_rules, local.site_input_rules)

  # EdgeRouter Lite consolidation. zone-lan scopes router services (DNS, NTP,
  # DHCP) to internal VLANs so they can never be answered on the WAN, which is
  # what the ERL got wrong. See docs/network/migration/edgerouter-discovery.md.
  lan_interface_lists = local.lan_interface_lists
  connection_tracking = local.connection_tracking

  # Dynamic DNS. The WireGuard client configs use this hostname as their
  # endpoint, so it is in the VPN critical path; see the module's ddns.tf.
  ddns            = local.ddns
  ddns_host       = data.sops_file.secrets.data["ddns_host"]
  ddns_domain     = data.sops_file.secrets.data["ddns_domain"]
  ddns_credential = data.sops_file.secrets.data["ddns_credential"]

  # Off-site heartbeat to healthchecks.io (check `sce-rtr01` in
  # environments/prod/healthchecks). The slug is public, the ping key is not.
  heartbeat     = {}
  heartbeat_url = "https://hc-ping.com/${data.sops_file.secrets.data["healthchecks_ping_key"]}/sce-rtr01"

  dstnat_rules             = local.dstnat_rules
  masquerade_out_interface = local.masquerade_out_interface

  # WAN top talkers for War Room alerts (tnwks-ops monitoring/flow-collector).
  # FastTrack off so traffic-flow sees bulk transfers; measure CPU under a
  # speed test after cutover before ever turning it back on.
  fasttrack = false
  flow_export = {
    collector_address = "10.10.91.142" # Windows host, relays udp/2055 into WSL
    src_address       = "10.10.91.1"
    # The WAN port: internet traffic, for per-client usage.
    interfaces = "ether1"
  }

  dns         = merge(local.dns, { static_records = merge(local.dns.static_records, local.site_dns_records) })
  site_leases = local.site_leases
  ntp         = local.ntp
  syslog      = local.syslog

  # The version line of the security platform to WSL-02 (homelab-wsl-02's
  # Windows host), which relays udp/6001 into its WSL distro and on to that
  # site's vector-aggregator (Design Doc 0004, section 5.5).
  version_line = {
    remote      = "10.10.91.112"
    src_address = "10.10.91.1"
  }

  # WireGuard private keys are injected from SOPS, never committed. The rest of
  # each listener (address, port, peers) is generated from the VyOS config, or
  # for the WSL site tunnels written in site-tunnels.tf.
  wireguard_interfaces = {
    for name, cfg in merge(local.wireguard_interfaces, local.site_wireguard_interfaces) : name => merge(cfg, {
      private_key = data.sops_file.secrets.data["wireguard_${name}_private_key"]
    })
  }

  # eBGP with the WSL sites' distro FRR over the site tunnels (site-tunnels.tf).
  bgp = local.site_bgp

  # VyOS interpolated the admin username from ${SSH_VYOS_USERNAME}, so it stays a
  # secret here too; only the public key material is generated into locals.tf.
  admin_username = data.sops_file.secrets.data["admin_username"]
  admin_password = data.sops_file.secrets.data["admin_password"]
  admin_ssh_keys = local.admin_ssh_keys

  # Read-only API account for mktxp (RouterOS metrics + DHCP lease names for
  # flow-collector), replacing the VyOS node-exporter.
  monitoring_username    = "mktxp"
  monitoring_source_list = local.monitoring_source_list
  monitoring_password    = data.sops_file.secrets.data["mktxp_password"]

  # Rotation table row 15 of effort 0018: the new account of the provider
  # login. The provider itself still reads routeros_username and
  # routeros_password (providers.tf) until a later change.
  service_account_username = data.sops_file.secrets.data["service_account_username"]
  service_account_password = data.sops_file.secrets.data["service_account_password"]
  provider_login_username  = data.sops_file.secrets.data["routeros_username"]
}
