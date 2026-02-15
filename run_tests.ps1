# Run just pytest tests (fast)

Write-Host "Running pytest tests..." -ForegroundColor Cyan
pytest tests/ -v --tb=short -m "not slow"
