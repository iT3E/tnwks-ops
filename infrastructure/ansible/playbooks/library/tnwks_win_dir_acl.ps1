#!powershell

# Copyright: tnwks-ops contributors
# A directory with a fixed, protected set of rules: the folder of a role
# under C:\ProgramData, and a directory that a task with no elevation writes
# to (docs/wsl/windows-ansible.md, "Start WSL with no elevation").
#
# The directory inherits no rule, the Administrators own it, SYSTEM and the
# Administrators have full control, and Users may read it (with `readers:
# none`, Users get no rule: only SYSTEM and the Administrators). With `writer`
# (one account, or a list), each of those accounts has two rules: on the directory itself it may list it and make
# files (no delete, no subdirectory), so it can not remove the directory or
# put a link or a junction in its place; on the files it may change, replace
# and delete them (a new file, then a rename over the old one). With
# `reader` (one account, or a list), each of those accounts may read the
# directory and all that is below it. With `readers: none` too, only those
# accounts read it, and no other user. With `editor` (one account, or a
# list), each of those accounts may change and delete the directory and all
# that is below it, and make files and folders in it (Modify), but not change
# its rules or its owner. An account that is an editor and a writer or a
# reader too gets only the rule of an editor, which holds the others.
#
# With `items: reset`, each file and folder below, but for the folders of
# `keep` and what is in them, gets the Administrators as its owner and only
# the rules that it inherits from the directory, unless it has them already
# (an owner of SYSTEM stays). The folders of `keep` have their own call of
# this module, with a writer.
#
# The module stops, and changes nothing, when the path is a link or a
# junction: Get-Acl and Set-Acl follow one, so the rules would go to its
# target. A link or a junction below, outside `keep`, stops it in the same
# way, before it changes any item. It makes the directory when it is
# missing.

#AnsibleRequires -CSharpUtil Ansible.Basic

# --- BEGIN logic (security/tests/test_wsl_start_unelevated.py runs this part with fakes)
function Get-TnwksDirAclWant([string[]]$WriterSid, [string]$Readers = 'users', [string[]]$ReaderSid = @(),
    [string[]]$EditorSid = @()) {
    # Who, which rights, to which children, how far.
    $all = 'ContainerInherit, ObjectInherit'
    $want = @(
        @('S-1-5-18', 'FullControl', $all, 'None'),
        @('S-1-5-32-544', 'FullControl', $all, 'None')
    )
    if ($Readers -ne 'none') {
        $want += , @('S-1-5-32-545', 'ReadAndExecute, Synchronize', $all, 'None')
    }
    $editors = @($EditorSid | Where-Object { $_ } | Select-Object -Unique)
    foreach ($editor in $editors) {
        $want += , @($editor, 'Modify, Synchronize', $all, 'None')
    }
    # An editor may change all that a writer or a reader may: no second rule for it.
    $writers = @($WriterSid | Where-Object { $_ -and $editors -notcontains $_ } | Select-Object -Unique)
    foreach ($writer in $writers) {
        $want += , @($writer, 'ReadAndExecute, CreateFiles, Synchronize', 'None', 'None')
        $want += , @($writer, 'Modify, Synchronize', 'ObjectInherit', 'InheritOnly')
    }
    # A writer reads what it may change already: no second rule for it.
    foreach ($reader in @($ReaderSid | Where-Object { $_ -and $writers -notcontains $_ -and $editors -notcontains $_ } |
            Select-Object -Unique)) {
        $want += , @($reader, 'ReadAndExecute, Synchronize', $all, 'None')
    }
    , $want
}

