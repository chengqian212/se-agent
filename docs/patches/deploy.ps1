# SE-Agent v3.1 Deploy Script
# Copies all patched files from docs/patches/ to src/
# Run from project root: D:\Qian_Cheng\Documents\Assignment3\软工课设\agent1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$src = Split-Path -Parent $root

Write-Host "=== SE-Agent v3.1 Deploy ===" -ForegroundColor Cyan
Write-Host "Source: $src\docs\patches" 
Write-Host "Target: $src\src"
Write-Host ""

$files = @{
    "phase1_understand.py" = "src\phases\phase1_understand.py"
    "phase3_codegen.py"    = "src\phases\phase3_codegen.py"
    "phase35_review.py"    = "src\phases\phase35_review.py"
    "phase4_testgen.py"    = "src\phases\phase4_testgen.py"
    "phase6_fix.py"        = "src\phases\phase6_fix.py"
    "pipeline.py"          = "src\pipeline.py"
}

foreach ($file in $files.Keys) {
    $from = Join-Path $root $file
    $to = Join-Path $src $files[$file]
    
    if (Test-Path $from) {
        Copy-Item -Path $from -Destination $to -Force
        Write-Host "  OK  $($files[$file])" -ForegroundColor Green
    } else {
        Write-Host "  MISS $file" -ForegroundColor Red
    }
}

Write-Host ""
Write-Host "Deploy complete. Run: python -m src.cli check" -ForegroundColor Cyan
