## ---------------------------------------------------------------------------------------------------------------------
## IMPORTS
## The rebuild of the state of this root: effort 0018 in tnwks-coe, issue
## https://github.com/iT3E/tnwks-ops/issues/3071. Each block adopts a live
## object at its address in modules/mikrotik. A plan only reads; the first
## apply writes the state.
##
## routeros_ids holds the import ID of each object, keyed by the resource of
## the module, then by the key of the instance ("this" for a resource with no
## for_each). An empty map imports nothing, so that resource plans a create
## and the plan gate fails the plan: it stays empty until the read-only print
## of the router fills it (task 6.3 of the effort). The IDs are the internal
## IDs of the print (*1A), or, for the system settings and the IP services, the
## ID that the provider (v1.99.1) reads back itself. They are not secret.
##
## Not here, because the provider has no import for them: routeros_ip_dns.this
## and the 3 routeros_move_items. Each plans a create, which plan-gate.toml
## allows. Remove this file after the second plan shows no changes.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  routeros_ids = {
    "routeros_routing_bgp_instance.this"                = {}
    "routeros_routing_filter_rule.bgp"                  = {}
    "restapi_object.bgp_connection"                     = {}
    "routeros_system_script.ddns"                       = {}
    "routeros_system_scheduler.ddns"                    = {}
    "routeros_ip_pool.dhcp"                             = {}
    "routeros_ip_dhcp_server.this"                      = {}
    "routeros_ip_dhcp_server_network.this"              = {}
    "routeros_ip_dhcp_server_lease.static"              = {}
    "routeros_ip_dns_record.static"                     = {}
    "routeros_ip_dns_record.site_lease"                 = {}
    "routeros_ip_dns_adlist.blocklists"                 = {}
    "routeros_system_ntp_client.this"                   = { this = "system.ntp.client" }
    "routeros_system_ntp_server.this"                   = { this = "system.ntp.server" }
    "routeros_ip_firewall_addr_list.this"               = {}
    "routeros_ip_firewall_filter.fasttrack_established" = {}
    "routeros_ip_firewall_filter.accept_established"    = {}
    "routeros_ip_firewall_filter.drop_invalid"          = {}
    "routeros_ip_firewall_filter.zone_accept"           = {}
    "routeros_ip_firewall_filter.zone_default"          = {}
    "routeros_ip_firewall_filter.forward_drop"          = {}
    "routeros_ip_firewall_filter.input_established"     = {}
    "routeros_ip_firewall_filter.input_drop_invalid"    = {}
    "routeros_ip_firewall_filter.input_mgmt"            = {}
    "routeros_ip_firewall_filter.input_mgmt_wireguard"  = {}
    "routeros_interface_list.lan"                       = {}
    "routeros_interface_list_member.lan"                = {}
    "routeros_interface_list_member.lan_native"         = {}
    "routeros_ip_firewall_filter.input_accept"          = {}
    "routeros_ip_firewall_filter.input_monitoring"      = {}
    "routeros_ip_firewall_filter.input_drop"            = {}
    "routeros_ip_firewall_connection_tracking.this"     = { this = "ip.firewall.connection.tracking" }
    "routeros_system_scheduler.heartbeat"               = {}
    "routeros_system_scheduler.version_line"            = {}
    "routeros_interface_bridge.lan"                     = {}
    "routeros_interface_bridge_port.lan"                = {}
    "routeros_interface_bridge_vlan.tagged"             = {}
    "routeros_interface_bridge_vlan.native"             = {}
    "routeros_ip_address.native"                        = {}
    "routeros_interface_vlan.svi"                       = {}
    "routeros_ip_address.svi"                           = {}
    "routeros_ip_address.svi_extra"                     = {}
    "routeros_ip_dhcp_client.wan"                       = {}
    "routeros_ip_route.upstream_default"                = {}
    "routeros_interface_list.zone"                      = {}
    "routeros_interface_list_member.zone"               = {}
    "routeros_interface_list_member.outside_wan"        = {}
    "routeros_ip_firewall_nat.dstnat"                   = {}
    "routeros_ip_firewall_nat.masquerade"               = {}
    "routeros_ip_route.static"                          = {}
    "routeros_ip_settings.this"                         = { this = "ip.settings" }
    "routeros_system_identity.this"                     = { this = "system.identity" }
    "routeros_system_clock.this"                        = { this = "system.clock" }
    "routeros_system_note.this"                         = { this = "system.note" }
    "routeros_system_logging_action.remote"             = {}
    "routeros_system_logging.remote"                    = {}
    "routeros_system_logging_action.version_line"       = {}
    "routeros_system_logging.version_line"              = {}
    "routeros_ip_service.ssh"                           = { this = "ssh" }
    "routeros_ip_service.disabled"                      = { telnet = "telnet", ftp = "ftp", www = "www", api = "api" }
    "routeros_ip_ssh_server.this"                       = { this = "ip.ssh" }
    "routeros_system_user.admin"                        = {}
    "routeros_system_user_sshkeys.admin"                = {}
    "routeros_system_user_group.monitoring"             = {}
    "routeros_system_user.monitoring"                   = {}
    "routeros_ip_service.api_ssl"                       = { this = "api-ssl" }
    "routeros_ip_traffic_flow.this"                     = { this = "ip.traffic-flow" }
    "routeros_ip_traffic_flow_target.collector"         = {}
    "routeros_interface_wireguard.this"                 = {}
    "routeros_ip_address.wireguard"                     = {}
    "routeros_interface_wireguard_peer.this"            = {}
  }
}

