# 智比购毕业设计附件打包（排除 venv / node_modules / 大模型等）
# 用法: powershell -ExecutionPolicy Bypass -File scripts\package_attachment.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$OutDir = "D:\项目附件"
if (-not (Test-Path $OutDir)) { New-Item -ItemType Directory -Path $OutDir | Out-Null }

$ZipName = "zhibigou_attachment_" + (Get-Date -Format "yyyyMMdd") + ".zip"
$ZipPath = Join-Path $OutDir $ZipName
$ManualDst = Join-Path $Root "ATTACHMENT_MANUAL.md"
Get-ChildItem $OutDir -Filter "*.md" -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match "说明书" } |
    Select-Object -First 1 |
    ForEach-Object { Copy-Item -Force $_.FullName $ManualDst }

$ExcludeDirNames = @(
    "venv", "node_modules", ".git", "__pycache__", ".pytest_cache",
    "category_classifier", "cookies", ".cursor", "mcps", "agent-transcripts",
    "test_results", ".vite"
)
$ExcludeFilePatterns = @(
    "*.pyc", "*.pyo", ".env", ".env.local", "*.log",
    "PROJECT_FULL_EXPORT.txt", "nul"
)
$ExcludePathFragments = @(
    "\backend\models\category_classifier\",
    "\frontend\node_modules\",
    "\venv\",
    "\cookies\",
    "\docs\",
    "\thesis_",
    "PROJECT_FULL_EXPORT",
    "\test_results"
)

function Should-Exclude([string]$FullPath) {
    $rel = $FullPath.Substring($Root.Length).TrimStart("\")
    foreach ($frag in $ExcludePathFragments) {
        if ($FullPath -like "*$frag*") { return $true }
    }
    $parts = $rel -split "[\\/]"
    foreach ($p in $parts) {
        if ($ExcludeDirNames -contains $p) { return $true }
    }
    $leaf = Split-Path -Leaf $FullPath
    foreach ($pat in $ExcludeFilePatterns) {
        if ($leaf -like $pat) { return $true }
    }
    return $false
}

$Required = @(
    "app.py", "init_db.py", "generate_test_data.py", "requirements.txt", ".env.example",
    "data\demo_seed_products.json", "backend\web\static\dist\index.html",
    "ATTACHMENT_MANUAL.md"
)
foreach ($r in $Required) {
    if (-not (Test-Path (Join-Path $Root $r))) {
        throw "Missing required file: $r"
    }
}

if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }

Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::Open($ZipPath, [System.IO.Compression.ZipArchiveMode]::Create)

try {
    $files = Get-ChildItem -Path $Root -Recurse -File -Force |
        Where-Object { -not (Should-Exclude $_.FullName) }
    $count = 0
    foreach ($f in $files) {
        $entryName = $f.FullName.Substring($Root.Length).TrimStart("\", "/").Replace("\", "/")
        if ($entryName -match "^(scripts/)?package_attachment") { continue }
        [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $f.FullName, $entryName)
        $count++
    }
}
finally {
    $zip.Dispose()
}

$sizeMb = (Get-Item $ZipPath).Length / 1MB
Write-Host ""
Write-Host "已生成: $ZipPath"
Write-Host ("文件数: {0}  体积: {1:N2} MB" -f $count, $sizeMb)
if ($sizeMb -gt 50) {
    Write-Warning "Zip exceeds 50 MB - check excluded folders."
}
