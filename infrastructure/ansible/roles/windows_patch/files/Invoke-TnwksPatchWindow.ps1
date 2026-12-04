<#
.SYNOPSIS
The window of Windows patching on one host (docs/operations/windows-patching.md).
It runs as SYSTEM, as the tasks that the role windows_patch registers.

.DESCRIPTION
Modes:
  window   The window task, at the local start of a staged request. The
           precheck, the download, the install, the drain, and the first
           restart. A dry run stops after the download.
  resume   The boot task. Only while the window-open marker exists: waits
           until Windows ends its update work, restarts again while Windows
           needs it (at most max_boots), then the check and the restore.
  plan     The plan task. Searches the updates that the host offers and
           writes the offered list. It installs, downloads and changes
           nothing else.
  status   The hourly task. Counts the installs of the last 35 days that are
           in no approved list (the Defender client apart, the Store
           installs apart), keeps the titles of the first 10 of them, marks a
           request that expired with no start, and writes the textfile with
           the version of WSL.
  restore  The restore mode of the workflow. Refuses while a window holds the
           lock or the window or resume task runs. Enables the drained tasks,
           starts the keepalive task (it starts WSL with no elevation), and
           removes the marker.

The executor installs only the updates of the request, by update ID and
revision, through the Windows Update Agent, and the WSL MSI only with the
SHA-256 of the request. A request that is not valid, has expired, or names a
window id that an earlier window used stops the window before any change.
It never starts a process in the distro: SYSTEM's wsl.exe does not see it,
and WSL stops through the stop task of the account that owns the distro.

Exit 0: done, dry run, or nothing to do. Exit 3: a stop with nothing changed
(aborted, expired, refused). Exit 1: failed.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('window', 'resume', 'plan', 'status', 'restore')][string]$Mode,
    [Parameter(Mandatory)][string]$Config
)
$ErrorActionPreference = 'Stop'

$TnwksRequestVersion = 1
$TnwksConfigVersion = 1
$TnwksStates = @('armed', 'prechecking', 'downloading', 'installing', 'draining', 'restarting', 'resuming', 'verifying',
    'restoring', 'done', 'failed', 'aborted', 'dry-run', 'expired')
# At most 10 updates in one request (Design Doc 0008, Appendix C).
$TnwksMaxUpdates = 10
$TnwksTerminal = @('done', 'failed', 'aborted', 'dry-run', 'expired')
# The installs of the Defender client: definitions, the platform, and the
# image updates. They stay outside the approved lists (Design Doc 0008, 4.1.2).
$TnwksDefenderKbs = @('KB2267602', 'KB4052623', 'KB915597')
# The titles of the installs that status.json and the textfile name: for the
# unapproved installs and for the Store installs, the first 10 distinct titles,
# newest first, each 120 characters at most.
$TnwksTitleCap = 10
$TnwksTitleLength = 120

# Windows PowerShell 5.1 has an extra Count on System.Array, so ConvertTo-Json
# writes an array it gets wrapped as {"value": [...], "Count": n}. PowerShell 7
# has no such type data.
if ($PSVersionTable.PSVersion.Major -lt 6) { Remove-TypeData -TypeName System.Array -ErrorAction SilentlyContinue }

$cfg = Get-Content -LiteralPath $Config -Raw -Encoding UTF8 | ConvertFrom-Json
if ($cfg.version -ne $TnwksConfigVersion) { throw "the config has version $($cfg.version), not $TnwksConfigVersion" }
$drain = Get-Content -LiteralPath $cfg.drain_file -Raw -Encoding UTF8 | ConvertFrom-Json
if ($drain.version -ne $TnwksConfigVersion) { throw "the drain list has version $($drain.version), not $TnwksConfigVersion" }

# --- Text, time and files -------------------------------------------------------------

