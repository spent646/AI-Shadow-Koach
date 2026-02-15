# Phase 2: Engine-Side Diagnostics & Crash-Proofing

## Summary
Enhanced `engine/src/main.cpp` with comprehensive structured logging, try/catch protection, and detailed error codes for all critical operations.

## Changes Made

### 1. Main Function - Process-Level Diagnostics

**Before**:
```cpp
int main() {
    std::cout << "Audio Engine v2 - WASAPI Capture" << std::endl;
    std::cout << "Port " << MIC_PORT << " = Microphone" << std::endl;
    std::cout << "Port " << LOOPBACK_PORT << " = Loopback" << std::endl;
    std::cout << "Capturing real audio: 48kHz, mono, int16, 20ms frames" << std::endl;
    std::cout << std::endl;
    
    // Start mic stream server
    std::thread mic_thread(handle_stream, MIC_PORT, "MIC", DEVICE_MIC);
    
    // Start loopback stream server
    std::thread loopback_thread(handle_stream, LOOPBACK_PORT, "LOOPBACK", DEVICE_LOOPBACK);
    
    // Wait for threads
    mic_thread.join();
    loopback_thread.join();
    
    return 0;
}
```

**After**:
```cpp
int main() {
    std::cout << "========================================" << std::endl;
    std::cout << "Audio Engine v2.1 - WASAPI Capture" << std::endl;
    std::cout << "Process ID: " << GetCurrentProcessId() << std::endl;
    std::cout << "Port " << MIC_PORT << " = Microphone" << std::endl;
    std::cout << "Port " << LOOPBACK_PORT << " = Loopback" << std::endl;
    std::cout << "Capturing real audio: 48kHz, mono, int16, 20ms frames" << std::endl;
    std::cout << "========================================" << std::endl;
    std::cout << std::endl;
    
    try {
        std::cout << "[MAIN] Starting MIC TCP server thread..." << std::endl;
        // Start mic stream server
        std::thread mic_thread(handle_stream, MIC_PORT, "MIC", DEVICE_MIC);
        
        std::cout << "[MAIN] Starting LOOPBACK TCP server thread..." << std::endl;
        // Start loopback stream server
        std::thread loopback_thread(handle_stream, LOOPBACK_PORT, "LOOPBACK", DEVICE_LOOPBACK);
        
        std::cout << "[MAIN] Both TCP server threads started, waiting for them to finish..." << std::endl;
        
        // Wait for threads
        mic_thread.join();
        loopback_thread.join();
        
        std::cout << "[MAIN] Both TCP server threads finished" << std::endl;
    }
    catch (const std::exception& e) {
        std::cerr << "[MAIN] EXCEPTION in main: " << e.what() << std::endl;
        return 1;
    }
    catch (...) {
        std::cerr << "[MAIN] UNKNOWN EXCEPTION in main" << std::endl;
        return 2;
    }
    
    std::cout << "[MAIN] Process exiting normally" << std::endl;
    return 0;
}
```

**Changes**:
- Added process ID logging (correlate with backend PID logs)
- Added version bump (v2.1)
- Wrapped in try/catch to prevent unhandled exceptions from crashing
- Returns distinct exit codes (1=exception, 2=unknown exception)
- Added thread lifecycle logging

### 2. TCP Server Thread - Network Operation Logging

**Before** (abbreviated):
```cpp
void handle_stream(int port, const char* stream_name, DeviceType device_type) {
    std::cout << "[" << stream_name << "] === TCP Server thread STARTED ===" << std::endl;
    
    WSADATA wsaData;
    if (WSAStartup(MAKEWORD(2, 2), &wsaData) != 0) {
        std::cerr << "[" << stream_name << "] WSAStartup failed" << std::endl;
        return;
    }
    
    SOCKET listen_socket = socket(AF_INET, SOCK_STREAM, 0);
    if (listen_socket == INVALID_SOCKET) {
        std::cerr << "[" << stream_name << "] Socket creation failed" << std::endl;
        WSACleanup();
        return;
    }
    // ... bind, listen, accept loop
}
```

**After** (abbreviated):
```cpp
void handle_stream(int port, const char* stream_name, DeviceType device_type) {
    std::cout << "[" << stream_name << "] === TCP Server thread STARTED (Thread ID: " << std::this_thread::get_id() << ") ===" << std::endl;
    
    // Wrap entire TCP server thread in try/catch to prevent crashes
    try {
        std::cout << "[" << stream_name << "] Initializing Winsock..." << std::endl;
        WSADATA wsaData;
        int wsaResult = WSAStartup(MAKEWORD(2, 2), &wsaData);
        if (wsaResult != 0) {
            std::cerr << "[" << stream_name << "] FATAL: WSAStartup failed with error " << wsaResult << std::endl;
            return;
        }
        std::cout << "[" << stream_name << "] Winsock initialized (version " << LOBYTE(wsaData.wVersion) << "." << HIBYTE(wsaData.wVersion) << ")" << std::endl;
        
        std::cout << "[" << stream_name << "] Creating TCP socket..." << std::endl;
        SOCKET listen_socket = socket(AF_INET, SOCK_STREAM, 0);
        if (listen_socket == INVALID_SOCKET) {
            int error = WSAGetLastError();
            std::cerr << "[" << stream_name << "] FATAL: Socket creation failed with WSAError " << error << std::endl;
            WSACleanup();
            return;
        }
        std::cout << "[" << stream_name << "] TCP socket created" << std::endl;
        
        // ... more detailed logging for bind, listen, accept
        
        std::cout << "[" << stream_name << "] === TCP server listening on 127.0.0.1:" << port << " ===" << std::endl;
    }
    catch (const std::exception& e) {
        std::cerr << "[" << stream_name << "] EXCEPTION in TCP server thread: " << e.what() << std::endl;
        std::cerr << "[" << stream_name << "] === TCP Server thread EXITING (exception caught) ===" << std::endl;
    }
    catch (...) {
        std::cerr << "[" << stream_name << "] UNKNOWN EXCEPTION in TCP server thread" << std::endl;
        std::cerr << "[" << stream_name << "] === TCP Server thread EXITING (unknown exception) ===" << std::endl;
    }
}
```

