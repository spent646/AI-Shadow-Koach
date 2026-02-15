# Run mypy type checking only

Write-Host "Running mypy type checker..." -ForegroundColor Cyan
mypy backend/ --pretty
