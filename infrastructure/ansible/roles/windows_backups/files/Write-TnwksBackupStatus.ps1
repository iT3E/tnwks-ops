<#
.SYNOPSIS
The status of the backups of the WSL distro, for windows_exporter.

.DESCRIPTION
Managed by tnwks-ops (role windows_backups). The SYSTEM task
tnwks-backup-status runs this script each hour and at boot. After each run
that succeeds, each backup timer of the distro (role wsl_backups) writes the
file .last-success in each folder it wrote, below the host folder of the
backups. This script reads when each of those files was written, and writes
one series for each folder to the textfile collector:

  tnwks_backup_last_success_timestamp_seconds{backup="<folder>"}

The value is 0 for a folder with no such file (or a link in its place), and
never later than now. The alert DesktopBackupStale fires when it is over 36
hours ago (docs/operations/backups.md). The script reads only the time of the
file, never what is in it, and changes nothing else.
#>
[CmdletBinding()]
param(
    # The host folder of the backups.
    [Parameter(Mandatory)][string]$Root,
    # The folders below it, joined by ';', with '/' between their parts.
    [Parameter(Mandatory)][string]$Folders,
    [Parameter(Mandatory)][string]$TextfileDir,
    [Parameter(Mandatory)][string]$FileName,
    # The time of now, in Unix seconds; for the tests.
    [long]$Now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
)
$ErrorActionPreference = 'Stop'

function Get-TnwksLastSuccess([string]$Folder, [long]$Now) {
    $path = $Root
    foreach ($part in $Folder.Split('/')) { $path = Join-Path $path $part }
    $item = Get-Item -LiteralPath (Join-Path $path '.last-success') -Force -ErrorAction SilentlyContinue
    if ($null -eq $item -or $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        return [long]0
    }
    [Math]::Min([DateTimeOffset]::new($item.LastWriteTimeUtc).ToUnixTimeSeconds(), $Now)
}

$name = 'tnwks_backup_last_success_timestamp_seconds'
$text = New-Object Text.StringBuilder
[void]$text.Append("# HELP $name When the backup that writes this folder of the host folder of the backups last succeeded (its .last-success file), 0 for never.`n")
[void]$text.Append("# TYPE $name gauge`n")
foreach ($folder in @($Folders.Split(';') | Where-Object { $_ })) {
    if ($folder -notmatch '^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$') { throw "Not a folder name: $folder" }
    [void]$text.Append(('{0}{{backup="{1}"}} {2}' -f $name, $folder, (Get-TnwksLastSuccess $folder $Now)) + "`n")
}

# Next to its place, then in place in one step: the exporter reads only names
# that end in .prom, so it never reads half a file. UTF-8 with no byte order
# mark, and LF.
$final = Join-Path $TextfileDir $FileName
$partial = "$final.partial"
[IO.File]::WriteAllText($partial, $text.ToString(), (New-Object Text.UTF8Encoding $false))
if (Test-Path -LiteralPath $final) {
    [IO.File]::Replace($partial, $final, [NullString]::Value)
} else {
    [IO.File]::Move($partial, $final)
}