function ConvertTo-TnwksDirAclSid([string[]]$Name, [bool]$Check) {
    <#
    .SYNOPSIS
    The SID of each account name. In a check run, $null when a name does not
    resolve yet (an account made earlier in the same play): the rules would
    change. An apply still fails on a name that does not resolve.
    #>
    $sid = [System.Security.Principal.SecurityIdentifier]
    $out = @()
    foreach ($one in @(@($Name) | Where-Object { $_ })) {
        try {
            $out += (New-Object System.Security.Principal.NTAccount $one).Translate($sid).Value
        } catch {
            # IdentityNotMappedException, by its name: the type itself is
            # Windows only, and the tests run in the pwsh of CI.
            $e = $_.Exception
            while ($e -and $e.GetType().Name -ne 'IdentityNotMappedException') { $e = $e.InnerException }
            if ($Check -and $e) { return $null }
            throw
        }
    }
    , $out
}

function Get-TnwksDirAclKey($Rules) {
    @($Rules | ForEach-Object {
        '{0}|{1}|{2}|{3}|{4}' -f $_.IdentityReference.Value, [int]$_.FileSystemRights,
            [int]$_.InheritanceFlags, [int]$_.PropagationFlags, $_.AccessControlType
    } | Sort-Object) -join ';'
}

function Invoke-TnwksDirAcl {
    <#
    .SYNOPSIS
    Makes the directory and sets its rules; gives whether it changed anything.
    With -Check, it changes nothing and gives whether it would.
    #>
    param([string]$Path, [string[]]$Writer, [bool]$Check, [string]$Readers = 'users', [string[]]$Reader = @(),
        [string[]]$Editor = @())
    $sid = [System.Security.Principal.SecurityIdentifier]
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if ($null -eq $item) {
        if ($Check) { return $true }
        New-Item -ItemType Directory -Path $Path | Out-Null
        $item = Get-Item -LiteralPath $Path -Force
    }
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "$Path is not a plain directory (a link or a junction?). Nothing is changed."
    }
    $writerSid = ConvertTo-TnwksDirAclSid $Writer $Check
    if ($null -eq $writerSid) { return $true }
    $readerSid = ConvertTo-TnwksDirAclSid $Reader $Check
    if ($null -eq $readerSid) { return $true }
    $editorSid = ConvertTo-TnwksDirAclSid $Editor $Check
    if ($null -eq $editorSid) { return $true }
    $want = Get-TnwksDirAclWant $writerSid $Readers $readerSid $editorSid
    $wantKey = @($want | ForEach-Object {
        '{0}|{1}|{2}|{3}|Allow' -f $_[0], [int][System.Security.AccessControl.FileSystemRights]$_[1],
            [int][System.Security.AccessControl.InheritanceFlags]$_[2], [int][System.Security.AccessControl.PropagationFlags]$_[3]
    } | Sort-Object) -join ';'
    $have = Get-Acl -LiteralPath $Path
    $same = $have.AreAccessRulesProtected -and
        $have.GetOwner($sid).Value -eq 'S-1-5-32-544' -and
        (Get-TnwksDirAclKey $have.GetAccessRules($true, $true, $sid)) -eq $wantKey
    if ($same) { return $false }
    if (-not $Check) {
        $acl = New-Object System.Security.AccessControl.DirectorySecurity
        $acl.SetOwner((New-Object $sid 'S-1-5-32-544'))
        $acl.SetAccessRuleProtection($true, $false)
        foreach ($rule in $want) {
            $acl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule(
                (New-Object $sid $rule[0]), [System.Security.AccessControl.FileSystemRights]$rule[1],
                [System.Security.AccessControl.InheritanceFlags]$rule[2],
                [System.Security.AccessControl.PropagationFlags]$rule[3],
                [System.Security.AccessControl.AccessControlType]::Allow)))
        }
        Set-Acl -LiteralPath $Path -AclObject $acl
    }
    $true
}

