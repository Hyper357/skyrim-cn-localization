[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$File,

    [Parameter(Mandatory = $true)]
    [string]$BackupRoot
)

# Remove a UTF-8 BOM from one DSD JSON file after making two verifiable backups.
# This is intentionally generic; it never assumes a particular MO2 path or mod name.
$ErrorActionPreference = 'Stop'
$resolved = (Resolve-Path -LiteralPath $File).Path
if ([IO.Path]::GetExtension($resolved).ToLowerInvariant() -ne '.json') {
    throw "目标文件不是 JSON：$resolved"
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$runRoot = Join-Path $BackupRoot $stamp
$relative = Split-Path -Leaf $resolved
$centralBackup = Join-Path $runRoot $relative
$localBackup = "$resolved.$stamp.bak"
$tempFile = "$resolved.$stamp.tmp"
New-Item -ItemType Directory -Force -Path $runRoot | Out-Null
Copy-Item -LiteralPath $resolved -Destination $localBackup
Copy-Item -LiteralPath $resolved -Destination $centralBackup

$original = [IO.File]::ReadAllBytes($resolved)
$originalHash = (Get-FileHash -LiteralPath $resolved -Algorithm SHA256).Hash
$localHash = (Get-FileHash -LiteralPath $localBackup -Algorithm SHA256).Hash
$centralHash = (Get-FileHash -LiteralPath $centralBackup -Algorithm SHA256).Hash
if (($originalHash -ne $localHash) -or ($originalHash -ne $centralHash)) {
    throw '备份哈希不一致，停止修改'
}
if ($original.Length -lt 3 -or $original[0] -ne 239 -or $original[1] -ne 187 -or $original[2] -ne 191) {
    throw '目标文件没有 UTF-8 BOM，不执行修改'
}

[IO.File]::WriteAllBytes($tempFile, $original[3..($original.Length - 1)])
try {
    $null = Get-Content -LiteralPath $tempFile -Raw -Encoding UTF8 | ConvertFrom-Json
    Move-Item -LiteralPath $tempFile -Destination $resolved -Force
}
catch {
    if (Test-Path -LiteralPath $tempFile) { Remove-Item -LiteralPath $tempFile -Force }
    Copy-Item -LiteralPath $localBackup -Destination $resolved -Force
    throw "JSON 校验失败，已恢复原文件：$($_.Exception.Message)"
}

$newBytes = [IO.File]::ReadAllBytes($resolved)
[pscustomobject]@{
    Status = 'FIXED'
    File = $resolved
    Backup = $centralBackup
    OriginalSHA256 = $originalHash
    NewSHA256 = (Get-FileHash -LiteralPath $resolved -Algorithm SHA256).Hash
    OriginalBytes = $original.Length
    NewBytes = $newBytes.Length
    BOMAfter = ($newBytes.Length -ge 3 -and $newBytes[0] -eq 239 -and $newBytes[1] -eq 187 -and $newBytes[2] -eq 191)
    Json = 'JSON_OK'
} | Format-List
