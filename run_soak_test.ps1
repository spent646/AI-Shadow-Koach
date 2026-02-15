# Run soak test with custom parameters
param(
    [int]$Duration = 120,
    [double]$Rate = 2.0
)

Write-Host "Running soak test (duration=${Duration}s, rate=${Rate}Hz)..." -ForegroundColor Cyan
python tests/test_soak.py --duration $Duration --rate $Rate
