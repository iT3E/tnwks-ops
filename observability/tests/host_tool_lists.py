"""The read and write tool lists of the host server (moved from
test_main_host_server.py, removed with the main agent on 2026-12-09)."""

READS = [
    "list-connections",
    "list-sessions",
    "read-command",
    "read-session-output",
    "sftp-download",
    "sftp-list",
]


WRITES = [
    "run-command",
    "privileged-command",
    "open-session",
    "close-session",
    "signal-process",
    "sftp-upload",
]


NEVER = ["reload-config", "sftp-download-file", "sftp-upload-file"]


READ_UNITS = [
    "tnwks-host-check.timer",
    "tnwks-gdrive-sync.timer",
    "tnwks-aruba-backup.timer",
    "tnwks-frr.service",
    "tnwks-site-routing.service",
]


READ_LIST = [
    "uptime",
    "free -m",
    "ps -eo comm,pcpu,pmem --sort=-pcpu",
    "df -h",
    "ip addr show",
    "ip route show",
    "ss -t -l -n",
    "uname -r",
    "systemctl status --no-pager --lines=0 " + " ".join(READ_UNITS),
]
