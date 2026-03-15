param(
    [string]$Mode = "direct",
    [string]$ApiUrl = "http://127.0.0.1:8000/analyze"
)

$env:DASHBOARD_MODE = $Mode
$env:DASHBOARD_API_URL = $ApiUrl

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location (Resolve-Path (Join-Path $scriptDir ".."))

$pyVersion = (& python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')").Trim()
if ($LASTEXITCODE -eq 0 -and @("3.11", "3.12") -notcontains $pyVersion) {
    Write-Warning "Detected Python $pyVersion. Recommended version is 3.12 (supported: 3.11/3.12)."
    Write-Host "Rebuild venv example:"
    Write-Host "  py -3.12 -m venv .venv"
    Write-Host "  .\\.venv\\Scripts\\Activate.ps1"
    Write-Host "  python -m pip install --upgrade pip setuptools wheel"
    Write-Host "  pip install -r requirements.txt"
}

Write-Host "Starting dashboard (mode=$Mode)..."
python -m streamlit run dashboard/dashboard_app.py
