# Only run the selected IDE's bundled Node. Do not change execution policy.
param()
$ErrorActionPreference = 'Stop'
try {
    Add-Type -AssemblyName System.Windows.Forms
    $picker = New-Object System.Windows.Forms.FolderBrowserDialog
    $picker.ShowNewFolderButton = $false
    $picker.Description = '승인된 Autograde IDE 설치 폴더를 선택하세요. runtime 폴더가 들어 있는 위치입니다.'
    try {
        if ($picker.ShowDialog() -ne [Windows.Forms.DialogResult]::OK) { exit 1 }
        $root = $picker.SelectedPath
    } finally {
        $picker.Dispose()
    }
    if ($root -notmatch '^[A-Za-z]:\\' -or [IO.DriveInfo]::new($root.Substring(0,3)).DriveType -ne 'Fixed') { throw 'drive' }
    $node = Join-Path $root 'runtime\node.exe'
    foreach ($file in @('windows-package.json','runtime\node.exe','Autograde IDE.exe','autograde\runtime-settings.json')) {
        $full = Join-Path $root $file
        if (![IO.File]::Exists($full)) { throw 'missing' }
        $item = Get-Item -LiteralPath $full -Force
        while ($null -ne $item) {
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'link' }
            if ($item.PSIsContainer) { $item = $item.Parent } else { $item = $item.Directory }
        }
    }
    & $node --use-system-ca (Join-Path $PSScriptRoot 'Check.mjs') --guide
    exit $LASTEXITCODE
} catch {
    Write-Host '승인된 로컬 Windows IDE 설치 폴더와 실행 권한을 확인하세요.'
    exit 1
}