**Key Additions**:
- Thread ID logging
- Step-by-step logging (Winsock init, socket creation, SO_REUSEADDR, bind, listen)
- Winsock version logging
- WSAGetLastError() for all socket operations
- Decoded common errors:
  - `10048` = WSAEADDRINUSE (port already in use)
  - `10049` = WSAEADDRNOTAVAIL (address not available)
- Try/catch wrapper prevents thread exceptions from killing process
- "FATAL:" prefix on errors that cause thread exit

### 3. Bind Error Diagnosis

**Added**:
```cpp
if (bind(listen_socket, (sockaddr*)&server_addr, sizeof(server_addr)) == SOCKET_ERROR) {
    int error = WSAGetLastError();
    std::cerr << "[" << stream_name << "] FATAL: Bind failed on port " << port << " with WSAError " << error;
    if (error == 10048) {
        std::cerr << " (WSAEADDRINUSE - port already in use)";
    } else if (error == 10049) {
        std::cerr << " (WSAEADDRNOTAVAIL - address not available)";
    }
    std::cerr << std::endl;
    // ... cleanup
}
```

**Rationale**: Port conflicts are a common startup issue; instant diagnosis speeds debugging

### 4. Audio Capture Thread - WASAPI Initialization Logging

**Before** (abbreviated):
```cpp
void send_wasapi_audio(SOCKET client_socket, const char* stream_name, DeviceType device_type) {
    std::cout << "[" << stream_name << "] === Capture thread STARTED ===" << std::endl;
    HRESULT hr;
    
    // Initialize COM
    hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    if (FAILED(hr)) {
        std::cerr << "[" << stream_name << "] COM initialization failed: 0x" << std::hex << hr << std::endl;
        // ... cleanup and return
    }
    
    // ... more WASAPI init without detailed logging
}
```

**After** (abbreviated):
```cpp
void send_wasapi_audio(SOCKET client_socket, const char* stream_name, DeviceType device_type) {
    std::cout << "[" << stream_name << "] === Capture thread STARTED (Thread ID: " << std::this_thread::get_id() << ") ===" << std::endl;
    HRESULT hr;
    
    // Wrap entire thread in try/catch to prevent unhandled exceptions from killing process
    try {
        // Initialize COM
        std::cout << "[" << stream_name << "] Initializing COM..." << std::endl;
        hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] FATAL: COM initialization failed: 0x" << std::hex << hr << std::dec << std::endl;
            // ... cleanup and return
        }
        std::cout << "[" << stream_name << "] COM initialized successfully" << std::endl;
        
        // Create device enumerator
        std::cout << "[" << stream_name << "] Creating device enumerator..." << std::endl;
        hr = CoCreateInstance(...);
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] FATAL: Failed to create device enumerator: 0x" << std::hex << hr << std::dec << std::endl;
            // ... cleanup
        }
        std::cout << "[" << stream_name << "] Device enumerator created" << std::endl;
        
        // Get default device
        std::cout << "[" << stream_name << "] Getting default " << (device_type == DEVICE_MIC ? "capture" : "render") << " device..." << std::endl;
        hr = pEnumerator->GetDefaultAudioEndpoint(...);
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] FATAL: Failed to get default audio endpoint: 0x" << std::hex << hr << std::dec << std::endl;
            if (hr == 0x80070490) {
                std::cerr << "[" << stream_name << "] Error 0x80070490 = E_NOTFOUND: No audio device found (check if mic/speakers are plugged in)" << std::endl;
            }
            // ... cleanup
        }
        std::cout << "[" << stream_name << "] Default device obtained" << std::endl;
        
        // Continue with detailed logging for each step...
        
        std::cout << "[" << stream_name << "] === Audio capture started successfully ===" << std::endl;
        std::cout << "[" << stream_name << "] Entering audio capture loop..." << std::endl;
        
        // ... capture loop
        
    }
    catch (const std::exception& e) {
        std::cerr << "[" << stream_name << "] EXCEPTION in capture thread: " << e.what() << std::endl;
        std::cerr << "[" << stream_name << "] === Capture thread EXITING (exception caught) ===" << std::endl;
        closesocket(client_socket);
    }
    catch (...) {
        std::cerr << "[" << stream_name << "] UNKNOWN EXCEPTION in capture thread" << std::endl;
        std::cerr << "[" << stream_name << "] === Capture thread EXITING (unknown exception) ===" << std::endl;
        closesocket(client_socket);
    }
}
```

