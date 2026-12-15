$ErrorActionPreference = "Stop"

Write-Host "=== Noktasal Wallpaper Kurulum ===" -ForegroundColor Cyan

# 1. Python kontrolu
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "Python bulunamadi, winget ile kuruluyor..." -ForegroundColor Yellow
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
}

# 2. FFmpeg kontrolu
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Host "FFmpeg bulunamadi, winget ile kuruluyor..." -ForegroundColor Yellow
    winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
}

# 3. Sanal ortam (.venv) ve kutuphaneler
$venvDir = Join-Path $PSScriptRoot ".venv"
if (-not (Test-Path $venvDir)) {
    Write-Host "Sanal ortam (.venv) olusturuluyor..." -ForegroundColor Green
    python -m venv $venvDir
}

$py = Join-Path $venvDir "Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")

Write-Host ""
Write-Host "Kurulum tamamlandi!" -ForegroundColor Green
Write-Host "Hemen test etmek icin (kedili ornek video):" -ForegroundColor Cyan
Write-Host "  .\.venv\Scripts\python.exe ascii_wallpaper.py deneme.mp4" -ForegroundColor White
Write-Host "Kendi videonu surukle-birak ile secmek icin:" -ForegroundColor Cyan
Write-Host "  .\.venv\Scripts\python.exe ascii_wallpaper.py --pick" -ForegroundColor White
