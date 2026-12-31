[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('plan', 'preflight', 'install', 'setup-status', 'init-admin', 'check-google', 'start', 'stop', 'status', 'check', 'backup', 'restore', 'proxy-start', 'cloud-deploy', 'upgrade-plan', 'upgrade', 'rollback-plan', 'rollback', 'recover-upgrade')]
    [string]$Command,
    [Parameter(Mandatory = $true)][string]$Profile,
    [string]$Distribution = 'Ubuntu',
    [string]$SourceRoot,
    [switch]$ForRestore,
    [string]$Username,
    [string]$Name,
    [string]$Destination,
    [string]$Backup,
    [string]$BackupSha256,
    [string]$Archive,
    [string]$Sha256,
    [string]$CompareDataRoot,
    [string]$ClosureHistory,
    [string]$ClosureSha256,
    [string]$ConfirmAccessReview
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($env:OS -ne 'Windows_NT') { throw 'Run this launcher in Windows PowerShell.' }
if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw 'Install WSL2 with an Ubuntu distribution, finish its first-run setup, then run this command again.'
}
if ($Distribution -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$') {
    throw 'Use the exact Ubuntu distribution name listed by wsl.exe --list --verbose.'
}
$Command = $Command.ToLowerInvariant()
if ($ForRestore -and $Command -ne 'install') { throw '-ForRestore is only valid with install.' }
if ($Command -in @('upgrade', 'rollback')) {
    if ([string]::IsNullOrWhiteSpace($Backup) -or $BackupSha256 -notmatch '\A[0-9a-fA-F]{64}\z') {
        throw 'upgrade and rollback require -Backup and its separately recorded -BackupSha256.'
    }
} elseif ($PSBoundParameters.ContainsKey('Backup') -or $PSBoundParameters.ContainsKey('BackupSha256')) {
    throw '-Backup and -BackupSha256 are supported only by upgrade and rollback.'
}
if ($Command -eq 'restore') {
    if ([string]::IsNullOrWhiteSpace($Archive) -or $Sha256 -notmatch '\A[0-9a-fA-F]{64}\z') {
        throw 'restore requires -Archive and its separately recorded -Sha256.'
    }
    $useCopy = $PSBoundParameters.ContainsKey('CompareDataRoot')
    $useHistory = $PSBoundParameters.ContainsKey('ClosureHistory')
    if (($useCopy -eq $useHistory) -or ($useHistory -ne $PSBoundParameters.ContainsKey('ClosureSha256')) -or
        ($useCopy -and [string]::IsNullOrWhiteSpace($CompareDataRoot)) -or
        ($useHistory -and ([string]::IsNullOrWhiteSpace($ClosureHistory) -or $ClosureSha256 -notmatch '\A[0-9a-fA-F]{64}\z'))) {
        throw 'Provide either -CompareDataRoot or both -ClosureHistory and -ClosureSha256.'
    }
} else {
    foreach ($key in @('Archive', 'Sha256', 'CompareDataRoot', 'ClosureHistory', 'ClosureSha256', 'ConfirmAccessReview')) {
        if ($PSBoundParameters.ContainsKey($key)) { throw "-$key is supported only by restore." }
    }
}

# Do not install a distribution, accept a licence, enable Windows features, or
# change the system's default WSL distribution from a deployment command.
$listing = @(& wsl.exe --list --verbose)
if ($LASTEXITCODE -ne 0) { throw 'Cannot list WSL distributions.' }
$distributionPattern = '^\s*\*?\s*' + [regex]::Escape($Distribution) + '\s+.+?\s+2\s*$'
$found = @($listing | Where-Object { ($_ -replace "`0", '') -match $distributionPattern })
if ($found.Count -ne 1) {
    throw "The selected distribution must already use WSL version 2: $Distribution"
}
$osRelease = @(& wsl.exe --distribution $Distribution --exec cat /etc/os-release)
if ($LASTEXITCODE -ne 0 -or -not ($osRelease -match '^ID=("ubuntu"|ubuntu)$')) {
    throw 'The selected WSL2 distribution must be Ubuntu.'
}

function Convert-ToWslPath([string]$Value) {
    if ([string]::IsNullOrWhiteSpace($Value) -or $Value -match '\p{Cc}') {
        throw 'A path is missing or contains control characters.'
    }
    # Linux paths are useful for profiles and backups already stored in WSL.
    if ($Value.StartsWith('/')) { return $Value }
    # Resolve relative paths against the PowerShell location. Windows process
    # current directory can differ after Set-Location.
    $absolute = if ($Value -match '^[A-Za-z]:[\\/]') {
        $Value
    } else {
        $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Value)
    }
    $converted = @(& wsl.exe --distribution $Distribution --exec wslpath -a -u $absolute)
    if ($LASTEXITCODE -ne 0 -or $converted.Count -ne 1 -or -not $converted[0].StartsWith('/') -or
        $converted[0] -match '\p{Cc}') {
        throw 'Cannot convert the supplied Windows path to a WSL path.'
    }
    return $converted[0]
}

$repository = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$pythonEntry = Convert-ToWslPath (Join-Path $PSScriptRoot 'deploy.py')
$profilePath = Convert-ToWslPath $Profile
$arguments = @('--distribution', $Distribution, '--exec', 'python3', $pythonEntry, $Command, '--profile', $profilePath)
if ($ForRestore) { $arguments += '--for-restore' }

if ($Command -in @('upgrade', 'rollback')) {
    $arguments += @('--backup', (Convert-ToWslPath $Backup), '--backup-sha256', $BackupSha256)
}

if ($Command -in @('install', 'cloud-deploy')) {
    $source = if ([string]::IsNullOrWhiteSpace($SourceRoot)) { $repository } else { $SourceRoot }
    $arguments += @('--source-root', (Convert-ToWslPath $source))
} elseif (-not [string]::IsNullOrWhiteSpace($SourceRoot)) {
    throw '-SourceRoot is supported only by install and cloud-deploy.'
}

if ($Command -eq 'init-admin') {
    if ([string]::IsNullOrWhiteSpace($Username) -or [string]::IsNullOrWhiteSpace($Name)) {
        throw 'init-admin requires -Username and -Name. The password is entered interactively in the terminal.'
    }
    $arguments += @('--username', $Username, '--name', $Name)
} elseif (-not [string]::IsNullOrWhiteSpace($Username) -or -not [string]::IsNullOrWhiteSpace($Name)) {
    throw '-Username and -Name are supported only by init-admin.'
}

if ($Command -eq 'backup') {
    if ([string]::IsNullOrWhiteSpace($Destination)) { throw 'backup requires -Destination.' }
    $arguments += @('--destination', (Convert-ToWslPath $Destination))
} elseif (-not [string]::IsNullOrWhiteSpace($Destination)) {
    throw '-Destination is supported only by backup.'
}

if ($Command -eq 'restore') {
    $arguments += @('--archive', (Convert-ToWslPath $Archive), '--sha256', $Sha256)
    if ($useCopy) {
        $arguments += @('--compare-data-root', (Convert-ToWslPath $CompareDataRoot))
    } else {
        $arguments += @('--closure-history', (Convert-ToWslPath $ClosureHistory), '--closure-sha256', $ClosureSha256)
    }
    if ($PSBoundParameters.ContainsKey('ConfirmAccessReview')) {
        $arguments += @('--confirm-access-review', $ConfirmAccessReview)
    }
}

# Separate arguments reach wsl.exe --exec directly. Never interpolate a shell
# command, run bash -c, or weaken PowerShell execution policy for deployment.
& wsl.exe @arguments
exit $LASTEXITCODE
