## ---------------------------------------------------------------------------------------------------------------------
## IMPORTS
## The rebuild of the state of this root: effort 0018 in tnwks-coe, issue
## https://github.com/iT3E/tnwks-ops/issues/3071. Each block adopts a live
## object at its address in modules/unifi. A plan only reads; the first apply
## writes the state. Each ID comes from this code or secrets.sops.yaml, in a
## form that the provider (v0.65.0) imports:
##
##   unifi_device   the MAC of the AP
##   unifi_network  name=<network name>
##   unifi_wlan     name=<SSID>
##   unifi_setting  the site name: the provider's default site, as the
##                  provider block sets no site
##
## Remove this file after the second plan shows no changes.
## ---------------------------------------------------------------------------------------------------------------------

import {
  for_each = local.access_points
  to       = module.unifi.unifi_device.ap[each.key]
  id       = each.value.mac
}

import {
  to = module.unifi.unifi_network.clients
  id = "name=${local.client_network.name}"
}

import {
  to = module.unifi.unifi_wlan.main
  id = "name=${local.secrets["wlan_ssid"]}"
}

import {
  to = module.unifi.unifi_setting.site
  id = "default"
}
