# Step 2 Testing Script
# Validates backpressure, monitoring, and robust shutdown

Write-Host "=== Step 2 Implementation Test ===" -ForegroundColor Cyan
Write-Host "Backpressure + Monitoring + Robust Shutdown" -ForegroundColor Cyan
Write-Host ""

# Check dependencies from Step 1
Write-Host "Checking Step 1 prerequisites..." -ForegroundColor Yellow

$transcriberContent = Get-Content "backend\transcriber.py" -Raw
if ($transcriberContent -notmatch "self\.lock = threading\.Lock\(\)") {
    Write-Host "  ✗ Step 1 not applied (per-stream locks missing)" -ForegroundColor Red
    Write-Host "    Apply Step 1 first" -ForegroundColor White
    exit 1
}

Write-Host "  ✓ Step 1 applied" -ForegroundColor Green

# Verify Step 2 changes
Write-Host ""
Write-Host "Verifying Step 2 changes..." -ForegroundColor Yellow

if ($transcriberContent -match "self\.last_enqueued_ts = 0\.0") {
    Write-Host "  ✓ Health monitoring fields added" -ForegroundColor Green
} else {
    Write-Host "  ✗ Health monitoring fields not found" -ForegroundColor Red
    exit 1
}

if ($transcriberContent -match "queue\.Queue\(maxsize=150\)") {
    Write-Host "  ✓ Bounded queues (maxsize=150)" -ForegroundColor Green
} else {
    Write-Host "  ✗ Bounded queues not found" -ForegroundColor Red
    exit 1
}

if ($transcriberContent -match "self\.stop_event = threading\.Event\(\)") {
    Write-Host "  ✓ Stop event for clean shutdown" -ForegroundColor Green
} else {
    Write-Host "  ✗ Stop event not found" -ForegroundColor Red
    exit 1
}

if ($transcriberContent -match "worker_thread\.join\(timeout=2\.0\)") {
    Write-Host "  ✓ Thread join with timeout" -ForegroundColor Green
} else {
    Write-Host "  ✗ Thread join not found" -ForegroundColor Red
    exit 1
}

if ($transcriberContent -match "\[HEALTH") {
    Write-Host "  ✓ Health heartbeat logging" -ForegroundColor Green
} else {
    Write-Host "  ✗ Health heartbeat not found" -ForegroundColor Red
    exit 1
}

$analyzerContent = Get-Content "backend\signals_analyzer.py" -Raw
if ($analyzerContent -match "buffer_size - 100") {
    Write-Host "  ✓ Bounded analysis input (100 lines)" -ForegroundColor Green
} else {
    Write-Host "  ✗ Bounded analysis input not found" -ForegroundColor Red
    exit 1
}

$engineContent = Get-Content "backend\audio_engine.py" -Raw
if ($engineContent -match "last_tcp_rx_ts") {
    Write-Host "  ✓ TCP receive timestamp tracking" -ForegroundColor Green
} else {
    Write-Host "  ✗ TCP receive timestamp tracking not found" -ForegroundColor Red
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
Write-Host "=== STEP 2 TEST CHECKLIST ===" -ForegroundColor Yellow
Write-Host ""
Write-Host "TEST 1: Health Heartbeat (5 minutes)" -ForegroundColor White
Write-Host "  1. Open browser: http://localhost:8000" -ForegroundColor Gray
Write-Host "  2. Click 'Start Audio'" -ForegroundColor Gray
Write-Host "  3. Speak continuously for 1 minute" -ForegroundColor Gray
Write-Host "  4. Verify health heartbeats appear every second:" -ForegroundColor Gray
Write-Host "     [HEALTH A] enq_age=0.02s sent_age=0.03s q=4 drop=0 reconn=1" -ForegroundColor Gray
Write-Host "     [HEALTH B] enq_age=0.01s sent_age=0.02s q=2 drop=0 reconn=0" -ForegroundColor Gray
Write-Host "  5. Verify ages stay < 0.1s normally" -ForegroundColor Gray
Write-Host "  6. Verify queue depth 0-10 normally" -ForegroundColor Gray
Write-Host "  7. Verify no drops (drop=0)" -ForegroundColor Gray
Write-Host ""
Write-Host "TEST 2: Multi-Hour Stability (10+ minutes)" -ForegroundColor White
Write-Host "  1. Leave audio running for 10+ minutes" -ForegroundColor Gray
Write-Host "  2. Speak intermittently" -ForegroundColor Gray
Write-Host "  3. Check Task Manager:" -ForegroundColor Gray
Write-Host "     - Memory: Should stay ~100-200 MB" -ForegroundColor Gray
Write-Host "     - Threads: Should stay 8-10" -ForegroundColor Gray
Write-Host "  4. Verify health heartbeats continue" -ForegroundColor Gray
Write-Host "  5. Verify no unbounded growth" -ForegroundColor Gray
Write-Host ""
Write-Host "TEST 3: Clean Shutdown (2 minutes)" -ForegroundColor White
Write-Host "  1. Click 'Stop Audio'" -ForegroundColor Gray
Write-Host "  2. Verify logs show:" -ForegroundColor Gray
Write-Host "     [STREAM-A] Stop event set" -ForegroundColor Gray
Write-Host "     [STREAM-A] Waiting for worker thread to exit (timeout=2s)" -ForegroundColor Gray
Write-Host "     [STREAM-A] Worker thread exited cleanly" -ForegroundColor Gray
Write-Host "     [STREAM-B] Worker thread exited cleanly" -ForegroundColor Gray
Write-Host "     [TRANSCRIBER] Shutdown complete" -ForegroundColor Gray
Write-Host "  3. Verify PowerShell prompt returns within 3 seconds" -ForegroundColor Gray
Write-Host "  4. Verify no 'WARNING: Worker thread did not exit' messages" -ForegroundColor Gray
Write-Host ""
Write-Host "TEST 4: Analysis Backpressure (3 minutes)" -ForegroundColor White
Write-Host "  1. Speak quickly and continuously for 2 minutes" -ForegroundColor Gray
Write-Host "  2. Verify analysis logs show:" -ForegroundColor Gray
Write-Host "     [ANALYSIS] Starting analysis on 100 transcript lines" -ForegroundColor Gray
Write-Host "     [ANALYSIS] Completed in 8.53s, analyzed 100 lines" -ForegroundColor Gray
Write-Host "  3. Verify only 100 lines analyzed (not all buffer)" -ForegroundColor Gray
Write-Host "  4. If overlap:" -ForegroundColor Gray
Write-Host "     [ANALYSIS] Skipped: analysis already in progress" -ForegroundColor Gray
Write-Host ""
Write-Host "SUCCESS CRITERIA:" -ForegroundColor Yellow
Write-Host "  ✓ Health heartbeats appear every second" -ForegroundColor Green
Write-Host "  ✓ Ages < 0.1s normally" -ForegroundColor Green
Write-Host "  ✓ Queue depth < 150 always" -ForegroundColor Green
Write-Host "  ✓ Memory stable (~100-200 MB)" -ForegroundColor Green
Write-Host "  ✓ Thread count stable (8-10)" -ForegroundColor Green
Write-Host "  ✓ Clean shutdown < 3 seconds" -ForegroundColor Green
Write-Host "  ✓ Analysis bounded to 100 lines" -ForegroundColor Green
Write-Host ""
Write-Host "Press Ctrl+C to stop server when done" -ForegroundColor Yellow
Write-Host ""

# Start server
python -m uvicorn backend.main:app --reload