**Key Additions**:
- Thread ID logging
- Step-by-step WASAPI initialization logging (COM, enumerator, device, client, format, capture)
- Success confirmation after each step
- HRESULT codes in hex with std::dec reset
- Decoded common WASAPI errors:
  - `0x80070490` = E_NOTFOUND (no audio device)
  - `0x88890008` = AUDCLNT_E_UNSUPPORTED_FORMAT
  - `0x88890017` = AUDCLNT_E_DEVICE_IN_USE
- Try/catch wrapper prevents crashes
- "FATAL:" prefix on errors causing thread exit
- "Entering audio capture loop" marker (confirms init completed)

### 5. WASAPI Format and Activation Logging

**Added**:
```cpp
// Activate audio client
std::cout << "[" << stream_name << "] Activating audio client..." << std::endl;
hr = pDevice->Activate(...);
if (FAILED(hr)) {
    std::cerr << "[" << stream_name << "] FATAL: Failed to activate audio client: 0x" << std::hex << hr << std::dec << std::endl;
    // ...
}
std::cout << "[" << stream_name << "] Audio client activated" << std::endl;

// Get mix format
std::cout << "[" << stream_name << "] Getting mix format..." << std::endl;
hr = pAudioClient->GetMixFormat(&pwfx);
// ... error handling
std::cout << "[" << stream_name << "] Device format: " << pwfx->nSamplesPerSec << "Hz, " 
          << pwfx->nChannels << " channels, " << pwfx->wBitsPerSample << " bits" << std::endl;

// Initialize audio client
std::cout << "[" << stream_name << "] Initializing audio client (mode: " 
          << (device_type == DEVICE_LOOPBACK ? "LOOPBACK" : "CAPTURE") << ")..." << std::endl;
hr = pAudioClient->Initialize(...);
if (FAILED(hr)) {
    std::cerr << "[" << stream_name << "] FATAL: Failed to initialize audio client: 0x" << std::hex << hr << std::dec << std::endl;
    if (hr == 0x88890008) {
        std::cerr << "[" << stream_name << "] Error 0x88890008 = AUDCLNT_E_UNSUPPORTED_FORMAT" << std::endl;
    } else if (hr == 0x88890017) {
        std::cerr << "[" << stream_name << "] Error 0x88890017 = AUDCLNT_E_DEVICE_IN_USE" << std::endl;
    }
    // ...
}
std::cout << "[" << stream_name << "] Audio client initialized" << std::endl;
```

**Rationale**: Format mismatches and device conflicts are common; explicit logging identifies these instantly

### 6. Cleanup Logging

**Added**:
```cpp
cleanup:
    std::cout << "[" << stream_name << "] Cleaning up audio resources..." << std::endl;
    // Stop audio
    pAudioClient->Stop();
    
    // Release resources
    // ...
    
    std::cout << "[" << stream_name << "] === Capture thread STOPPED (cleanup complete) ===" << std::endl;
```

**Rationale**: Confirms thread reached cleanup (vs. crashed mid-operation)

## Impact

### Before
- Minimal logging (only connection events and major errors)
- No thread IDs (hard to correlate logs)
- No WASAPI step-by-step tracking
- No error code decoding
- Unhandled exceptions could crash entire process
- HRESULT codes without context

### After
- ✅ Every critical operation logged with success/failure
- ✅ Thread IDs for all threads (correlate concurrent operations)
- ✅ Process ID in header (correlate with backend logs)
- ✅ Step-by-step WASAPI initialization (pinpoint failure stage)
- ✅ Decoded error codes (WSAEADDRINUSE, E_NOTFOUND, AUDCLNT_E_*)
- ✅ Try/catch on all threads prevents process crashes
- ✅ "FATAL:" prefix highlights errors causing thread exit
- ✅ "===" markers for major state transitions
- ✅ Hex/Dec formatting for HRESULT and WSAError
- ✅ Distinct exit codes from main (1=exception, 2=unknown)

## Graceful Degradation

**Current Behavior**: If WASAPI init fails, capture thread exits but:
- ✅ TCP server thread remains alive
- ✅ Accept loop continues accepting connections
- ✅ New clients trigger new capture attempts
- ✅ Process stays alive (no full crash)

**Benefit**: Temporary audio device issues (unplugged mic) don't kill the process; reconnecting device allows recovery on next connection.

**Future Enhancement** (not implemented in this phase):
- Retry WASAPI init with exponential backoff in same thread
- Keep TCP connection alive during retry (currently closes socket)
- OR: Run loopback even if mic fails (partial functionality)

## Rebuild Required

After these changes, the engine MUST be rebuilt:
```powershell
cd engine/build
cmake --build . --config Release
```

This creates `engine/build/Release/audio_engine.exe` with the new diagnostics.
