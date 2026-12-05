param(
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$baseUrl = "http://127.0.0.1:$Port"
$nodeExe = "C:\Users\Niranjan\AppData\Local\Programs\nodejs\node.exe"
$env:NUTRICIRCLE_FAST_STARTUP = "1"
$env:E2E_BASE_URL = $baseUrl

$proc = Start-Process -FilePath "python" -ArgumentList "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "$Port" -PassThru -NoNewWindow
try {
    $ready = $false
    for ($i = 0; $i -lt 90; $i++) {
        try {
            $resp = Invoke-RestMethod -Uri "$baseUrl/health" -TimeoutSec 2
            if ($resp.status) { $ready = $true; break }
        } catch {
            Start-Sleep -Milliseconds 1000
        }
    }
    if (-not $ready) { throw "Server failed to become healthy on $baseUrl" }

    & "$PSScriptRoot\smoke.ps1" -BaseUrl $baseUrl

    & $nodeExe "$PSScriptRoot\e2e\golden_path.mjs"
    if ($LASTEXITCODE -ne 0) { throw "golden_path.mjs failed with exit code $LASTEXITCODE" }
}
finally {
    if ($proc -and -not $proc.HasExited) {
        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    }
}
