## ---------------------------------------------------------------------------------------------------------------------
## MAIN
## Thin root module: modules/unifi holds the resources, this file the values,
## and secrets.sops.yaml everything that must stay out of a public repo.
##
## The values reproduce the pre-2026 setup as observed from outside the APs on
## 2026-11-01, after their old controller's database was lost. Where each value
## came from: docs/network/unifi.md.
##
## The SSID and the AP MAC addresses live in SOPS: an SSID or a BSSID (UniFi
## derives those from the MAC) is enough to find the house on a wardriving map.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  secrets = data.sops_file.secrets.data

  # Same key the router's admin account trusts (environments/prod/mikrotik).
  desktop_ssh_public_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIF6lX74KwH2/4FQHwIwKUHhsP9CxnvliHLKxcVPTLD2B"

  # The network of the WLAN clients. Its name is also the import ID of
  # unifi_network (imports.tf).
  client_network = {
    name = "unifi-frontend-910"
    vlan = 910
  }

  # Static addresses on unifi-mgmt-900, outside the router's DHCP pool
  # (10.10.90.100-200) so a freshly reset AP on a lease can't collide with one.
  # The old controller had them on .100-.102, inside the pool.
  #
  # Radios as observed on air, except Master's 2.4 GHz, which moved from
  # channel 1 to 11: it shared channel 1 with Kitchen. 5 GHz widths: Kitchen
  # measured at 40 MHz, the other two assumed to match.
  #
  # Rooms: the pre-2026 notes had Living Room and Master swapped. The UAP-HD on
  # SW03 GE0/0/12 is in the living room; the AC-Pro on GE0/0/1 is in the master
  # bedroom (confirmed on site 2026-11-01).
  #
  # Transmit power (2026-11-04 Wi-Fi analysis, in the vault under
  # homelab-refactor/wifi-tuning): Kitchen 5 GHz drops from max (22 dBm) to
  # medium so it overlaps Living Room less (clients ping-ponged between them,
  # and a static TV stuck to Kitchen at -73 dBm). Master 2.4 GHz goes from
  # auto (15 dBm) to high so the weak LIFX bulbs hear it better. Radios with
  # no tx_power_mode stay on the controller's auto.
  #
  # managed = false keeps an AP out of Terraform until it is pending or adopted,
  # so plans stay clean (CI applies on merge). Living Room's reset button broke
  # on 2026-11-01; it was reset by shorting the switch with the case open.
  all_access_points = {
    kitchen = {
      name    = "AP Kitchen" # SW03 GE0/0/0, UAP-AC-Pro-Gen2
      mac     = local.secrets["ap_kitchen_mac"]
      ip      = "10.10.90.11"
      ng      = { channel = "1", ht = 20 }
      na      = { channel = "40", ht = 40, tx_power_mode = "medium" }
      managed = true
    }
    master = {
      name    = "AP Master" # SW03 GE0/0/1, UAP-AC-Pro-Gen2
      mac     = local.secrets["ap_master_mac"]
      ip      = "10.10.90.12"
      ng      = { channel = "11", ht = 20, tx_power_mode = "high" }
      na      = { channel = "44", ht = 40 }
      managed = true
    }
    living_room = {
      name    = "AP Living Room" # SW03 GE0/0/12, UAP-HD
      mac     = local.secrets["ap_living_room_mac"]
      ip      = "10.10.90.13"
      ng      = { channel = "6", ht = 20 }
      na      = { channel = "149", ht = 40 }
      managed = true
    }
  }

  access_points = {
    for k, ap in local.all_access_points : k => {
      name = ap.name
      mac  = ap.mac
      ip   = ap.ip
      ng   = ap.ng
      na   = ap.na
    } if ap.managed
  }
}

module "unifi" {
  source = "../../../modules/unifi"

  # The controller upgrades AP firmware on its own at 03:00 (site-wide, no
  # per-AP option). They came in on 6.6.77; 6.8.2 (Feb 2026) was offered at
  # adoption. If an upgrade misbehaves on one AP, pin it by hand from the UI
  # (custom upgrade) and note it here.
  auto_upgrade      = true
  auto_upgrade_hour = 3

  device_ssh = {
    username = local.secrets["device_ssh_username"]
    password = local.secrets["device_ssh_password"]
    keys = [
      {
        name    = "it-pc01-wsl"
        type    = split(" ", local.desktop_ssh_public_key)[0]
        key     = split(" ", local.desktop_ssh_public_key)[1]
        comment = "WSL on the desktop"
      },
    ]
  }

  client_network = local.client_network

  wlan = {
    ssid       = local.secrets["wlan_ssid"]
    passphrase = local.secrets["wlan_passphrase"]
    # Pulls sticky 5 GHz clients off a distant AP, e.g. the TV that stayed on
    # Kitchen at -73 dBm after the 03:00 upgrade rebooted Living Room.
    roaming_assistant_5g_rssi = -73
  }

  management = {
    netmask   = "255.255.255.0"
    gateway   = "10.10.90.1"
    dns       = "10.10.90.1"
    dnssuffix = "tnwks.local"
  }

  access_points = local.access_points
}
