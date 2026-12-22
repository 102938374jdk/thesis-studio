param([switch]$Dev, [switch]$NoBrowser, [int]$Port = 8321)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$py = Join-Path $root 'backend\.venv\Scripts\python.exe'
$req = Join-Path $root 'backend\requirements.txt'
$stamp = Join-Path $root 'backend\.venv\.installed'
$web = Join-Path $root 'frontend'

function Assert-Ok($what) { if ($LASTEXITCODE -ne 0) { throw "$what 失敗（代碼 $LASTEXITCODE）" } }

if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw '找不到 Git，請先安裝：winget install Git.Git' }
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw '找不到 Node.js，請先安裝：winget install OpenJS.NodeJS' }

if (-not (Test-Path $py)) {
    Write-Host '建立 Python 虛擬環境'
    python -c "import sys; sys.exit(sys.version_info < (3, 12))"; Assert-Ok '需要 Python 3.12 以上，版本檢查'
    python -m venv --without-pip (Join-Path $root 'backend\.venv'); Assert-Ok '建立虛擬環境'
}
$hash = (Get-FileHash $req).Hash
if (-not (Test-Path $stamp) -or (Get-Content $stamp) -ne $hash) {
    Write-Host '安裝後端套件（約 500 MB，第一次會比較久）'
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install --python $py -r $req }
    else { & $py -m ensurepip | Out-Null; & $py -m pip install -r $req }
    Assert-Ok '安裝後端套件'
    Set-Content $stamp $hash
}
if (-not (Test-Path (Join-Path $web 'node_modules'))) {
    Write-Host '安裝前端套件'
    npm.cmd --prefix $web ci; Assert-Ok '安裝前端套件'
}
$index = Join-Path $web 'dist\index.html'
if (-not $Dev) {
    $newest = Get-ChildItem (Join-Path $web 'src'), (Join-Path $web 'index.html') -Recurse -File | Sort-Object LastWriteTime | Select-Object -Last 1
    if (-not (Test-Path $index) -or (Get-Item $index).LastWriteTime -lt $newest.LastWriteTime) {
        Write-Host '建置前端'
        npm.cmd --prefix $web run build; Assert-Ok '建置前端'
    }
}
$url = "http://127.0.0.1:$Port"
$vite = $null
if ($Dev) {
    $vite = Start-Process npm.cmd -ArgumentList '--prefix', "`"$web`"", 'run', 'dev' -PassThru -NoNewWindow
    $url = 'http://127.0.0.1:5173'
}
if (-not $NoBrowser) {
    Start-Job { param($u, $p) for ($i = 0; $i -lt 60; $i++) { try { Invoke-WebRequest "http://127.0.0.1:$p/api/projects" -UseBasicParsing | Out-Null; Start-Process $u; break } catch { Start-Sleep 1 } } } -ArgumentList $url, $Port | Out-Null
}
Write-Host "論文工作台：$url（關閉這個視窗即停止）"
try {
    $extra = @(); if ($Dev) { $extra = '--reload', '--reload-dir', (Join-Path $root 'backend\app') }
    & $py -m uvicorn app.main:app --app-dir (Join-Path $root 'backend') --host 127.0.0.1 --port $Port @extra
} finally { if ($vite) { taskkill /T /F /PID $vite.Id | Out-Null } }
