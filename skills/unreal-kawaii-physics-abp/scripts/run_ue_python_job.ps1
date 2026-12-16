# Submit a Python job to the running Unreal editor's drop-folder poller and wait for its JSON result.
# The poller is installed by H:\stage_1\KeyRipple\Content\Python\init_unreal.py (kr_agent_boot.py):
#   D:\kr_import\ue_jobs\<name>.py  ->  executed on the game thread  ->  D:\kr_import\ue_jobs\out\<name>.json
param(
    [Parameter(Mandatory = $true)][string]$JobScriptPath,
    [int]$TimeoutSeconds = 180,
    [string]$JobName = ""
)

$jobDirectory = "D:\kr_import\ue_jobs"
if (-not (Test-Path -LiteralPath $jobDirectory)) {
    throw "UE Python job folder not found: $jobDirectory (is the editor running and was init_unreal.py loaded?)"
}
if (-not (Test-Path -LiteralPath $JobScriptPath)) {
    throw "Job script not found: $JobScriptPath"
}
if (-not $JobName) {
    $JobName = [System.IO.Path]::GetFileNameWithoutExtension($JobScriptPath)
}
$targetPath = Join-Path $jobDirectory ($JobName + ".py")
$outputPath = Join-Path $jobDirectory ("out\" + $JobName + ".json")
if (Test-Path -LiteralPath $outputPath) {
    Remove-Item -LiteralPath $outputPath -Force
}
# Stage under a non-.py name, then rename: the editor poller can otherwise try to read the
# destination while Copy-Item is still writing it (PermissionError, job lost).
$stagingPath = $targetPath + ".tmp"
Copy-Item -LiteralPath $JobScriptPath -Destination $stagingPath -Force
Move-Item -LiteralPath $stagingPath -Destination $targetPath -Force
Write-Output ("submitted: " + $targetPath + " -> waiting for " + $outputPath)

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while (-not (Test-Path -LiteralPath $outputPath)) {
    if ((Get-Date) -ge $deadline) {
        throw "Timed out after $TimeoutSeconds s waiting for $outputPath"
    }
    Start-Sleep -Milliseconds 300
}
Start-Sleep -Milliseconds 150
Get-Content -LiteralPath $outputPath -Raw -Encoding UTF8
