========================================================================================
#Requires -Version 5.1
<#
.SYNOPSIS
  系统升级前：备份 MySQL、ecommerce_price_comparison 项目代码、.env、pip 锁定、环境快照。

.DESCRIPTION
  默认在项目根目录上一级为 scripts\ ，备份写入 BackupParent\ecommerce_backup_<时间戳>\
  需要：本机已安装 mysqldump（MySQL Client），且在 PATH 中；或在 -MysqldumpPath 指定。

.PARAMETER ProjectRoot
  项目根目录（含 app.py、.env、venv 的目录）

.PARAMETER BackupParent
  备份父目录，其下会新建 ecommerce_backup_YYYYMMDD_HHmmss

.PARAMETER SkipDatabase
  跳过 mysqldump（无 MySQL 或仅想备份文件时）

.PARAMETER MysqldumpPath
  mysqldump.exe 完整路径；不填则从 PATH 查找

.PARAMETER ExcludeGit
  复制代码时排除 .git（减小体积）

.EXAMPLE
  .\scripts\backup_before_upgrade.ps1

.EXAMPLE
  .\scripts\backup_before_upgrade.ps1 -BackupParent "D:\MyBackups" -ExcludeGit
#>
param(
    [string]$ProjectRoot = "",
    [string]$BackupParent = "",
    [switch]$SkipDatabase,
    [string]$MysqldumpPath = "",
    [switch]$ExcludeGit
)

$ErrorActionPreference = "Stop"

# 项目根：脚本位于 <root>\scripts\
if (-not $ProjectRoot) {
    $ProjectRoot = Split-Path -Parent $PSScriptRoot
}
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path

if (-not $BackupParent) {
    $BackupParent = Join-Path ([Environment]::GetFolderPath("UserProfile")) "ecommerce_upgrade_backups"
}
New-Item -ItemType Directory -Force -Path $BackupParent | Out-Null

$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Dest = Join-Path $BackupParent "ecommerce_backup_$stamp"
New-Item -ItemType Directory -Force -Path $Dest | Out-Null

Write-Host "==> Backup destination: $Dest" -ForegroundColor Cyan

function Read-DotEnv {
    param([string]$EnvPath)
    $map = @{}
    if (-not (Test-Path -LiteralPath $EnvPath)) { return $map }
    Get-Content -LiteralPath $EnvPath -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) { return }
        $idx = $line.IndexOf("=")
        if ($idx -lt 1) { return }
        $k = $line.Substring(0, $idx).Trim()
        $v = $line.Substring($idx + 1).Trim()
        if ($v.StartsWith('"') -and $v.EndsWith('"')) { $v = $v.Substring(1, $v.Length - 2) }
        if ($v.StartsWith("'") -and $v.EndsWith("'")) { $v = $v.Substring(1, $v.Length - 2) }
        $map[$k] = $v
    }
    $map
}

# ---------- 1) .env ----------
$envFile = Join-Path $ProjectRoot ".env"
$envExample = Join-Path $ProjectRoot ".env.example"
if (Test-Path -LiteralPath $envFile) {
    Copy-Item -LiteralPath $envFile -Destination (Join-Path $Dest "dotenv.env") -Force
    Write-Host "[OK] Copied .env -> dotenv.env (rename to .env when restoring)" -ForegroundColor Green
}
else {
    Write-Host "[WARN] No .env in project root; copy dotenv manually if needed." -ForegroundColor Yellow
}
if (Test-Path -LiteralPath $envExample) {
    Copy-Item -LiteralPath $envExample -Destination (Join-Path $Dest "env.example") -Force
}

# ---------- 2) MySQL dump ----------
$dot = Read-DotEnv $envFile
$dbHost = if ($dot["DB_HOST"]) { $dot["DB_HOST"] } else { "localhost" }
$dbPort = if ($dot["DB_PORT"]) { $dot["DB_PORT"] } else { "3306" }
$dbUser = if ($dot["DB_USER"]) { $dot["DB_USER"] } else { "root" }
$dbPass = if ($dot["DB_PASSWORD"]) { $dot["DB_PASSWORD"] } else { "" }
$dbName = if ($dot["DB_NAME"]) { $dot["DB_NAME"] } else { "ecommerce_price_comparison" }