# Windows PowerShell 5.1 keeps a date in JSON as text, PowerShell 7 makes a
# DateTime of it. Each read takes the text in the one form of the contract.
function ConvertTo-TnwksText($Value, [string]$Format) {
    if ($Value -is [datetime]) {
        if ($Format -eq 'utc') { return $Value.ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss'Z'") }
        if ($Format -eq 'date') { return $Value.ToString('yyyy-MM-dd') }
        # PowerShell 7 makes a local DateTime of a time with an offset: the
        # same moment, in the offset of the host.
        return ([DateTimeOffset]$Value).ToString("yyyy-MM-dd'T'HH:mm:sszzz", [Globalization.CultureInfo]::InvariantCulture)
    }
    if ($null -eq $Value) { return $null }
    "$Value"
}

function Get-TnwksNow { [datetime]::Now }
function Get-TnwksUtcNow { [datetime]::UtcNow }
function Format-TnwksUtc([datetime]$Moment) { $Moment.ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss'Z'") }
function ConvertTo-TnwksUnix([datetime]$Moment) {
    [int64][math]::Floor(($Moment.ToUniversalTime() - [datetime]::new(1970, 1, 1, 0, 0, 0, [DateTimeKind]::Utc)).TotalSeconds)
}
# A local time of the request: the clock time and the UTC offset of the host
# on that date (2026-12-10T03:00:00-08:00).
function ConvertFrom-TnwksLocal([string]$Text) {
    [DateTimeOffset]::ParseExact($Text, "yyyy-MM-dd'T'HH:mm:sszzz", [Globalization.CultureInfo]::InvariantCulture,
        [Globalization.DateTimeStyles]::None)
}
function ConvertFrom-TnwksUtc([string]$Text) {
    [datetime]::ParseExact($Text, "yyyy-MM-dd'T'HH:mm:ss'Z'", [Globalization.CultureInfo]::InvariantCulture,
        [Globalization.DateTimeStyles]::AssumeUniversal -bor [Globalization.DateTimeStyles]::AdjustToUniversal)
}

# One line, flushed to disk before the call returns.
function Write-TnwksLine([string]$Path, [string]$Text) {
    $bytes = (New-Object Text.UTF8Encoding $false).GetBytes($Text + "`r`n")
    $stream = New-Object IO.FileStream($Path, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush($true)
    } finally { $stream.Dispose() }
}

# A whole file, flushed to disk, then renamed over the old one.
function Write-TnwksFile([string]$Path, [string]$Text) {
    $temp = "$Path.new"
    $bytes = (New-Object Text.UTF8Encoding $false).GetBytes($Text)
    $stream = New-Object IO.FileStream($temp, [IO.FileMode]::Create, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try {
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush($true)
    } finally { $stream.Dispose() }
    Move-Item -LiteralPath $temp -Destination $Path -Force
}

function Write-TnwksJson([string]$Path, $Value) { Write-TnwksFile $Path ($Value | ConvertTo-Json -Depth 8) }
function Read-TnwksJson([string]$Path) { Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json }

$script:LogFile = Join-Path $cfg.state_dir 'executor.log'
function Write-Log([string]$Text) {
    Write-TnwksLine $script:LogFile ('{0} {1} {2}' -f (Format-TnwksUtc (Get-TnwksUtcNow)), $Mode, $Text)
}

# --- The lock -----------------------------------------------------------------------

# A file that the executor holds open with no share while a window, a resume
# or a restore runs. A second run can not open it.
function Enter-TnwksLock {
    try {
        $script:Lock = [IO.File]::Open($cfg.lock_file, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
        return $true
    } catch [IO.IOException] { return $false }
}
function Exit-TnwksLock { if ($script:Lock) { $script:Lock.Dispose(); $script:Lock = $null } }

# The lock for the window and the resume: the status run may hold it for a
# moment (each hour, and after a boot), so they try again every
# $TnwksLockWaitStep seconds, up to lock_wait_seconds of the config, before
# they refuse.
$TnwksLockWaitStep = 2
function Enter-TnwksLockWait([string]$Who) {
    $max = [int]$cfg.lock_wait_seconds
    $waited = 0
    while (-not (Enter-TnwksLock)) {
        if ($waited -ge $max) { return $false }
        Write-Log "$Who waits for the lock: $waited of $max seconds"
        Start-Sleep -Seconds $TnwksLockWaitStep
        $waited += $TnwksLockWaitStep
    }
    $true
}

# --- The request ----------------------------------------------------------------------

# The digest of the plan (the contract of the plan script of the workflow):
# the SHA-256 of ASCII lines, each ended by one LF, no BOM:
#   tnwks-windows-patch-plan 1
#   update <update_id> <revision> <kb>     each update, in the order of the request
#   wsl <version> <msi_sha256>             or: wsl none
# The order is the order of the request: no sort, so no compare of text.
function Get-TnwksPlanDigest($Updates, $Wsl) {
    $culture = [Globalization.CultureInfo]::InvariantCulture
    $text = New-Object Text.StringBuilder
    [void]$text.Append("tnwks-windows-patch-plan 1`n")
    foreach ($u in @($Updates | Where-Object { $null -ne $_ })) {
        [void]$text.Append(('update {0} {1} {2}' -f "$($u.update_id)", ([int64]$u.revision).ToString($culture), "$($u.kb)") + "`n")
    }
    if ($null -eq $Wsl) { [void]$text.Append("wsl none`n") }
    else { [void]$text.Append(('wsl {0} {1}' -f "$($Wsl.version)", "$($Wsl.msi_sha256)") + "`n") }
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $hash = $sha.ComputeHash([Text.Encoding]::ASCII.GetBytes($text.ToString())) } finally { $sha.Dispose() }
    -join ($hash | ForEach-Object { $_.ToString('x2') })
}

function Test-TnwksWhole($Value) { (($Value -is [int]) -or ($Value -is [long])) -and -not ($Value -is [bool]) }

function Test-TnwksWindowId([string]$Id) { $Id -cmatch '^\d{4}-\d{2}-\d{2}-\d{1,20}$' }
function Get-TnwksWindowDir([string]$Id) { Join-Path (Join-Path $cfg.state_dir 'windows') $Id }
function Test-TnwksUsedId([string]$Id) { Test-Path -LiteralPath (Get-TnwksWindowDir $Id) }

# Each rule of the request (Appendix C of the Design Doc). Empty when the
# request is valid, else the first rule that it breaks. -Expired gives
# 'expired' when the only fault is the start deadline.
function Get-TnwksRequestFault($Req, [datetime]$NowLocal, [datetime]$NowUtc) {
    # NowLocal is kept for the callers; each compare of time is in UTC.
    if ($null -eq $Req) { return 'no request' }
    if (-not (Test-TnwksWhole $Req.version) -or $Req.version -ne $TnwksRequestVersion) { return "the request has version $($Req.version), not $TnwksRequestVersion" }
    if ("$($Req.host_key)" -cne "$($cfg.host_key)") { return 'the request is for another host' }
    $id = "$($Req.window_id)"
    if (-not (Test-TnwksWindowId $id)) { return 'the window id is not <date>-<run id>' }
    if ("$($Req.run_id)" -notmatch '^\d{1,20}$' -or -not $id.EndsWith("-$($Req.run_id)")) { return 'the window id does not end with the run id' }
    if (-not "$($Req.approver)".Trim()) { return 'the request names no approver' }
    $notBefore = ConvertTo-TnwksText $Req.not_before_local 'local'
    $deadline = ConvertTo-TnwksText $Req.start_deadline_local 'local'
    $hardEnd = ConvertTo-TnwksText $Req.marker_hard_end_utc 'utc'
    try {
        $nb = ConvertFrom-TnwksLocal $notBefore
        $dl = ConvertFrom-TnwksLocal $deadline
        $he = ConvertFrom-TnwksUtc $hardEnd
    } catch { return 'a time of the request is not in the form of the contract' }
    foreach ($t in @($nb, $dl)) {
        if ([TimeZoneInfo]::Local.GetUtcOffset($t.UtcDateTime) -ne $t.Offset) { return 'a local time of the request has another offset than the host' }
    }
    if ($id.Substring(0, 10) -ne $nb.ToString('yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture)) { return 'the window id does not start with the local date of the start' }
    # The limits of a request (contracts-B2.md, the limits table): the plan
    # script applies the same.
    if (($dl - $nb).TotalMinutes -ne 60) { return 'the start deadline is not one hour after the start' }
    if (($he - $nb.UtcDateTime).TotalMinutes -ne 360) { return 'the hard end of the marker is not 6 hours after the start' }
    if (-not (Test-TnwksWhole $Req.max_boots) -or $Req.max_boots -lt 1 -or $Req.max_boots -gt [int]$cfg.max_boots) { return "max_boots is not 1 to $($cfg.max_boots)" }
    # stop or end on a host with the session check (site 1), null elsewhere.
    if ($cfg.session_check) { if ("$($Req.session)" -cnotin @('stop', 'end')) { return 'session is not stop or end' } }
    elseif ($null -ne $Req.session) { return 'session is set for a host with no session check' }
    if ($Req.dry_run -isnot [bool]) { return 'dry_run is not true or false' }
    $updates = @($Req.updates)
    if ($null -eq $Req.updates) { $updates = @() }
    $cap = [Math]::Min([int]$cfg.max_updates, $TnwksMaxUpdates)
    if ($updates.Count -gt $cap) { return "the request lists more than $cap updates" }
    $ids = @{}
    foreach ($u in $updates) {
        if ("$($u.update_id)" -cnotmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$') { return 'an update id is not a lowercase GUID' }
        if ($ids.ContainsKey("$($u.update_id)")) { return 'an update is listed twice' }
        $ids["$($u.update_id)"] = $true
        if (-not (Test-TnwksWhole $u.revision) -or $u.revision -lt 1 -or $u.revision -gt [int]::MaxValue) { return 'a revision is not a whole number from 1 to 2147483647' }
        if ("$($u.kb)" -cnotmatch '^KB[0-9]{6,8}$') { return 'a KB is not KB and its number' }
        if (-not "$($u.classification)".Trim()) { return 'an update has no classification' }
        if ((ConvertTo-TnwksText $u.release_date 'date') -notmatch '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') { return 'a release date is not YYYY-MM-DD' }
    }
    $wsl = $Req.wsl
    if ($null -ne $wsl) {
        if ("$($wsl.version)" -notmatch '^\d+(\.\d+){1,3}$') { return 'the WSL version is not a version' }
        if (-not "$($wsl.url)".StartsWith("$($cfg.wsl_url_prefix)", [StringComparison]::Ordinal) -or "$($wsl.url)" -notmatch '\.msi$') { return 'the WSL MSI is not from the release page of WSL' }
        if ("$($wsl.msi_sha256)" -cnotmatch '^[0-9a-f]{64}$') { return 'the WSL SHA-256 is not 64 lowercase hex' }
    }
    # An empty list: only a dry run, which opens and closes the marker and
    # installs nothing (it tests the executor when the host offers nothing).
    if ($updates.Count -eq 0 -and $null -eq $wsl -and $Req.dry_run -ne $true) { return 'the request lists nothing to install' }
    if ("$($Req.plan_digest)" -cne (Get-TnwksPlanDigest $updates $wsl)) { return 'the digest is not the digest of the list' }
    if ($NowUtc -lt $nb.UtcDateTime.AddMinutes(-5)) { return 'the window starts before the start time of the request' }
    if ($NowUtc -gt $dl.UtcDateTime) { return 'expired' }
    if ($NowUtc -ge $he) { return 'expired' }
    ''
}

# --- The host: reads and actions, each on its own so a test can replace it ------------

function Get-TnwksUpdateSession {
    $session = New-Object -ComObject Microsoft.Update.Session
    $session.ClientApplicationID = 'tnwks-patch'
    $session
}

# The one update of an id and a revision, or null.
function Find-TnwksUpdate([string]$Id, [int64]$Revision) {
    $searcher = (Get-TnwksUpdateSession).CreateUpdateSearcher()
    $found = $searcher.Search("UpdateID='$Id' and RevisionNumber=$Revision")
    if ($found.Updates.Count -ne 1) { return $null }
    $found.Updates.Item(0)
}

# Each listed update, checked: its id, its revision and its KB, and not a driver.
function Get-TnwksListedUpdates($Updates) {
    $out = @()
    foreach ($u in @($Updates | Where-Object { $null -ne $_ })) {
        $found = Find-TnwksUpdate "$($u.update_id)" ([int64]$u.revision)
        if ($null -eq $found) { throw "the update $($u.kb) ($($u.update_id) revision $($u.revision)) is not offered" }
        if ("$($found.Identity.UpdateID)" -ne "$($u.update_id)" -or [int64]$found.Identity.RevisionNumber -ne [int64]$u.revision) {
            throw "Windows Update gave another update for $($u.kb)"
        }
        $kbs = @($found.KBArticleIDs | ForEach-Object { "KB$_" })
        if ($kbs -notcontains "$($u.kb)") { throw "the update $($u.update_id) does not name $($u.kb)" }
        if ([int]$found.Type -ne 1) { throw "the update $($u.kb) is not a software update" }
        $out += [pscustomobject]@{ listed = $u; update = $found }
    }
    $out
}

function New-TnwksUpdateCollection($Listed) {
    $coll = New-Object -ComObject Microsoft.Update.UpdateColl
    foreach ($item in @($Listed | Where-Object { $null -ne $_ })) {
        if (-not $item.update.EulaAccepted) { $item.update.AcceptEula() }
        [void]$coll.Add($item.update)
    }
    $coll
}

# 2 succeeded, 3 succeeded with errors (OperationResultCode, wuapi.h).
function Invoke-TnwksDownload($Listed) {
    if (@($Listed | Where-Object { $null -ne $_ }).Count -eq 0) { return @() }
    $downloader = (Get-TnwksUpdateSession).CreateUpdateDownloader()
    $downloader.Updates = New-TnwksUpdateCollection $Listed
    $result = $downloader.Download()
    $codes = @()
    for ($i = 0; $i -lt @($Listed | Where-Object { $null -ne $_ }).Count; $i++) { $codes += [int]$result.GetUpdateResult($i).ResultCode }
    $codes
}

function Invoke-TnwksInstall($Listed) {
    if (@($Listed | Where-Object { $null -ne $_ }).Count -eq 0) { return @() }
    $installer = (Get-TnwksUpdateSession).CreateUpdateInstaller()
    $installer.Updates = New-TnwksUpdateCollection $Listed
    $result = $installer.Install()
    $codes = @()
    for ($i = 0; $i -lt @($Listed | Where-Object { $null -ne $_ }).Count; $i++) { $codes += [int]$result.GetUpdateResult($i).ResultCode }
    $codes
}

function Test-TnwksInstalled($Update) {
    $searcher = (Get-TnwksUpdateSession).CreateUpdateSearcher()
    $found = $searcher.Search("UpdateID='$($Update.update_id)' and RevisionNumber=$([int64]$Update.revision) and IsInstalled=1")
    $found.Updates.Count -eq 1
}

function Test-TnwksRestartPending {
    if ((New-Object -ComObject Microsoft.Update.SystemInfo).RebootRequired) { return $true }
    foreach ($key in @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending',
            'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired')) {
        if (Test-Path -LiteralPath $key) { return $true }
    }
    $false
}

function Test-TnwksUpdateBusy {
    if ((New-Object -ComObject Microsoft.Update.Installer).IsBusy) { return $true }
    [bool](Get-Process -Name TiWorker -ErrorAction SilentlyContinue)
}

# Whether a user session is on the host (console or remote).
$TnwksSessionSource = @'
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Runtime.InteropServices;
public static class TnwksPatchSessions {
    [DllImport("wtsapi32.dll", SetLastError = true)]
    static extern bool WTSEnumerateSessionsW(IntPtr server, int reserved, int version, out IntPtr info, out int count);
    [DllImport("wtsapi32.dll", SetLastError = true)]
    static extern bool WTSQuerySessionInformationW(IntPtr server, int session, int infoClass, out IntPtr buffer, out int bytes);
    [DllImport("wtsapi32.dll")]
    static extern void WTSFreeMemory(IntPtr memory);
    [StructLayout(LayoutKind.Sequential)]
    struct SessionInfo { public int SessionId; public IntPtr WinStationName; public int State; }
    static string Query(int session, int infoClass) {
        IntPtr buffer; int bytes;
        if (!WTSQuerySessionInformationW(IntPtr.Zero, session, infoClass, out buffer, out bytes)) throw new Win32Exception(Marshal.GetLastWin32Error());
        try { return Marshal.PtrToStringUni(buffer); } finally { WTSFreeMemory(buffer); }
    }
    public static int Count() {
        IntPtr info; int count;
        if (!WTSEnumerateSessionsW(IntPtr.Zero, 0, 1, out info, out count)) throw new Win32Exception(Marshal.GetLastWin32Error());
        int users = 0;
        try {
            int size = Marshal.SizeOf(typeof(SessionInfo));
            for (int i = 0; i < count; i++) {
                SessionInfo s = (SessionInfo)Marshal.PtrToStructure(new IntPtr(info.ToInt64() + i * size), typeof(SessionInfo));
                if (!String.IsNullOrEmpty(Query(s.SessionId, 5))) users++;
            }
        } finally { WTSFreeMemory(info); }
        return users;
    }
}
'@
function Test-TnwksUserSession {
    if (-not ('TnwksPatchSessions' -as [type])) { Add-Type -TypeDefinition $TnwksSessionSource }
    [TnwksPatchSessions]::Count() -gt 0
}

# The compute systems that run on the host, as window step 7 of the move reads
# them: the same code, word for word, as Compact-WslVhdxSystem.ps1
# (security/tests/test_windows_patch_executor.py).
# --- BEGIN compute systems (word for word from Invoke-TnwksMoveWindow.ps1)
$TnwksHcsSource = @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
public static class TnwksHcs {
    [DllImport("computecore.dll", ExactSpelling = true)]
    static extern IntPtr HcsCreateOperation(IntPtr context, IntPtr callback);
    [DllImport("computecore.dll", ExactSpelling = true, CharSet = CharSet.Unicode)]
    static extern int HcsEnumerateComputeSystems(string query, IntPtr operation);
    [DllImport("computecore.dll", ExactSpelling = true)]
    static extern int HcsWaitForOperationResult(IntPtr operation, uint timeoutMs, out IntPtr resultDocument);
    [DllImport("computecore.dll", ExactSpelling = true)]
    static extern void HcsCloseOperation(IntPtr operation);
    [DllImport("kernel32.dll")]
    static extern IntPtr LocalFree(IntPtr h);
    public static string Enumerate() {
        IntPtr op = HcsCreateOperation(IntPtr.Zero, IntPtr.Zero);
        if (op == IntPtr.Zero) throw new InvalidOperationException("HcsCreateOperation gave no operation");
        try {
            int hr = HcsEnumerateComputeSystems(null, op);
            if (hr != 0) throw new Win32Exception(hr, "HcsEnumerateComputeSystems: 0x" + hr.ToString("x8"));
            IntPtr doc;
            hr = HcsWaitForOperationResult(op, 60000, out doc);
            try {
                string text = doc == IntPtr.Zero ? null : Marshal.PtrToStringUni(doc);
                if (hr != 0) throw new Win32Exception(hr, "HcsWaitForOperationResult: 0x" + hr.ToString("x8") + " " + text);
                return text;
            } finally { if (doc != IntPtr.Zero) LocalFree(doc); }
        } finally { HcsCloseOperation(op); }
    }
}
'@

function Get-TnwksComputeSystem {
    if (-not ('TnwksHcs' -as [type])) { Add-Type -TypeDefinition $TnwksHcsSource }
    $text = [TnwksHcs]::Enumerate()
    if ("$text".Trim() -notmatch '^\[') { throw 'the Host Compute Service gave no list of its compute systems' }
    # Into a variable first: Windows PowerShell 5.1 writes a JSON array to
    # the pipeline as one object; from a variable, the pipeline takes each.
    $systems = ConvertFrom-Json $text
    @($systems | Where-Object { $null -ne $_ })
}
# --- END compute systems

function Get-TnwksWslVersion {
    if (-not (Test-Path -LiteralPath $cfg.wsl_binary)) { return '' }
    "$([Diagnostics.FileVersionInfo]::GetVersionInfo($cfg.wsl_binary).FileVersion)".Trim()
}

function Get-TnwksOsBuild {
    $cv = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    '{0}.{1}' -f $cv.CurrentBuild, $cv.UBR
}

function Get-TnwksBootTime { ([datetime](Get-CimInstance -ClassName Win32_OperatingSystem).LastBootUpTime).ToUniversalTime() }

function Get-TnwksMemoryBytes { [int64](Get-CimInstance -ClassName Win32_ComputerSystem).TotalPhysicalMemory }

function Get-TnwksServiceState([string]$Name) {
    $service = Get-Service -Name $Name -ErrorAction SilentlyContinue
    if (-not $service) { return 'missing' }
    "$($service.Status)"
}

function Start-TnwksService([string]$Name) { Start-Service -Name $Name }

function Save-TnwksMsi([string]$Url, [string]$Path) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $Url -OutFile $Path -UseBasicParsing
}

function Get-TnwksSha256([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }

# 0 done, 3010 done with a restart (msiexec).
function Install-TnwksMsi([string]$Path, [string]$Log) {
    $p = Start-Process -FilePath 'msiexec.exe' -ArgumentList @('/i', "`"$Path`"", '/qn', '/norestart', '/l*v', "`"$Log`"") -Wait -PassThru
    [int]$p.ExitCode
}

# The restart, with a message that names the window id. A planned restart for
# an operating system hotfix (p:2:17).
function Restart-TnwksHost([string]$Message) {
    & shutdown.exe /r /t 15 /d p:2:17 /c $Message
    if ($LASTEXITCODE -ne 0) { throw "shutdown.exe ended with $LASTEXITCODE" }
}

function Get-TnwksTask([string]$Name) { Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue }

# The end of a dry run: the window task loses its trigger and is disabled, as
# the role registers it with no request. An update of the definition
# (TASK_UPDATE) leaves this run of the task as it is.
function Clear-TnwksWindowTrigger {
    $service = New-Object -ComObject Schedule.Service
    $service.Connect()
    $folder = $service.GetFolder('\')
    $definition = $folder.GetTask($cfg.window_task).Definition
    $definition.Triggers.Clear()
    $definition.Settings.Enabled = $false
    # 4 TASK_UPDATE; 5 TASK_LOGON_SERVICE_ACCOUNT. The user is SYSTEM by
    # name: called by SYSTEM with no user, no password and logon type 5, the
    # call fails with 0x80070534 (ITaskFolder::RegisterTaskDefinition, Remarks).
    [void]$folder.RegisterTaskDefinition($cfg.window_task, $definition, 4, 'SYSTEM', $null, 5)
}

# The staged request goes (its copy stays in the folder of the window), then the trigger.
# It never throws: a file that another reader holds, or a refused update of
# the task, is logged, and the next hosts apply clears what is left.
function Clear-TnwksRequest {
    try {
        if (Test-Path -LiteralPath $cfg.request_file) { Remove-Item -LiteralPath $cfg.request_file -Force }
        Write-TnwksWindowLog 'the staged request is cleared'
    } catch { Write-TnwksWindowLog "the staged request is not cleared: $($_.Exception.Message)" }
    try { Clear-TnwksWindowTrigger; Write-TnwksWindowLog 'the trigger of the window task is cleared' }
    catch { Write-TnwksWindowLog "the trigger of the window task is not cleared: $($_.Exception.Message); the next hosts apply clears it" }
}
function Test-TnwksTaskEnabled([string]$Name) { [bool](Get-TnwksTask $Name).Settings.Enabled }

function Wait-TnwksTaskEnd([string]$Task, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    do {
        Start-Sleep -Seconds 2
        $state = "$((Get-ScheduledTask -TaskName $Task).State)"
    } while ($state -eq 'Running' -and (Get-Date) -lt $deadline)
    if ($state -eq 'Running') { throw "$Task still runs after $Seconds seconds" }
    $result = (Get-ScheduledTaskInfo -TaskName $Task).LastTaskResult
    if ($result -ne 0) { throw "$Task ended with $result" }
}

function Wait-TnwksNoComputeSystem([int]$Reads) {
    for ($read = 1; $read -le $Reads; $read++) {
        $systems = @(Get-TnwksComputeSystem)
        if ($systems.Count -eq 0) { return }
        Start-Sleep -Seconds 2
    }
    throw "$($systems.Count) compute system(s) still run after $Reads reads"
}

# --- The window: its state, its log, its result --------------------------------------

function Write-TnwksWindowLog([string]$Text) {
    if ($script:WindowDir) { Write-TnwksLine (Join-Path $script:WindowDir 'window.log') ('{0} {1} {2}' -f (Format-TnwksUtc (Get-TnwksUtcNow)), $Mode, $Text) }
    Write-Log $Text
}

function Save-TnwksState { Write-TnwksJson (Join-Path $script:WindowDir 'state.json') $script:St }

function Set-TnwksState([string]$State, [string]$Why = '') {
    $script:St.state = $State
    $script:St.updated_utc = Format-TnwksUtc (Get-TnwksUtcNow)
    Save-TnwksState
    Write-TnwksWindowLog ("state $State" + $(if ($Why) { ": $Why" } else { '' }))
    Write-TnwksTextfile
}

function Read-TnwksMarker {
    if (-not (Test-Path -LiteralPath $cfg.marker_file)) { return $null }
    $m = Read-TnwksJson $cfg.marker_file
    [pscustomobject]@{ window_id = "$($m.window_id)"; hard_end_utc = (ConvertTo-TnwksText $m.hard_end_utc 'utc') }
}

function Write-TnwksMarker($Req) {
    Write-TnwksJson $cfg.marker_file ([ordered]@{ version = 1; window_id = "$($Req.window_id)"
            opened_utc = (Format-TnwksUtc (Get-TnwksUtcNow)); hard_end_utc = (ConvertTo-TnwksText $Req.marker_hard_end_utc 'utc') })
    $script:MarkerAt = Get-TnwksUtcNow
    Write-TnwksWindowLog 'marker written'
    # The textfile shows the open window from now, whatever state comes next.
    try { Write-TnwksTextfile } catch { Write-TnwksWindowLog "the textfile is not written: $($_.Exception.Message)" }
}

# Whether the hard end of the marker passed: from then on, no drain, no
# install and no restart (the host play already fails the host).
function Test-TnwksPastHardEnd {
    (Get-TnwksUtcNow) -ge (ConvertFrom-TnwksUtc (ConvertTo-TnwksText $script:Req.marker_hard_end_utc 'utc'))
}

function Remove-TnwksMarker {
    if (Test-Path -LiteralPath $cfg.marker_file) { Remove-Item -LiteralPath $cfg.marker_file -Force }
    Write-TnwksWindowLog 'marker removed'
    try { Write-TnwksTextfile } catch { Write-TnwksWindowLog "the textfile is not written: $($_.Exception.Message)" }
}

function Read-TnwksLastResult {
    $path = Join-Path $cfg.state_dir 'last-result.json'
    if (Test-Path -LiteralPath $path) { Read-TnwksJson $path } else { $null }
}

# The last count of the status (status.json), or $null before the first.
function Read-TnwksStatus {
    $path = Join-Path $cfg.state_dir 'status.json'
    if (Test-Path -LiteralPath $path) { Read-TnwksJson $path } else { $null }
}

# The kept titles of a list: no null, no empty title, each title once, at most
# $TnwksTitleCap of them.
function Select-TnwksTitles($Titles) {
    @($Titles | Where-Object { $null -ne $_ } | ForEach-Object { Format-TnwksTitle "$_" } |
        Where-Object { $_ } | Select-Object -Unique | Select-Object -First $TnwksTitleCap)
}

# The version of WSL for the textfile: the file version of the WSL service,
# 'none' when it has none (no file, or no version in it), and $null when the
# read fails, so that a failed read writes no series and shows no change.
function Get-TnwksWslLabel {
    try { $v = "$(Get-TnwksWslVersion)".Trim() } catch { return $null }
    if (-not $v) { return 'none' }
    Format-TnwksTitle $v
}

# A title as status.json and a label keep it: no control character, no space
# at either end, and $TnwksTitleLength characters at most (not half of a pair).
function Format-TnwksTitle([string]$Title) {
    $t = ("$Title" -replace '[\x00-\x1f\x7f]', ' ').Trim()
    if ($t.Length -gt $TnwksTitleLength) {
        $cut = $TnwksTitleLength
        if ([char]::IsHighSurrogate($t[$cut - 1])) { $cut-- }
        $t = $t.Substring(0, $cut).TrimEnd()
    }
    $t
}

# A label value in the text format: a backslash, a double quote and a line
# feed are escaped.
function ConvertTo-TnwksLabelValue([string]$Value) {
    "$Value".Replace('\', '\\').Replace('"', '\"').Replace("`n", '\n')
}

# The version of WSL in the textfile as it is, before this run writes it: the
# last version that Prometheus can have read. $null with no textfile, or no
# version in it.
function Read-TnwksTextfileWsl {
    $path = Join-Path $cfg.textfile_dir $cfg.textfile_name
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    $m = [regex]::Match([IO.File]::ReadAllText($path), '(?m)^tnwks_windows_patch_wsl_version_info\{version="((?:[^"\\]|\\.)*)"\} 1$')
    if (-not $m.Success) { return $null }
    # The escapes of a label value, back: \n is a line feed, \x is x.
    [regex]::Replace($m.Groups[1].Value, '\\(.)', { param($e) if ($e.Groups[1].Value -ceq 'n') { "`n" } else { $e.Groups[1].Value } })
}

# Whether WSL changed since the textfile was written last: both versions are
# known (a version, or none), and they differ. A missing last version, or a
# read of WSL that failed, is no change.
function Test-TnwksWslChanged($Before, $Now) {
    [bool]("$Before" -and "$Now" -and "$Before" -cne "$Now")
}

# The textfile: counts and states (Appendix E), the titles of the unapproved
# installs that the count holds, so the alert can name them, the Store installs
# apart, and the version of WSL. $Status is the last status.json, or $null.
function Format-TnwksTextfile([bool]$Open, [string]$State, $Last, $Status, $Wsl) {
    $lines = New-Object System.Collections.Generic.List[string]
    function Add-Family([string]$Name, [string]$Help, [string[]]$Series) {
        $lines.Add("# HELP $Name $Help")
        $lines.Add("# TYPE $Name gauge")
        foreach ($s in $Series) { $lines.Add($s) }
    }
    $n = { param($v) if ($null -eq $v) { 0 } else { [int64]$v } }
    Add-Family 'tnwks_windows_patch_window_open' 'Whether the window-open marker of a patch window exists: 1 yes, 0 no.' @("tnwks_windows_patch_window_open $([int]$Open)")
    Add-Family 'tnwks_windows_patch_state' 'The last state of the patch window: 1 for that state, 0 for the others.' @(
        $TnwksStates | ForEach-Object { 'tnwks_windows_patch_state{{state="{0}"}} {1}' -f $_, [int]($_ -eq $State) })
    Add-Family 'tnwks_windows_patch_last_end_timestamp_seconds' 'The end of the last patch window, Unix seconds; 0 before the first.' @("tnwks_windows_patch_last_end_timestamp_seconds $(& $n $Last.ended_unix)")
    Add-Family 'tnwks_windows_patch_last_done_timestamp_seconds' 'The end of the last patch window that ended done, Unix seconds; 0 before the first.' @("tnwks_windows_patch_last_done_timestamp_seconds $(& $n $Last.done_unix)")
    foreach ($count in @('approved', 'installed', 'failed', 'skipped')) {
        Add-Family "tnwks_windows_patch_updates_$count" "The updates $count in the last patch window." @("tnwks_windows_patch_updates_$count $(& $n $Last."updates_$count")")
    }
    Add-Family 'tnwks_windows_patch_boots' 'The boots of the last patch window.' @("tnwks_windows_patch_boots $(& $n $Last.boots)")
    Add-Family 'tnwks_windows_patch_outage_seconds' 'From the drain to the end of the restore of the last patch window.' @("tnwks_windows_patch_outage_seconds $(& $n $Last.outage_seconds)")
    Add-Family 'tnwks_windows_patch_unapproved_installs' 'Installs of the last 35 days in no approved list, apart from the Defender client and the Store.' @("tnwks_windows_patch_unapproved_installs $(& $n $Status.unapproved_installs)")
    # One series for each title; none while no title is kept.
    $named = @(Select-TnwksTitles $Status.unapproved_titles)
    if ($named.Count) {
        Add-Family 'tnwks_windows_patch_unapproved_install_info' "The titles of the installs that tnwks_windows_patch_unapproved_installs counts, newest first, at most $($TnwksTitleCap): 1 for each." @(
            $named | ForEach-Object { 'tnwks_windows_patch_unapproved_install_info{{title="{0}"}} 1' -f (ConvertTo-TnwksLabelValue $_) })
    }
    Add-Family 'tnwks_windows_patch_store_installs' 'Installs of the last 35 days from the Microsoft Store service, in no approved list.' @("tnwks_windows_patch_store_installs $(& $n $Status.store_installs)")
    $store = @(Select-TnwksTitles $Status.store_titles)
    if ($store.Count) {
        Add-Family 'tnwks_windows_patch_store_install_info' "The titles of the installs that tnwks_windows_patch_store_installs counts, newest first, at most $($TnwksTitleCap): 1 for each." @(
            $store | ForEach-Object { 'tnwks_windows_patch_store_install_info{{title="{0}"}} 1' -f (ConvertTo-TnwksLabelValue $_) })
    }
    # One series: the version of WSL, 'none' with no WSL. None when the read failed.
    if ($Wsl) {
        Add-Family 'tnwks_windows_patch_wsl_version_info' 'The installed version of WSL (the file version of the WSL service), or none: 1.' @(
            'tnwks_windows_patch_wsl_version_info{{version="{0}"}} 1' -f (ConvertTo-TnwksLabelValue $Wsl))
    }
    ($lines -join "`n") + "`n"
}

# A request waits: its window id is valid and unused, and no window is open.
function Test-TnwksArmed {
    if (Test-Path -LiteralPath $cfg.marker_file) { return $false }
    $req = Read-TnwksRequestFile
    $null -ne $req -and (Test-TnwksWindowId "$($req.window_id)") -and -not (Test-TnwksUsedId "$($req.window_id)")
}

function Write-TnwksTextfile {
    $last = Read-TnwksLastResult
    $state = if ($script:St) { $script:St.state } elseif (Test-TnwksArmed) { 'armed' } elseif ($last) { "$($last.state)" } else { '' }
    $text = Format-TnwksTextfile (Test-Path -LiteralPath $cfg.marker_file) $state $last (Read-TnwksStatus) (Get-TnwksWslLabel)
    $final = Join-Path $cfg.textfile_dir $cfg.textfile_name
    $partial = "$final.partial"
    [IO.File]::WriteAllText($partial, $text, (New-Object Text.UTF8Encoding $false))
    if (Test-Path -LiteralPath $final) { [IO.File]::Replace($partial, $final, [NullString]::Value) }
    else { [IO.File]::Move($partial, $final) }
}

# The end of a window: its result, in its folder and as the last result
# (state\last-result.json). A window that ended done also writes
# state\last-done.json: the installed list that the soak of the other host
# reads (the plan script of the workflow).
function Complete-TnwksWindow([string]$State, [string]$Why) {
    $now = Get-TnwksUtcNow
    $st = $script:St
    $approved = @($script:Req.updates | Where-Object { $null -ne $_ }).Count
    $outage = 0
    if ($st.drain_started_utc) { $outage = [int64]($now - (ConvertFrom-TnwksUtc (ConvertTo-TnwksText $st.drain_started_utc 'utc'))).TotalSeconds }
    $last = Read-TnwksLastResult
    $result = [ordered]@{
        version = 1; window_id = $st.window_id; state = $State; reason = $Why
        dry_run = [bool]$script:Req.dry_run; approver = "$($script:Req.approver)"; run_id = "$($script:Req.run_id)"
        updates_approved = $approved; updates_installed = [int]$st.installed; updates_failed = [int]$st.failed
        updates_skipped = [math]::Max(0, $approved - [int]$st.installed - [int]$st.failed)
        boots = [int]$st.boots; outage_seconds = $outage
        ended_utc = (Format-TnwksUtc $now); ended_unix = (ConvertTo-TnwksUnix $now)
        done_unix = $(if ($State -eq 'done') { ConvertTo-TnwksUnix $now } elseif ($last) { [int64]$last.done_unix } else { 0 })
        approved_update_ids = @($script:Req.updates | Where-Object { $null -ne $_ } | ForEach-Object { "$($_.update_id)" })
    }
    Write-TnwksJson (Join-Path $script:WindowDir 'result.json') $result
    Write-TnwksJson (Join-Path $cfg.state_dir 'last-result.json') $result
    if ($State -eq 'done') {
        Write-TnwksJson (Join-Path $cfg.state_dir 'last-done.json') ([ordered]@{
                version = 1; window_id = $st.window_id; state = 'done'; ended_utc = (Format-TnwksUtc $now)
                installed = @($script:Req.updates | Where-Object { $null -ne $_ } | ForEach-Object {
                        [ordered]@{ update_id = "$($_.update_id)"; revision = [int64]$_.revision; kb = "$($_.kb)" } }) })
    }
    Set-TnwksState $State $Why
}

# --- The drain and the restore -------------------------------------------------------

function Stop-TnwksWsl {
    Start-ScheduledTask -TaskName $drain.stop_task
    Wait-TnwksTaskEnd $drain.stop_task 180
    Wait-TnwksNoComputeSystem 60
    Write-TnwksWindowLog 'no compute system runs'
}

# Disables each task of the drain list, the WSL service task first, then
# stops WSL. The names that were enabled are saved before the first disable,
# so the restore enables them, and only them.
function Invoke-TnwksDrain {
    $enabled = @($drain.disable | Where-Object { (Get-TnwksTask $_) -and (Test-TnwksTaskEnabled $_) })
    $script:St.drained = @($enabled)
    $script:St.drain_started_utc = Format-TnwksUtc (Get-TnwksUtcNow)
    Save-TnwksState
    foreach ($t in @($drain.disable)) {
        if (-not (Get-TnwksTask $t)) { Write-TnwksWindowLog "task $t is not there"; continue }
        if (Test-TnwksTaskEnabled $t) { Disable-ScheduledTask -TaskName $t | Out-Null }
        Stop-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
        if (Test-TnwksTaskEnabled $t) { throw "$t does not read disabled" }
        Write-TnwksWindowLog "task $t disabled"
    }
    Stop-TnwksWsl
}

# The drained state, again: each task of the list disabled, no compute
# system. A task that came back is disabled again, and WSL is stopped again.
function Assert-TnwksDrained([string]$When) {
    $back = @($drain.disable | Where-Object { (Get-TnwksTask $_) -and (Test-TnwksTaskEnabled $_) })
    foreach ($t in $back) {
        Write-TnwksWindowLog "task $t came back $When; disabled again"
        if (@($script:St.drained) -notcontains $t) { $script:St.drained = @($script:St.drained) + $t }
        Save-TnwksState
        Disable-ScheduledTask -TaskName $t | Out-Null
        Stop-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
        if (Test-TnwksTaskEnabled $t) { throw "$t does not read disabled $When" }
    }
    if ($back.Count -or @(Get-TnwksComputeSystem).Count) { Stop-TnwksWsl }
    Write-TnwksWindowLog "drained $When"
}

# Enables each drained task, starts the long-running ones (the keepalive
# starts WSL with no elevation), and waits until the keepalive runs and a
# compute system is there. SYSTEM's wsl.exe does not see the distro of the
# user, so the Host Compute Service is the read. The marker goes after the
# wait, WSL up or not; a fault before it leaves the marker. Gives whether WSL
# came back.
function Invoke-TnwksRestoreTasks($Names) {
    foreach ($t in @($Names)) {
        if (-not (Get-TnwksTask $t)) { Write-TnwksWindowLog "task $t is not there"; continue }
        if (-not (Test-TnwksTaskEnabled $t)) { Enable-ScheduledTask -TaskName $t | Out-Null }
        if (-not (Test-TnwksTaskEnabled $t)) { throw "$t does not read enabled" }
        Write-TnwksWindowLog "task $t enabled"
    }
    foreach ($t in @($drain.start_after)) {
        if ((Get-TnwksTask $t) -and (Test-TnwksTaskEnabled $t) -and "$((Get-TnwksTask $t).State)" -ne 'Running') {
            Start-ScheduledTask -TaskName $t
            Write-TnwksWindowLog "task $t started"
        }
    }
    $deadline = (Get-Date).AddSeconds([int]$cfg.restore_wait_seconds)
    do {
        $keep = Get-TnwksTask $drain.keepalive_task
        $up = ($keep -and "$($keep.State)" -eq 'Running' -and @(Get-TnwksComputeSystem).Count -gt 0)
        if ($up) { break }
        Start-Sleep -Seconds 5
    } while ((Get-Date) -lt $deadline)
    Write-TnwksWindowLog $(if ($up) { 'WSL runs again' } else { 'WSL did not come back in time' })
    # Each drained task is enabled again: an apply may run, WSL up or not.
    Remove-TnwksMarker
    $up
}

# --- The phases ----------------------------------------------------------------------

function Read-TnwksRequestFile {
    if (-not (Test-Path -LiteralPath $cfg.request_file)) { return $null }
    try { Read-TnwksJson $cfg.request_file } catch { $null }
}

function Start-TnwksWindowState($Req) {
    $script:Req = $Req
    $script:WindowDir = Get-TnwksWindowDir "$($Req.window_id)"
    New-Item -ItemType Directory -Path $script:WindowDir -Force | Out-Null
    Copy-Item -LiteralPath $cfg.request_file -Destination (Join-Path $script:WindowDir 'request.json') -Force
    $script:St = [pscustomobject][ordered]@{ version = 1; window_id = "$($Req.window_id)"; state = 'prechecking'; boots = 0
        drained = @(); drain_started_utc = $null; install_started_utc = $null; memory_restart = $false; installed = 0; failed = 0
        opened_utc = (Format-TnwksUtc (Get-TnwksUtcNow)); updated_utc = $null }
    Set-TnwksState 'prechecking'
}

# The restart step: the drained state again, then one boot more.
function Invoke-TnwksRestartStep([string]$Why) {
    if (Test-TnwksPastHardEnd) { return (Invoke-TnwksFailRestore 'the hard end of the marker passed before the restart') }
    Assert-TnwksDrained 'before the restart'
    $script:St.boots = [int]$script:St.boots + 1
    Set-TnwksState 'restarting' "boot $($script:St.boots) of at most $($script:Req.max_boots): $Why"
    Restart-TnwksHost "tnwks-ops: patch window $($script:St.window_id), boot $($script:St.boots)"
    'restarting'
}

# A fault after the marker: the restore, then the result failed.
function Invoke-TnwksFailRestore([string]$Why) {
    Write-TnwksWindowLog "fail: $Why"
    Set-TnwksState 'restoring' $Why
    $names = if ($script:St.drain_started_utc) { @($script:St.drained) } else { @() }
    try { [void](Invoke-TnwksRestoreTasks $names) } catch {
        Write-TnwksWindowLog "fail: the restore: $($_.Exception.Message); the marker stays"
        Complete-TnwksWindow 'failed' "$Why; the restore failed"
        return 'failed'
    }
    Complete-TnwksWindow 'failed' $Why
    'failed'
}

function Invoke-TnwksWindow {
    $req = Read-TnwksRequestFile
    $fault = Get-TnwksRequestFault $req (Get-TnwksNow) (Get-TnwksUtcNow)
    # No window state for a request with no valid id, or an id that a window
    # used: nothing is changed, and an earlier window keeps its record.
    if ($null -eq $req -or -not (Test-TnwksWindowId "$($req.window_id)")) {
        Write-Log "stop: $fault. Nothing is changed."
        return 'refused'
    }
    if (Test-TnwksUsedId "$($req.window_id)") {
        Write-Log 'stop: an earlier window used this window id. Nothing is changed.'
        return 'refused'
    }
    if (Test-Path -LiteralPath $cfg.marker_file) {
        Write-Log 'stop: the marker of another window is there. Nothing is changed.'
        return 'refused'
    }
    # The version of WSL that the textfile shows, before the first write of
    # this window shows the version of now.
    $wslBefore = $null
    try { $wslBefore = Read-TnwksTextfileWsl } catch { Write-Log "the last version of WSL is not read: $($_.Exception.Message)" }
    Start-TnwksWindowState $req
    if ($fault -eq 'expired') { Complete-TnwksWindow 'expired' 'the start deadline or the hard end passed'; return 'expired' }
    if ($fault) { Complete-TnwksWindow 'aborted' $fault; return 'aborted' }
    if (Test-TnwksRestartPending) { Complete-TnwksWindow 'aborted' 'a restart is pending'; return 'aborted' }
    # WSL changed after the last write of the textfile, and this request
    # changes no WSL: a change outside a window. The window stops before its
    # marker, so the textfile shows the change with no window open, and
    # WindowsWslChangedOutsideWindow can fire.
    if ($null -eq $req.wsl -and (Test-TnwksWslChanged $wslBefore (Get-TnwksWslLabel))) {
        Complete-TnwksWindow 'aborted' 'WSL changed outside a window'
        return 'aborted'
    }
    if ($cfg.session_check -and $req.session -eq 'stop') {
        $session = $true
        try { $session = Test-TnwksUserSession } catch { Write-TnwksWindowLog "the read of the sessions failed: $($_.Exception.Message)" }
        if ($session) { Complete-TnwksWindow 'aborted' 'a user session is on the host, and the request says stop'; return 'aborted' }
    }
    Write-TnwksMarker $req

    $emptyDry = $req.dry_run -eq $true -and @($req.updates | Where-Object { $null -ne $_ }).Count -eq 0 -and $null -eq $req.wsl

    # Download: nothing stops yet, so a fault costs no outage. A dry run with
    # an empty list has nothing to search or download.
    if (-not $emptyDry) {
        Set-TnwksState 'downloading'
        try {
            $listed = @(Get-TnwksListedUpdates $req.updates)
            $codes = @(Invoke-TnwksDownload $listed)
            $bad = @(0..([math]::Max(0, $listed.Count - 1)) | Where-Object { $listed.Count -and $codes[$_] -notin 2, 3 })
            if ($bad.Count) { throw "$($bad.Count) update(s) did not download" }
            if ($null -ne $req.wsl) {
                $script:Msi = Join-Path $script:WindowDir 'wsl.msi'
                Save-TnwksMsi "$($req.wsl.url)" $script:Msi
                if ((Get-TnwksSha256 $script:Msi) -cne "$($req.wsl.msi_sha256)") {
                    Remove-Item -LiteralPath $script:Msi -Force
                    throw 'the WSL MSI has another SHA-256 than the request'
                }
                Write-TnwksWindowLog 'the WSL MSI has the SHA-256 of the request'
            }
        } catch {
            Remove-TnwksMarker
            Complete-TnwksWindow 'aborted' "the download: $($_.Exception.Message)"
            return 'aborted'
        }
    }
    if ($req.dry_run) {
        # The marker stays at least dry_run_hold_seconds, so the textfile shows
        # the open window to at least two scrapes.
        $left = [Math]::Ceiling(($script:MarkerAt.AddSeconds([int]$cfg.dry_run_hold_seconds) - (Get-TnwksUtcNow)).TotalSeconds)
        if ($left -gt 0) { Start-Sleep -Seconds ([int]$left) }
        Remove-TnwksMarker
        Complete-TnwksWindow 'dry-run' $(if ($emptyDry) { 'a dry run with an empty list installs nothing' } else { 'a dry run stops after the download' })
        # Last: the marker is closed and the result written before it.
        try { Clear-TnwksRequest } catch { Write-TnwksWindowLog "the clear of the request failed: $($_.Exception.Message)" }
        return 'dry-run'
    }

    # Install, while WSL runs. Not past the hard end.
    if (Test-TnwksPastHardEnd) { return (Invoke-TnwksFailRestore 'the hard end of the marker passed before the install') }
    $script:St.install_started_utc = Format-TnwksUtc (Get-TnwksUtcNow)
    Set-TnwksState 'installing'
    try {
        $codes = @(Invoke-TnwksInstall $listed)
        $script:St.installed = @($codes | Where-Object { $_ -in 2, 3 }).Count
        $script:St.failed = $listed.Count - $script:St.installed
        Save-TnwksState
        if ($script:St.failed) { return (Invoke-TnwksFailRestore "$($script:St.failed) update(s) did not install") }
    } catch { return (Invoke-TnwksFailRestore "the install: $($_.Exception.Message)") }

    # Drain, then the WSL MSI, then the first restart. Not past the hard end.
    if (Test-TnwksPastHardEnd) { return (Invoke-TnwksFailRestore 'the hard end of the marker passed before the drain') }
    Set-TnwksState 'draining'
    try {
        Invoke-TnwksDrain
        Assert-TnwksDrained 'before the WSL MSI'
        if ($null -ne $req.wsl) {
            if ((Get-TnwksSha256 $script:Msi) -cne "$($req.wsl.msi_sha256)") { throw 'the WSL MSI changed after its download' }
            $code = Install-TnwksMsi $script:Msi (Join-Path $script:WindowDir 'wsl-msi.log')
            if ($code -notin 0, 3010) { throw "the WSL MSI ended with $code" }
            Write-TnwksWindowLog "the WSL MSI installed ($code)"
        }
        return (Invoke-TnwksRestartStep 'the updates are staged')
    } catch { return (Invoke-TnwksFailRestore "the drain: $($_.Exception.Message)") }
}

function Read-TnwksWindowOfMarker {
    $marker = Read-TnwksMarker
    if ($null -eq $marker) { return $null }
    if (-not (Test-TnwksWindowId $marker.window_id)) { throw 'the marker names no window id' }
    $dir = Get-TnwksWindowDir $marker.window_id
    if (-not (Test-Path -LiteralPath $dir)) { throw 'the marker names a window with no folder' }
    $script:WindowDir = $dir
    $script:Req = Read-TnwksJson (Join-Path $script:WindowDir 'request.json')
    $script:St = Read-TnwksJson (Join-Path $script:WindowDir 'state.json')
    $marker
}

function Invoke-TnwksResume {
    $marker = Read-TnwksWindowOfMarker
    if ($null -eq $marker) { Write-Log 'no action: no window is open'; return 'no-action' }
    if ($script:St.state -in $TnwksTerminal) { Write-TnwksWindowLog "no action: the window ended $($script:St.state)"; return 'no-action' }
    if ((Get-TnwksUtcNow) -ge (ConvertFrom-TnwksUtc $marker.hard_end_utc)) { return (Invoke-TnwksFailRestore 'the hard end of the marker passed') }
    if ($script:St.state -ne 'restarting') { return (Invoke-TnwksFailRestore "the window process ended in the state $($script:St.state)") }
    Set-TnwksState 'resuming' "boot $($script:St.boots)"
    try {
        $deadline = (Get-Date).AddSeconds([int]$cfg.update_work_wait_seconds)
        $quiet = 0
        while ($quiet -lt 2 -and (Get-Date) -lt $deadline) {
            if (Test-TnwksUpdateBusy) { $quiet = 0 } else { $quiet++ }
            if ($quiet -lt 2) { Start-Sleep -Seconds 30 }
        }
        if (Test-TnwksRestartPending) {
            if ([int]$script:St.boots -ge [int]$script:Req.max_boots) { return (Invoke-TnwksFailRestore 'the cap of boots is reached and a restart is still needed') }
            return (Invoke-TnwksRestartStep 'Windows needs another restart')
        }
        Set-TnwksState 'verifying'
        $verify = Get-TnwksVerify
        if ($verify.low_memory -and -not $script:St.memory_restart -and [int]$script:St.boots -lt [int]$script:Req.max_boots) {
            $script:St.memory_restart = $true
            Save-TnwksState
            return (Invoke-TnwksRestartStep 'the host booted with less memory than it has')
        }
    } catch { return (Invoke-TnwksFailRestore "the resume: $($_.Exception.Message)") }
    $script:St.installed = $verify.installed
    Save-TnwksState
    Set-TnwksState 'restoring'
    try { $up = Invoke-TnwksRestoreTasks @($script:St.drained) } catch {
        Write-TnwksWindowLog "fail: the restore: $($_.Exception.Message); the marker stays"
        Complete-TnwksWindow 'failed' 'the restore failed'
        return 'failed'
    }
    $faults = @($verify.faults)
    if (-not $up) { $faults += 'WSL did not come back' }
    if ($faults.Count) { Complete-TnwksWindow 'failed' ($faults -join '; '); return 'failed' }
    Complete-TnwksWindow 'done' 'each listed update is installed, and the host and WSL are back'
    'done'
}

# The check after the last boot: the installed list against the request,
# no restart pending, sshd and the exporter, the memory, the WSL version.
function Get-TnwksVerify {
    $faults = @()
    $listed = @($script:Req.updates | Where-Object { $null -ne $_ })
    $installed = @($listed | Where-Object { Test-TnwksInstalled $_ }).Count
    if ($installed -ne $listed.Count) { $faults += "$($listed.Count - $installed) listed update(s) are not installed" }
    if (Test-TnwksRestartPending) { $faults += 'a restart is still pending' }
    foreach ($name in @($cfg.services)) {
        $state = Get-TnwksServiceState $name
        if ($state -eq 'missing') { $faults += "the service $name is missing"; continue }
        if ($state -ne 'Running') {
            try { Start-TnwksService $name; Write-TnwksWindowLog "the service $name started" } catch { $faults += "the service $name does not start" }
        }
    }
    if ($null -ne $script:Req.wsl -and (Get-TnwksWslVersion) -notlike "$($script:Req.wsl.version)*") { $faults += 'the installed WSL is not the version of the request' }
    $low = $false
    if ([int64]$cfg.memory_min_bytes -gt 0 -and (Get-TnwksMemoryBytes) -lt [int64]$cfg.memory_min_bytes) {
        $low = $true
        $faults += 'the host has less memory than it should'
    }
    [pscustomobject]@{ installed = $installed; faults = $faults; low_memory = $low }
}

# --- The other modes -----------------------------------------------------------------

# The offered list (the contract of the plan script of the workflow): the
# software updates that are not installed and not hidden. A search that
# fails, or a window that is open, writes its reason in error and no update.
function Invoke-TnwksPlan {
    $updates = @()
    $why = $null
    if (Test-Path -LiteralPath $cfg.marker_file) { $why = 'a patch window is open' }
    else {
        try {
            $searcher = (Get-TnwksUpdateSession).CreateUpdateSearcher()
            $found = $searcher.Search("IsInstalled=0 and IsHidden=0 and Type='Software'")
            for ($i = 0; $i -lt $found.Updates.Count; $i++) {
                $u = $found.Updates.Item($i)
                $class = $null
                for ($c = 0; $c -lt $u.Categories.Count; $c++) {
                    $cat = $u.Categories.Item($c)
                    if ("$($cat.Type)" -eq 'UpdateClassification') { $class = "$($cat.Name)" }
                }
                $kb = @($u.KBArticleIDs) | Select-Object -First 1
                $date = $null
                if ($u.LastDeploymentChangeTime) {
                    $d = [datetime]$u.LastDeploymentChangeTime
                    # The update agent gives the time in UTC, with no kind.
                    if ($d.Kind -ne [DateTimeKind]::Unspecified) { $d = $d.ToUniversalTime() }
                    $date = $d.ToString('yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture)
                }
                $updates += [ordered]@{
                    update_id = "$($u.Identity.UpdateID)".ToLowerInvariant(); revision = [int64]$u.Identity.RevisionNumber
                    kb = $(if ($kb) { "KB$kb" } else { $null }); title = "$($u.Title)"; classification = $class
                    release_date = $date; browse_only = [bool]$u.BrowseOnly
                }
            }
        } catch { $why = "the search failed: $($_.Exception.Message)"; $updates = @() }
    }
    $wsl = Get-TnwksWslVersion
    $pending = $false
    try { $pending = [bool](Test-TnwksRestartPending) } catch { }
    Write-TnwksJson $cfg.offered_file ([ordered]@{ version = 1; searched_at_utc = (Format-TnwksUtc (Get-TnwksUtcNow))
            local_date = (Get-TnwksNow).ToString('yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture)
            error = $why; reboot_pending = $pending; wsl_installed_version = $(if ($wsl) { $wsl } else { $null })
            updates = @($updates) })
    if ($why) { Write-Log "offered list written with no update: $why"; return 'refused' }
    Write-Log "offered list written: $($updates.Count) update(s)"
    'done'
}

# The installs of the history (operation 1, result 2 or 3), from the newest.
function Get-TnwksHistory {
    $searcher = (Get-TnwksUpdateSession).CreateUpdateSearcher()
    $count = $searcher.GetTotalHistoryCount()
    if ($count -eq 0) { return @() }
    $entries = $searcher.QueryHistory(0, $count)
    $out = @()
    for ($i = 0; $i -lt $entries.Count; $i++) {
        $e = $entries.Item($i)
        $cats = @()
        try { for ($c = 0; $c -lt $e.Categories.Count; $c++) { $cats += "$($e.Categories.Item($c).Name)" } } catch { }
        $out += [pscustomobject]@{ update_id = "$($e.UpdateIdentity.UpdateID)".ToLowerInvariant(); title = "$($e.Title)"
            date_utc = ([datetime]$e.Date).ToUniversalTime(); operation = [int]$e.Operation; result = [int]$e.ResultCode; categories = $cats
            service_id = "$($e.ServiceID)" }
    }
    $out
}

function Test-TnwksDefender($Entry) {
    if (@($Entry.categories) -contains 'Definition Updates') { return $true }
    foreach ($kb in $TnwksDefenderKbs) { if ("$($Entry.title)" -match "\b$kb\b") { return $true } }
    $false
}

# An install from the Microsoft Store service: the service id of its history
# entry is the one of the config. An entry with no service id (Windows Update
# leaves it empty) is no Store install.
function Test-TnwksStore($Entry) {
    $id = "$($Entry.service_id)".Trim().Trim('{', '}')
    $store = "$($cfg.store_service_id)".Trim().Trim('{', '}')
    [bool]($id -and $store -and $id -ieq $store)
}

# The installs of the history (newest first) that no approved list holds,
# apart from the Defender client. The status counts the Store installs among
# them apart.
function Get-TnwksUnapproved {
    $baseline = Read-TnwksJson $cfg.baseline_file
    $since = (Get-TnwksUtcNow).AddDays(-[int]$cfg.history_days)
    $start = ConvertFrom-TnwksUtc (ConvertTo-TnwksText $baseline.since_utc 'utc')
    if ($start -gt $since) { $since = $start }
    $approved = @{}
    $root = Join-Path $cfg.state_dir 'windows'
    if (Test-Path -LiteralPath $root) {
        foreach ($dir in @(Get-ChildItem -LiteralPath $root -Directory)) {
            # Approved: the list of a window that came to its install. A request
            # that expired, aborted or ran dry installed nothing, so its list
            # approves nothing.
            $path = Join-Path $dir.FullName 'request.json'
            $statePath = Join-Path $dir.FullName 'state.json'
            if (-not (Test-Path -LiteralPath $path) -or -not (Test-Path -LiteralPath $statePath)) { continue }
            if (-not (Read-TnwksJson $statePath).install_started_utc) { continue }
            foreach ($u in @((Read-TnwksJson $path).updates)) { if ($u) { $approved["$($u.update_id)".ToLowerInvariant()] = $true } }
        }
    }
    @(Get-TnwksHistory | Where-Object {
            $null -ne $_ -and $_.operation -eq 1 -and $_.result -in 2, 3 -and $_.date_utc -ge $since -and
            -not $approved.ContainsKey($_.update_id) -and -not (Test-TnwksDefender $_) })
}

function Invoke-TnwksStatus {
    # While a window is open, the status takes no lock: the window and its
    # resume need it, and they write the textfile themselves.
    if (Test-Path -LiteralPath $cfg.marker_file) { Write-Log 'no action: a window is open'; return 'no-action' }
    if (-not (Enter-TnwksLock)) { Write-Log 'no action: a window holds the lock'; return 'no-action' }
    try {
        # A request whose start deadline passed with no window: expired.
        $req = Read-TnwksRequestFile
        if ($req -and (Test-TnwksWindowId "$($req.window_id)") -and -not (Test-TnwksUsedId "$($req.window_id)") -and
            (Get-TnwksRequestFault $req (Get-TnwksNow) (Get-TnwksUtcNow)) -eq 'expired' -and -not (Test-Path -LiteralPath $cfg.marker_file)) {
            Start-TnwksWindowState $req
            Complete-TnwksWindow 'expired' 'the start deadline passed with no start'
            $script:St = $null; $script:WindowDir = $null
        }
        # The Store installs are counted apart: they are no update of Windows,
        # and the brake of Windows Update does not hold them.
        $found = @(Get-TnwksUnapproved | Where-Object { $null -ne $_ })
        $store = @($found | Where-Object { Test-TnwksStore $_ })
        $other = @($found | Where-Object { -not (Test-TnwksStore $_) })
        $count = $other.Count
        Write-TnwksJson (Join-Path $cfg.state_dir 'status.json') ([ordered]@{ version = 1; unapproved_installs = $count
                unapproved_titles = @(Select-TnwksTitles @($other | ForEach-Object { $_.title }))
                store_installs = $store.Count; store_titles = @(Select-TnwksTitles @($store | ForEach-Object { $_.title }))
                counted_utc = (Format-TnwksUtc (Get-TnwksUtcNow)) })
        Write-TnwksTextfile
        Write-Log "status: $count unapproved install(s), $($store.Count) Store install(s)"
    } finally { Exit-TnwksLock }
    'done'
}

function Invoke-TnwksRestoreMode {
    foreach ($t in @($cfg.window_task, $cfg.resume_task)) {
        if ((Get-TnwksTask $t) -and "$((Get-TnwksTask $t).State)" -eq 'Running') { Write-Log "refused: $t runs"; return 'refused' }
    }
    if (-not (Enter-TnwksLock)) { Write-Log 'refused: a window holds the lock'; return 'refused' }
    try {
        $marker = $null
        try { $marker = Read-TnwksWindowOfMarker } catch { Write-Log "the window of the marker is not read: $($_.Exception.Message)" }
        if (-not (Test-Path -LiteralPath $cfg.marker_file)) { Write-Log 'no action: no window is open'; return 'no-action' }
        # Between the boots of a window, neither the lock nor a task shows it:
        # from the restart to 10 minutes after the next boot, the restore waits.
        if ($script:St -and $script:St.state -eq 'restarting') {
            $now = Get-TnwksUtcNow
            $asked = ConvertFrom-TnwksUtc (ConvertTo-TnwksText $script:St.updated_utc 'utc')
            if (($now - $asked).TotalMinutes -lt 10 -or ($now - (Get-TnwksBootTime)).TotalMinutes -lt 10) {
                Write-Log 'refused: a restart of the window is under way'
                return 'refused'
            }
        }
        # With no state of the window, each task of the drain list.
        $names = if ($script:St -and $script:St.drain_started_utc) { @($script:St.drained) } elseif ($script:St) { @() } else { @($drain.disable) }
        Write-TnwksWindowLog 'the restore mode starts'
        $up = Invoke-TnwksRestoreTasks $names
        if ($script:St -and $script:St.state -notin $TnwksTerminal) { Complete-TnwksWindow 'failed' 'ended by the restore mode' }
        else { Write-TnwksTextfile }
        if ($up) { 'done' } else { 'failed' }
    } finally { Exit-TnwksLock }
}

# --- Main ----------------------------------------------------------------------------

if ($env:TNWKS_PATCH_LIBRARY) { return }

$outcome = 'failed'
try {
    switch ($Mode) {
        'window' {
            if (-not (Enter-TnwksLockWait 'the window')) { Write-Log 'stop: a window holds the lock. Nothing is changed.'; $outcome = 'refused'; break }
            try { $outcome = Invoke-TnwksWindow } finally { Exit-TnwksLock }
        }
        'resume' {
            if (-not (Enter-TnwksLockWait 'the resume')) { Write-Log 'stop: a window holds the lock.'; $outcome = 'refused'; break }
            try { $outcome = Invoke-TnwksResume } finally { Exit-TnwksLock }
        }
        'plan' { $outcome = Invoke-TnwksPlan }
        'status' { $outcome = Invoke-TnwksStatus }
        'restore' { $outcome = Invoke-TnwksRestoreMode }
    }
} catch {
    Write-Log "fail: $($_.Exception.Message)"
    $outcome = 'failed'
}
Write-Log "result: $outcome"
switch ($outcome) {
    { $_ -in @('done', 'dry-run', 'no-action', 'restarting') } { exit 0 }
    { $_ -in @('aborted', 'expired', 'refused') } { exit 3 }
    default { exit 1 }
}
