function Resolve-AutogradeLauncherInfo {
    param(
        [Parameter(Mandatory = $true)][string]$LauncherRoot,
        [AllowEmptyString()][string]$ExtensionVersion,
        [AllowEmptyString()][string]$InstitutionProfileSha256
    )

    $versionFile = Join-Path $LauncherRoot 'launcher-version.json'
    $packagedVersion = $null
    if (Test-Path -LiteralPath $versionFile) {
        try {
            $text = Get-Content -LiteralPath $versionFile -Raw -Encoding UTF8 -ErrorAction Stop
            $marker = $text | ConvertFrom-Json -ErrorAction Stop
            if (-not $text.TrimStart().StartsWith('{') -or $null -eq $marker -or
                -not ($marker.schema -is [int] -or $marker.schema -is [long]) -or $marker.schema -ne 1 -or
                -not ($marker.extensionVersion -is [string]) -or $marker.extensionVersion -notmatch '^[0-9]+\.[0-9]+\.[0-9]+\z' -or
                -not ($marker.assemblyVersion -is [string]) -or $marker.assemblyVersion -cne ($marker.extensionVersion + '.0')) {
                throw 'Invalid packaged launcher version.'
            }
            $packagedVersion = $marker.extensionVersion
            # Preserve an institution pairing when Install-Shortcut rebuilds the
            # .NET launcher on the Windows seat. Never accept an empty marker.
            if ($marker.PSObject.Properties.Name -contains 'institutionProfileSha256') {
                if ($marker.PSObject.Properties.Name -cnotcontains 'institutionProfileSha256' -or
                    $marker.institutionProfileSha256 -isnot [string] -or
                    $marker.institutionProfileSha256 -cnotmatch '^[0-9a-f]{64}\z' -or
                    ($InstitutionProfileSha256 -and $InstitutionProfileSha256 -cne $marker.institutionProfileSha256) -or
                    ($ExtensionVersion -and $ExtensionVersion -cne $packagedVersion)) {
                    throw 'Invalid institution pairing.'
                }
                $InstitutionProfileSha256 = $marker.institutionProfileSha256
            }
        } catch {
            throw 'launcher-version.json is invalid. Restore the complete matching WSL launcher package before installing.'
        }
    }

    if ([string]::IsNullOrEmpty($ExtensionVersion)) {
        if ($null -ne $packagedVersion) { $ExtensionVersion = $packagedVersion }
        else {
            $package = Join-Path $LauncherRoot '../../../extensions/vscode/package.json'
            if (-not (Test-Path -LiteralPath $package -PathType Leaf)) {
                throw 'Launcher version is missing. Supply ExtensionVersion or use a complete package.'
            }
            $ExtensionVersion = (Get-Content -LiteralPath $package -Raw -Encoding UTF8 | ConvertFrom-Json).version
        }
    }
    if ($ExtensionVersion -notmatch '^[0-9]+\.[0-9]+\.[0-9]+\z') {
        throw 'ExtensionVersion must use numeric major.minor.patch format.'
    }
    $info = @{schema = 1; extensionVersion = $ExtensionVersion; assemblyVersion = $ExtensionVersion + '.0'}
    if ($InstitutionProfileSha256) {
        if ($InstitutionProfileSha256 -cnotmatch '^[0-9a-f]{64}\z') { throw 'Invalid institution SHA-256.' }
        $info.institutionProfileSha256 = $InstitutionProfileSha256
    }
    return $info
}

function Resolve-AutogradeLauncherVersion {
    param(
        [Parameter(Mandatory = $true)][string]$LauncherRoot,
        [AllowEmptyString()][string]$ExtensionVersion
    )
    return (Resolve-AutogradeLauncherInfo -LauncherRoot $LauncherRoot -ExtensionVersion $ExtensionVersion).extensionVersion
}
