# 把一个 UE 端 Python 脚本投给常驻无头编辑器执行，并取回结果 JSON。
#
# 前提：目标机上有一个「盯目录 → 执行 → 写 out\<名字>.json」的轮询器（起编辑器时就挂上）。
# 这个轮询器不在本 skill 里——任何能实现该约定的都行，约定只有两条：
#   1. 脚本放进 <RemoteJobDir>/*.py，文件名即任务名；
#   2. 执行完把脚本里的 result 变量 JSON 序列化写到 <RemoteJobDir>/out/<名字>.json。
#
# 用法（本机）：
#   .\ue_job.ps1 -JobPath .\verify_retarget.py -RemoteJobDir D:/ue_jobs
# 用法（远程）：
#   .\ue_job.ps1 -JobPath .\verify_retarget.py -RemoteHost 10.0.0.5 -RemoteUser me `
#       -KeyPath C:\Users\me\.ssh\id_ed25519 -RemoteJobDir /home/me/ue_jobs
#
# 传文件与取结果都走 scp / 本地复制：Windows 控制台是 GBK，用 ssh 回显大段中文会乱码。
param(
    [Parameter(Mandatory = $true)][string]$JobPath,
    [int]$TimeoutSeconds = 300,
    [string]$RemoteHost = 'localhost',
    [string]$RemoteUser = '',
    [string]$KeyPath = '',
    [string]$RemoteJobDir = '',
    [string]$RemoteInboxDir = '',
    [string]$ResultDir = '',
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
$jobName = [System.IO.Path]::GetFileNameWithoutExtension($JobPath)
$isLocal = $RemoteHost -in @('localhost', '127.0.0.1', '.')
if (-not $RemoteJobDir) { throw '需要 -RemoteJobDir（轮询器盯的目录）' }
if (-not $RemoteInboxDir) { $RemoteInboxDir = $RemoteJobDir }
if (-not $ResultDir) { $ResultDir = Join-Path $PSScriptRoot 'results' }
New-Item -ItemType Directory -Force -Path $ResultDir | Out-Null
$localResult = Join-Path $ResultDir ($jobName + '.json')
if (Test-Path $localResult) { Remove-Item $localResult -Force }

$sshArgs = @()
$scpArgs = @()
if ($KeyPath) { $sshArgs += @('-i', $KeyPath); $scpArgs += @('-i', $KeyPath) }
if (-not $isLocal) {
    if (-not $RemoteUser) { throw '远程执行需要 -RemoteUser' }
    # 没配免密时不要卡在密码提示上：直接失败，让调用者补 -KeyPath
    $sshArgs += @('-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10')
    $scpArgs += @('-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10')
}
$target = if ($RemoteUser) { "$RemoteUser@$RemoteHost" } else { $RemoteHost }

function Invoke-Remote([string]$Command) {
    if ($isLocal) {
        & cmd /c $Command | Out-Null
    } else {
        & ssh @sshArgs $target $Command | Out-Null
    }
}

# 清掉远端同名旧结果，避免读到上一次的值（结果在 out\ 下，别删错位置）
Invoke-Remote "del /Q $(($RemoteJobDir -replace '/', '\'))\out\$jobName.json"

# 先落 inbox 再原子 move 进被轮询的目录：避免轮询器读到写了一半的脚本
if ($isLocal) {
    Copy-Item $JobPath (Join-Path $RemoteInboxDir ($jobName + '.py')) -Force
    Move-Item (Join-Path $RemoteInboxDir ($jobName + '.py')) (Join-Path $RemoteJobDir ($jobName + '.py')) -Force
} else {
    & scp @scpArgs -q $JobPath "${target}:$RemoteInboxDir/$jobName.py"
    if ($LASTEXITCODE -ne 0) { throw "上传失败：$JobPath" }
    Invoke-Remote "move /Y $(($RemoteInboxDir -replace '/', '\'))\$jobName.py $(($RemoteJobDir -replace '/', '\'))\$jobName.py"
}

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 1200
    if ($isLocal) {
        $remoteFile = Join-Path $RemoteJobDir ('out\' + $jobName + '.json')
        if (Test-Path $remoteFile) { Copy-Item $remoteFile $localResult -Force; break }
    } else {
        & scp @scpArgs -q "${target}:$RemoteJobDir/out/$jobName.json" $localResult 2>$null
        if (Test-Path $localResult) { break }
    }
}
if (-not (Test-Path $localResult)) {
    throw "任务 $jobName $TimeoutSeconds 秒内没有结果（编辑器没起 / 脚本卡住 / 脚本抛异常都会这样）"
}

$text = Get-Content $localResult -Raw -Encoding UTF8
if (-not $Quiet) { $text }
return $text