function Get-TnwksDirItems {
    <#
    .SYNOPSIS
    Each file and folder below the directory, but for the folders of Keep and
    what is in them. Stops at a link or a junction.
    #>
    param([string]$Path, [string[]]$Keep)
    $skip = @($Keep | Where-Object { $_ } | ForEach-Object { $_.TrimEnd('\') })
    $out = [System.Collections.Generic.List[object]]::new()
    $todo = [System.Collections.Generic.Queue[string]]::new()
    $todo.Enqueue($Path)
    while ($todo.Count -gt 0) {
        foreach ($child in @(Get-ChildItem -LiteralPath $todo.Dequeue() -Force)) {
            if ($skip -contains $child.FullName.TrimEnd('\')) { continue }
            if ($child.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "$($child.FullName) is a link or a junction. No item is changed."
            }
            $out.Add($child)
            if ($child.PSIsContainer) { $todo.Enqueue($child.FullName) }
        }
    }
    , $out
}

function Invoke-TnwksDirItems {
    <#
    .SYNOPSIS
    Gives each item below the directory the owner Administrators and only its
    inherited rules; gives the number of items it changed (or would, with -Check).
    #>
    param([string]$Path, [string[]]$Keep, [bool]$Check)
    $sid = [System.Security.Principal.SecurityIdentifier]
    $owners = @('S-1-5-32-544', 'S-1-5-18')
    $items = Get-TnwksDirItems -Path $Path -Keep $Keep
    $reset = @($items | Where-Object {
        $acl = Get-Acl -LiteralPath $_.FullName
        $acl.AreAccessRulesProtected -or $owners -notcontains $acl.GetOwner($sid).Value -or
            @($acl.GetAccessRules($true, $false, $sid)).Count -gt 0
    })
    if (-not $Check) {
        foreach ($item in $reset) {
            $kind = 'System.Security.AccessControl.FileSecurity'
            if ($item.PSIsContainer) { $kind = 'System.Security.AccessControl.DirectorySecurity' }
            $acl = New-Object $kind
            $acl.SetOwner((New-Object $sid 'S-1-5-32-544'))
            $acl.SetAccessRuleProtection($false, $false)
            Set-Acl -LiteralPath $item.FullName -AclObject $acl
        }
    }
    $reset.Count
}

function Invoke-TnwksDirAclModule([hashtable]$Params, [bool]$Check) {
    <#
    .SYNOPSIS
    The whole run of the module: the rules of the directory, then with
    items=reset each item below. Gives @{ changed; items_reset }.
    #>
    $changed = Invoke-TnwksDirAcl -Path $Params.path -Writer $Params.writer -Check $Check -Readers $Params.readers `
        -Reader $Params.reader -Editor $Params.editor
    $count = 0
    # A check run does not make a missing directory, so there is nothing below it to read.
    if ($Params.items -eq 'reset' -and (Test-Path -LiteralPath $Params.path)) {
        $count = Invoke-TnwksDirItems -Path $Params.path -Keep $Params.keep -Check $Check
    }
    @{ changed = [bool]($changed -or $count -gt 0); items_reset = $count }
}
# --- END logic

$spec = @{
    options = @{
        path = @{ type = 'path'; required = $true }
        # The accounts that write files here with no elevation (one, or a
        # list); none: read only.
        writer = @{ type = 'list'; elements = 'str'; default = @() }
        # none: Users get no rule, so only SYSTEM and the Administrators may open it.
        readers = @{ type = 'str'; default = 'users'; choices = @('users', 'none') }
        # The accounts that may read the directory and what is below it (one,
        # or a list), with readers none.
        reader = @{ type = 'list'; elements = 'str'; default = @() }
        # The accounts that may change and delete the directory and what is
        # below it (one, or a list): Modify, but not its rules or its owner.
        editor = @{ type = 'list'; elements = 'str'; default = @() }
        # reset: each item below takes the owner and the rules of the directory.
        items = @{ type = 'str'; default = 'keep'; choices = @('keep', 'reset') }
        # Folders below that the reset leaves as they are, with what is in them.
        keep = @{ type = 'list'; elements = 'path'; default = @() }
    }
    supports_check_mode = $true
}

$module = [Ansible.Basic.AnsibleModule]::Create($args, $spec)
try {
    $run = Invoke-TnwksDirAclModule -Params $module.Params -Check $module.CheckMode
    $module.Result.items_reset = $run.items_reset
    $module.Result.changed = $run.changed
} catch {
    $module.FailJson($_.Exception.Message, $_)
}
$module.ExitJson()
