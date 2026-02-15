# AI Shadow Coach - Test & Lint Commands for Windows PowerShell
# Run these commands to verify code quality

Write-Host "`n====================================" -ForegroundColor Cyan
Write-Host "AI SHADOW COACH - QUALITY CHECKS" -ForegroundColor Cyan
Write-Host "====================================`n" -ForegroundColor Cyan

# Install dev dependencies if needed
Write-Host "[1/6] Installing dev dependencies..." -ForegroundColor Yellow
pip install -e ".[dev]" --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Host "Failed to install dependencies" -ForegroundColor Red
    exit 1
}

# Run Ruff linter
Write-Host "`n[2/6] Running Ruff linter..." -ForegroundColor Yellow
ruff check backend/ tests/
$ruff_exit = $LASTEXITCODE

# Run Ruff formatter check
Write-Host "`n[3/6] Checking code formatting..." -ForegroundColor Yellow
ruff format --check backend/ tests/
$format_exit = $LASTEXITCODE

# Run mypy type checking
Write-Host "`n[4/6] Running mypy type checker..." -ForegroundColor Yellow
mypy backend/ --no-error-summary 2>$null
$mypy_exit = $LASTEXITCODE

# Run pytest unit tests
Write-Host "`n[5/6] Running pytest unit tests..." -ForegroundColor Yellow
pytest tests/ -v --tb=short -m "not slow"
$pytest_exit = $LASTEXITCODE

# Run soak test (2 minutes)
Write-Host "`n[6/6] Running soak test (2 min)..." -ForegroundColor Yellow
python tests/test_soak.py --duration 120 --rate 2.0
$soak_exit = $LASTEXITCODE

# Summary
Write-Host "`n====================================" -ForegroundColor Cyan
Write-Host "QUALITY CHECK SUMMARY" -ForegroundColor Cyan
Write-Host "====================================`n" -ForegroundColor Cyan

$all_passed = $true

if ($ruff_exit -eq 0) {
    Write-Host "[OK] Ruff linter" -ForegroundColor Green
} else {
    Write-Host "[FAIL] Ruff linter" -ForegroundColor Red
    $all_passed = $false
}

if ($format_exit -eq 0) {
    Write-Host "[OK] Code formatting" -ForegroundColor Green
} else {
    Write-Host "[FAIL] Code formatting" -ForegroundColor Red
    $all_passed = $false
}

if ($mypy_exit -eq 0) {
    Write-Host "[OK] mypy type checking" -ForegroundColor Green
} else {
    Write-Host "[WARN] mypy type checking" -ForegroundColor Yellow
    # mypy warnings don't fail the build
}

if ($pytest_exit -eq 0) {
    Write-Host "[OK] pytest unit tests" -ForegroundColor Green
} else {
    Write-Host "[FAIL] pytest unit tests" -ForegroundColor Red
    $all_passed = $false
}

if ($soak_exit -eq 0) {
    Write-Host "[OK] soak test" -ForegroundColor Green
} else {
    Write-Host "[FAIL] soak test" -ForegroundColor Red
    $all_passed = $false
}

Write-Host "`n====================================`n" -ForegroundColor Cyan

if ($all_passed) {
    Write-Host "ALL CHECKS PASSED" -ForegroundColor Green
    exit 0
} else {
    Write-Host "SOME CHECKS FAILED" -ForegroundColor Red
    exit 1
}
