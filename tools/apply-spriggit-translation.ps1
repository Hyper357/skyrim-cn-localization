[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Manifest,

    [Parameter(Mandatory = $true)]
    [string]$BackupRoot,

    [string]$Spriggit = 'spriggit'
)

$ErrorActionPreference = 'Stop'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$runRoot = Join-Path $BackupRoot $stamp
$verifyRoot = Join-Path $runRoot 'verify'
New-Item -ItemType Directory -Force -Path $verifyRoot | Out-Null

function SafeName([string]$value) {
    return ($value -replace '[\\/:*?"<>|]', '_')
}

$rows = @()
foreach ($entry in (Import-Csv -LiteralPath $Manifest)) {
    $original = $entry.OriginalPlugin
    $translated = $entry.TranslatedPlugin
    $modName = $entry.ModName
    $pluginName = Split-Path -Leaf $original
    $safe = SafeName ($modName + '__' + $pluginName)
    $preVerify = Join-Path $verifyRoot ($safe + '-pre')
    $postVerify = Join-Path $verifyRoot ($safe + '-post')
    $status = 'NOT_STARTED'
    $detail = ''
    $localBackup = "$original.$stamp.bak"
    $centralBackup = Join-Path (Join-Path $runRoot (SafeName $modName)) ($pluginName + '.' + $stamp + '.bak')

    try {
        if (-not (Test-Path -LiteralPath $original -PathType Leaf)) { throw "原始插件不存在" }
        if (-not (Test-Path -LiteralPath $translated -PathType Leaf)) { throw "暂存翻译插件不存在" }
        if ([IO.Path]::GetExtension($original).ToLowerInvariant() -notin @('.esp', '.esm', '.esl')) { throw "原始路径不是插件文件" }
        if ([IO.Path]::GetExtension($translated).ToLowerInvariant() -ne [IO.Path]::GetExtension($original).ToLowerInvariant()) { throw "插件扩展名不一致" }
        if (Test-Path -LiteralPath $localBackup) { throw "同一时间戳的本地备份已存在" }

        New-Item -ItemType Directory -Force -Path (Split-Path $centralBackup) | Out-Null

        # 先验证 Spriggit 产物，失败时不触碰原始插件。
        & $Spriggit serialize -i $translated -o $preVerify -g SkyrimSE -p Spriggit.Yaml -v 0.40.0 -c -u *> $null
        if ($LASTEXITCODE -ne 0) { throw "暂存翻译插件回读失败" }

        Copy-Item -LiteralPath $original -Destination $localBackup
        Copy-Item -LiteralPath $original -Destination $centralBackup
        Copy-Item -LiteralPath $translated -Destination $original -Force

        # 替换后再次回读；失败就从同一时间戳备份恢复。
        & $Spriggit serialize -i $original -o $postVerify -g SkyrimSE -p Spriggit.Yaml -v 0.40.0 -c -u *> $null
        if ($LASTEXITCODE -ne 0) {
            Copy-Item -LiteralPath $localBackup -Destination $original -Force
            $status = 'ROLLED_BACK'
            $detail = '替换后 Spriggit 回读失败，已恢复本地 .bak'
        } else {
            $status = 'APPLIED'
            $detail = "备份：$localBackup"
        }
    } catch {
        if (Test-Path -LiteralPath $localBackup) {
            Copy-Item -LiteralPath $localBackup -Destination $original -Force
            $status = 'ROLLED_BACK'
            $detail = $_.Exception.Message + '；已恢复本地 .bak'
        } else {
            $status = 'SKIPPED'
            $detail = $_.Exception.Message
        }
    }

    $rows += [pscustomobject]@{
        ModName = $modName
        OriginalPlugin = $original
        TranslatedPlugin = $translated
        Status = $status
        Detail = $detail
        LocalBackup = if (Test-Path -LiteralPath $localBackup) { $localBackup } else { '' }
        CentralBackup = if (Test-Path -LiteralPath $centralBackup) { $centralBackup } else { '' }
    }
}

$report = Join-Path $runRoot 'apply-report.csv'
$rows | Export-Csv -LiteralPath $report -NoTypeInformation -Encoding UTF8
$rows | Format-Table -AutoSize
Write-Output "REPORT=$report"
Write-Output "BACKUP_ROOT=$runRoot"