import {
  for_each = local.routeros_ids["routeros_routing_bgp_instance.this"]
  to       = module.mikrotik.routeros_routing_bgp_instance.this[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_routing_filter_rule.bgp"]
  to       = module.mikrotik.routeros_routing_filter_rule.bgp[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["restapi_object.bgp_connection"]
  to       = module.mikrotik.restapi_object.bgp_connection[each.key]
  id       = "/routing/bgp/connection/${each.value}"
}

import {
  for_each = local.routeros_ids["routeros_system_script.ddns"]
  to       = module.mikrotik.routeros_system_script.ddns[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_scheduler.ddns"]
  to       = module.mikrotik.routeros_system_scheduler.ddns[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_pool.dhcp"]
  to       = module.mikrotik.routeros_ip_pool.dhcp[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_dhcp_server.this"]
  to       = module.mikrotik.routeros_ip_dhcp_server.this[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_dhcp_server_network.this"]
  to       = module.mikrotik.routeros_ip_dhcp_server_network.this[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_dhcp_server_lease.static"]
  to       = module.mikrotik.routeros_ip_dhcp_server_lease.static[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_dns_record.static"]
  to       = module.mikrotik.routeros_ip_dns_record.static[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_dns_record.site_lease"]
  to       = module.mikrotik.routeros_ip_dns_record.site_lease[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_dns_adlist.blocklists"]
  to       = module.mikrotik.routeros_ip_dns_adlist.blocklists[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_ntp_client.this"]
  to       = module.mikrotik.routeros_system_ntp_client.this
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_ntp_server.this"]
  to       = module.mikrotik.routeros_system_ntp_server.this
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_addr_list.this"]
  to       = module.mikrotik.routeros_ip_firewall_addr_list.this[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.fasttrack_established"]
  to       = module.mikrotik.routeros_ip_firewall_filter.fasttrack_established[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.accept_established"]
  to       = module.mikrotik.routeros_ip_firewall_filter.accept_established
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.drop_invalid"]
  to       = module.mikrotik.routeros_ip_firewall_filter.drop_invalid
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.zone_accept"]
  to       = module.mikrotik.routeros_ip_firewall_filter.zone_accept[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.zone_default"]
  to       = module.mikrotik.routeros_ip_firewall_filter.zone_default[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.forward_drop"]
  to       = module.mikrotik.routeros_ip_firewall_filter.forward_drop
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.input_established"]
  to       = module.mikrotik.routeros_ip_firewall_filter.input_established
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.input_drop_invalid"]
  to       = module.mikrotik.routeros_ip_firewall_filter.input_drop_invalid
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.input_mgmt"]
  to       = module.mikrotik.routeros_ip_firewall_filter.input_mgmt[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.input_mgmt_wireguard"]
  to       = module.mikrotik.routeros_ip_firewall_filter.input_mgmt_wireguard[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_list.lan"]
  to       = module.mikrotik.routeros_interface_list.lan
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_list_member.lan"]
  to       = module.mikrotik.routeros_interface_list_member.lan[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_list_member.lan_native"]
  to       = module.mikrotik.routeros_interface_list_member.lan_native[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.input_accept"]
  to       = module.mikrotik.routeros_ip_firewall_filter.input_accept[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.input_monitoring"]
  to       = module.mikrotik.routeros_ip_firewall_filter.input_monitoring[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_filter.input_drop"]
  to       = module.mikrotik.routeros_ip_firewall_filter.input_drop
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_connection_tracking.this"]
  to       = module.mikrotik.routeros_ip_firewall_connection_tracking.this[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_scheduler.heartbeat"]
  to       = module.mikrotik.routeros_system_scheduler.heartbeat[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_scheduler.version_line"]
  to       = module.mikrotik.routeros_system_scheduler.version_line[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_bridge.lan"]
  to       = module.mikrotik.routeros_interface_bridge.lan
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_bridge_port.lan"]
  to       = module.mikrotik.routeros_interface_bridge_port.lan[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_bridge_vlan.tagged"]
  to       = module.mikrotik.routeros_interface_bridge_vlan.tagged[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_bridge_vlan.native"]
  to       = module.mikrotik.routeros_interface_bridge_vlan.native[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_address.native"]
  to       = module.mikrotik.routeros_ip_address.native[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_vlan.svi"]
  to       = module.mikrotik.routeros_interface_vlan.svi[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_address.svi"]
  to       = module.mikrotik.routeros_ip_address.svi[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_address.svi_extra"]
  to       = module.mikrotik.routeros_ip_address.svi_extra[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_dhcp_client.wan"]
  to       = module.mikrotik.routeros_ip_dhcp_client.wan
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_route.upstream_default"]
  to       = module.mikrotik.routeros_ip_route.upstream_default[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_list.zone"]
  to       = module.mikrotik.routeros_interface_list.zone[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_list_member.zone"]
  to       = module.mikrotik.routeros_interface_list_member.zone[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_list_member.outside_wan"]
  to       = module.mikrotik.routeros_interface_list_member.outside_wan[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_nat.dstnat"]
  to       = module.mikrotik.routeros_ip_firewall_nat.dstnat[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_firewall_nat.masquerade"]
  to       = module.mikrotik.routeros_ip_firewall_nat.masquerade[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_route.static"]
  to       = module.mikrotik.routeros_ip_route.static[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_settings.this"]
  to       = module.mikrotik.routeros_ip_settings.this
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_identity.this"]
  to       = module.mikrotik.routeros_system_identity.this
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_clock.this"]
  to       = module.mikrotik.routeros_system_clock.this
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_note.this"]
  to       = module.mikrotik.routeros_system_note.this
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_logging_action.remote"]
  to       = module.mikrotik.routeros_system_logging_action.remote[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_logging.remote"]
  to       = module.mikrotik.routeros_system_logging.remote[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_logging_action.version_line"]
  to       = module.mikrotik.routeros_system_logging_action.version_line[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_logging.version_line"]
  to       = module.mikrotik.routeros_system_logging.version_line[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_service.ssh"]
  to       = module.mikrotik.routeros_ip_service.ssh
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_service.disabled"]
  to       = module.mikrotik.routeros_ip_service.disabled[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_ssh_server.this"]
  to       = module.mikrotik.routeros_ip_ssh_server.this
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_user.admin"]
  to       = module.mikrotik.routeros_system_user.admin[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_user_sshkeys.admin"]
  to       = module.mikrotik.routeros_system_user_sshkeys.admin[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_user_group.monitoring"]
  to       = module.mikrotik.routeros_system_user_group.monitoring[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_system_user.monitoring"]
  to       = module.mikrotik.routeros_system_user.monitoring[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_service.api_ssl"]
  to       = module.mikrotik.routeros_ip_service.api_ssl[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_traffic_flow.this"]
  to       = module.mikrotik.routeros_ip_traffic_flow.this[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_traffic_flow_target.collector"]
  to       = module.mikrotik.routeros_ip_traffic_flow_target.collector[0]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_wireguard.this"]
  to       = module.mikrotik.routeros_interface_wireguard.this[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_ip_address.wireguard"]
  to       = module.mikrotik.routeros_ip_address.wireguard[each.key]
  id       = each.value
}

import {
  for_each = local.routeros_ids["routeros_interface_wireguard_peer.this"]
  to       = module.mikrotik.routeros_interface_wireguard_peer.this[each.key]
  id       = each.value
}