$sqlOut = Join-Path $Dest "$dbName.sql"
if (-not $SkipDatabase) {
    $dumpExe = $MysqldumpPath
    if (-not $dumpExe) {
        $dumpExe = (Get-Command mysqldump -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
    }
    if (-not $dumpExe -or -not (Test-Path -LiteralPath $dumpExe)) {
        Write-Host "[FAIL] mysqldump not found. Install MySQL client or use -MysqldumpPath 'C:\...\mysqldump.exe' or -SkipDatabase" -ForegroundColor Red
        exit 1
    }
    Write-Host "==> mysqldump -> $sqlOut (database: $dbName)" -ForegroundColor Cyan
    $sqlOutNormalized = ($sqlOut -replace '\\', '/')
    $argList = @(
        "-h", $dbHost,
        "--port=$dbPort",
        "-u", $dbUser,
        "--single-transaction",
        "--routines",
        "--triggers",
        "--default-character-set=utf8mb4",
        "--result-file=$sqlOutNormalized",
        $dbName
    )
    # 密码通过环境变量（避免出现在进程参数中；仍注意工作站安全）
    $prevPwd = $env:MYSQL_PWD
    try {
        $env:MYSQL_PWD = $dbPass
        & $dumpExe @argList
        if ($LASTEXITCODE -ne 0 -and $null -ne $LASTEXITCODE) {
            throw "mysqldump exit code $LASTEXITCODE"
        }
    }
    finally {
        if ($null -eq $prevPwd) { Remove-Item Env:MYSQL_PWD -ErrorAction SilentlyContinue }
        else { $env:MYSQL_PWD = $prevPwd }
    }
    $sz = (Get-Item -LiteralPath $sqlOut).Length
    if ($sz -lt 256) {
        Write-Host "[WARN] SQL file is very small ($sz bytes); check credentials or empty DB." -ForegroundColor Yellow
    }
    Write-Host "[OK] Database dump ($([math]::Round($sz/1KB,1)) KB)" -ForegroundColor Green
}
else {
    Write-Host "[SKIP] Database (-SkipDatabase)" -ForegroundColor Yellow
}

# ---------- 3) pip freeze ----------
$freezeOut = Join-Path $Dest "pip_freeze_exact.txt"
$pipPy = $null
if (Test-Path (Join-Path $ProjectRoot "venv\Scripts\python.exe")) {
    $pipPy = Join-Path $ProjectRoot "venv\Scripts\python.exe"
}
else {
    $pipPy = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
}
if ($pipPy -and (Test-Path -LiteralPath $pipPy)) {
    & $pipPy -m pip freeze | Set-Content -LiteralPath $freezeOut -Encoding UTF8
    Write-Host "[OK] pip freeze -> pip_freeze_exact.txt (interpreter: $pipPy)" -ForegroundColor Green
}
else {
    Write-Host "[WARN] No venv\Scripts\python.exe or python in PATH; skip pip freeze." -ForegroundColor Yellow
}

# ---------- 4) 环境快照 ----------
$snap = Join-Path $Dest "environment_snapshot.txt"
$lines = @()
$lines += "Backup time (local): $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
$lines += "Project root: $ProjectRoot"
$lines += ""
$lines += "--- python ---"
if ($pipPy -and (Test-Path -LiteralPath $pipPy)) {
    $lines += (& $pipPy -V 2>&1 | Out-String).Trim()
}
else {
    $lines += "python: (not recorded)"
}
$lines += ""
$lines += "--- mysql client ---"
$mysqlBin = Get-Command mysql -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if ($mysqlBin) {
    try {
        $ver = & mysql --version 2>&1 | Out-String
        $lines += $ver.Trim()
    }
    catch { $lines += "mysql --version failed" }
}
else {
    $lines += "mysql CLI not in PATH"
}
$lines += ""
$lines += "--- database (from .env) ---"
$lines += "DB_HOST=$dbHost"
$lines += "DB_PORT=$dbPort"
$lines += "DB_NAME=$dbName"
$lines += "DB_USER=$dbUser"
$lines += "(password not stored in this file)"
$lines | Set-Content -LiteralPath $snap -Encoding UTF8
Write-Host "[OK] environment_snapshot.txt" -ForegroundColor Green

# ---------- 5) 代码树（排除 venv / 缓存）----------
$codeDest = Join-Path $Dest "project_code"
New-Item -ItemType Directory -Force -Path $codeDest | Out-Null

$excludeDirs = @(
    "venv", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules", ".tox"
)
if ($ExcludeGit) { $excludeDirs += ".git" }

$robocopyArgs = @(
    $ProjectRoot,
    $codeDest,
    "/E",
    "/XD"
) + $excludeDirs + @(
    "/XF", "*.pyc",
    "/NFL", "/NDL", "/NJH", "/NJS", "/nc", "/ns", "/np"
)

robocopy @robocopyArgs | Out-Null
$rc = $LASTEXITCODE
# robocopy: 0–7 均视为成功（1=已复制文件等）
if ($rc -ge 8) {
    Write-Host "[FAIL] robocopy exit $rc" -ForegroundColor Red
    exit $rc
}
Write-Host "[OK] Code copy -> project_code\ (venv/__pycache__ 已排除)" -ForegroundColor Green

# ---------- 6) README ----------
$readme = Join-Path $Dest "README_BACKUP.txt"
@(
    "ecommerce_price_comparison — upgrade backup",
    "Restore: see docs/ENVIRONMENT_AUDIT_AND_RECOVERY.md (Part 3).",
    "",
    "Contents:",
    "  dotenv.env      -> rename to .env in project root",
    "  $dbName.sql  -> mysql ... < file.sql",
    "  pip_freeze_exact.txt -> pip install -r (in new venv)",
    "  project_code/ -> copy or use as new working tree",
    "  environment_snapshot.txt -> versions reference",
    ""
) | Set-Content -LiteralPath $readme -Encoding UTF8

Write-Host ""
Write-Host "Done. Next: move $Dest to USB/cloud (encrypt if .env + DB)." -ForegroundColor Cyan
exit 0


========