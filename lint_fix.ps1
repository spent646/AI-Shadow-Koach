# Quick lint/format commands

# Lint and auto-fix
Write-Host "Running ruff linter with auto-fix..." -ForegroundColor Cyan
ruff check backend/ tests/ --fix

# Format code
Write-Host "Formatting code with ruff..." -ForegroundColor Cyan
ruff format backend/ tests/

Write-Host "Done!" -ForegroundColor Green
