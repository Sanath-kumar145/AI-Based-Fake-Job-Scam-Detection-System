$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path "$PSScriptRoot\..\..\..\..").Path
$FrontendDir = Join-Path $RepoRoot "frontend"
$BackendPython = Join-Path $RepoRoot "backend\venv\Scripts\python.exe"
$BackendScript = Join-Path $PSScriptRoot "run_e2e_backend.py"

$env:E2E_ADMIN_EMAIL = "e2e.admin@jobshield.test"
$rngBytes = New-Object byte[] 12
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($rngBytes)
$env:E2E_ADMIN_PASSWORD = "AdminE2e" + ([Convert]::ToBase64String($rngBytes) -replace '[^A-Za-z0-9]','A') + "9"
$env:E2E_BACKEND_ORIGIN = "http://127.0.0.1:5055"
$env:E2E_BASE_URL = "http://127.0.0.1:5173"
$env:VITE_API_BASE_URL = "http://127.0.0.1:5055/api"

$backendProc = $null
$frontendProc = $null
$exitCode = 1

try {
    $backendProc = Start-Process -FilePath $BackendPython -ArgumentList $BackendScript -PassThru -WindowStyle Hidden
    $frontendProc = Start-Process -FilePath "node" -ArgumentList "./node_modules/vite/bin/vite.js","--port","5173","--host","127.0.0.1","--strictPort" -WorkingDirectory $FrontendDir -PassThru -WindowStyle Hidden

    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 1
        try {
            $b = Invoke-WebRequest -Uri "http://127.0.0.1:5055/__e2e__/status" -UseBasicParsing -TimeoutSec 2
            $f = Invoke-WebRequest -Uri "http://127.0.0.1:5173" -UseBasicParsing -TimeoutSec 2
            if ($b.StatusCode -eq 200 -and $f.StatusCode -eq 200) {
                Write-Output "E2E_STATUS: $($b.Content)"
                $ready = $true
                break
            }
        } catch {
            # still starting
        }
    }

    if (-not $ready) {
        throw "Timed out waiting for isolated E2E backend (5055) or frontend (5173)."
    }

    Set-Location $FrontendDir
    & node ./node_modules/@playwright/test/cli.js test --config=playwright.phase6j12.config.js
    $exitCode = $LASTEXITCODE
} finally {
    if ($frontendProc -and -not $frontendProc.HasExited) {
        Stop-Process -Id $frontendProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($backendProc -and -not $backendProc.HasExited) {
        Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue
    }
    Remove-Item Env:E2E_ADMIN_PASSWORD -ErrorAction SilentlyContinue
    Remove-Item Env:VITE_API_BASE_URL -ErrorAction SilentlyContinue
}

exit $exitCode
