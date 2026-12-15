output "zone_id" {
  value = cloudflare_zone.zone.id
}

output "zone" {
  value = cloudflare_zone.zone.name
}

output "zone_setting_ids" {
  description = "Setting ids managed by cloudflare_zone_setting.this (used by the root module's import blocks)."
  value       = keys(local.zone_settings)
}

output "dns_record_lookup" {
  description = "Type, full name and content of each DNS record, by resource and instance key. The import blocks of the root find the live record IDs with them (effort 0018)."
  value = {
    dns_records = {
      for idx, entry in var.dns_entries : idx => {
        type    = entry.type
        name    = entry.name == var.domain || endswith(entry.name, ".${var.domain}") ? entry.name : "${entry.name}.${var.domain}"
        content = entry.value
      }
    }
    tunnel_ingress = {
      for idx in range(length(var.tunnel_public_hosts) > 0 ? 1 : 0) : idx => {
        type    = "CNAME"
        name    = "ingress.${var.domain}"
        content = "${var.tunnel_id}.cfargotunnel.com"
      }
    }
    tunnel_public = {
      for host in var.tunnel_public_hosts : host => {
        type    = "CNAME"
        name    = "${lookup(var.tunnel_host_names, host, host)}.${var.domain}"
        content = "ingress.${var.domain}"
      }
    }
  }
}
