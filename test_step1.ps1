# Step 1 Testing Script
# Quick validation of critical fixes

Write-Host "=== Step 1 Implementation Test ===" -ForegroundColor Cyan
Write-Host ""

# Check Python version
Write-Host "Checking Python version..." -ForegroundColor Yellow
$pythonVersion = python --version
Write-Host "  $pythonVersion" -ForegroundColor Green

# Check if engine is built
Write-Host ""
Write-Host "Checking if audio engine is built..." -ForegroundColor Yellow
if (Test-Path "engine\build\Release\audio_engine.exe") {
    Write-Host "  ✓ Engine found" -ForegroundColor Green
} else {
    Write-Host "  ✗ Engine not found. Build with:" -ForegroundColor Red
    Write-Host "    cd engine && cmake -B build && cmake --build build --config Release" -ForegroundColor White
    exit 1
}

# Check .env file
Write-Host ""
Write-Host "Checking for .env file..." -ForegroundColor Yellow
if (Test-Path ".env") {
    Write-Host "  ✓ .env found" -ForegroundColor Green
    
    # Check for Deepgram key
    $envContent = Get-Content .env
    if ($envContent -match "DEEPGRAM_API_KEY=") {
        Write-Host "  ✓ DEEPGRAM_API_KEY configured" -ForegroundColor Green
    } else {
        Write-Host "  ✗ DEEPGRAM_API_KEY not found in .env" -ForegroundColor Red
        Write-Host "    Add DEEPGRAM_API_KEY=your_key_here to .env" -ForegroundColor White
        exit 1
    }
} else {
    Write-Host "  ✗ .env not found. Copy env.example to .env" -ForegroundColor Red
    exit 1
}

# Check Python dependencies
Write-Host ""
Write-Host "Checking Python dependencies..." -ForegroundColor Yellow
try {
    python -c "import fastapi, deepgram, google.generativeai" 2>&1 | Out-Null
    Write-Host "  ✓ Dependencies installed" -ForegroundColor Green
} catch {
    Write-Host "  ✗ Dependencies missing. Install with:" -ForegroundColor Red
    Write-Host "    pip install -r requirements.txt" -ForegroundColor White
    exit 1
}

# Verify transcriber changes
Write-Host ""
Write-Host "Verifying Step 1 changes..." -ForegroundColor Yellow

$transcriberContent = Get-Content "backend\transcriber.py" -Raw
if ($transcriberContent -match "self\.lock = threading\.Lock\(\)") {
    Write-Host "  ✓ Per-stream locks added" -ForegroundColor Green
} else {
    Write-Host "  ✗ Per-stream locks not found" -ForegroundColor Red
    exit 1
}

if ($transcriberContent -match "self\.closed_event = threading\.Event\(\)") {
    Write-Host "  ✓ Lock-free Event signaling added" -ForegroundColor Green
} else {
    Write-Host "  ✗ Event signaling not found" -ForegroundColor Red
    exit 1
}

if ($transcriberContent -match "self\.generation = 0") {
    Write-Host "  ✓ Generation guard added" -ForegroundColor Green
} else {
    Write-Host "  ✗ Generation guard not found" -ForegroundColor Red
    exit 1
}

if ($transcriberContent -match "DeepgramClientOptions") {
    Write-Host "  ✓ SDK keepalive enabled" -ForegroundColor Green
} else {
    Write-Host "  ⚠ SDK keepalive not found (may use fallback)" -ForegroundColor Yellow
}

# Verify signals_analyzer changes
$analyzerContent = Get-Content "backend\signals_analyzer.py" -Raw
if ($analyzerContent -match "deque\(maxlen=1000\)") {
    Write-Host "  ✓ Bounded transcript buffer" -ForegroundColor Green
} else {
    Write-Host "  ✗ Bounded buffer not found" -ForegroundColor Red
    exit 1
}

if ($analyzerContent -match "ThreadPoolExecutor") {
    Write-Host "  ✓ Thread pool for analysis" -ForegroundColor Green
} else {
    Write-Host "  ✗ Thread pool not found" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "=== All Pre-Flight Checks Passed ===" -ForegroundColor Green
Write-Host ""

# Offer to start server
Write-Host "Ready to start test server?" -ForegroundColor Cyan
Write-Host "This will start: python -m uvicorn backend.main:app --reload" -ForegroundColor White
Write-Host ""
Write-Host "Press Enter to start, or Ctrl+C to exit" -ForegroundColor Yellow
$null = Read-Host

Write-Host ""
Write-Host "Starting server..." -ForegroundColor Cyan
Write-Host ""
Write-Host "=== TEST CHECKLIST ===" -ForegroundColor Yellow
Write-Host "1. Open browser: http://localhost:8000" -ForegroundColor White
Write-Host "2. Click 'Start Audio'" -ForegroundColor White
Write-Host "3. Speak into mic for 30 seconds" -ForegroundColor White
Write-Host "4. Play system audio for 30 seconds" -ForegroundColor White
Write-Host "5. Verify both streams show transcripts" -ForegroundColor White
Write-Host "6. Click 'Stop Audio'" -ForegroundColor White
Write-Host "7. Verify clean shutdown (no hang)" -ForegroundColor White
Write-Host ""
Write-Host "Look for in logs:" -ForegroundColor Yellow
Write-Host "  - '[STREAM-A][W-xxxxxxxx] Reconnect: using SDK built-in keepalive'" -ForegroundColor White
Write-Host "  - '[TRANSCRIPT][FINAL] Stream A: ...' (your speech)" -ForegroundColor White
Write-Host "  - '[TRANSCRIPT][FINAL] Stream B: ...' (system audio)" -ForegroundColor White
Write-Host "  - NO '1011' timeout errors" -ForegroundColor White
Write-Host ""
Write-Host "Press Ctrl+C to stop server when done" -ForegroundColor Yellow
Write-Host ""

# Start server
python -m uvicorn backend.main:app --reload
