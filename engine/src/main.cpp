// Audio Engine with WASAPI Capture
// Captures microphone and loopback audio and sends via TCP

#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <functiondiscoverykeys_devpkey.h>
#include <iostream>
#include <thread>
#include <chrono>
#include <vector>
#include <cmath>

#pragma comment(lib, "ws2_32.lib")
#pragma comment(lib, "ole32.lib")

// WASAPI constants
const CLSID CLSID_MMDeviceEnumerator = __uuidof(MMDeviceEnumerator);
const IID IID_IMMDeviceEnumerator = __uuidof(IMMDeviceEnumerator);
const IID IID_IAudioClient = __uuidof(IAudioClient);
const IID IID_IAudioCaptureClient = __uuidof(IAudioCaptureClient);

const int MIC_PORT = 17711;
const int LOOPBACK_PORT = 17712;
const int FRAME_SIZE = 1920;  // 960 samples * 2 bytes (20ms at 48kHz mono int16)
const int FRAME_INTERVAL_MS = 20;
const int SAMPLE_RATE = 48000;
const int SAMPLES_PER_FRAME = 960;  // 20ms at 48kHz
const int SEND_TIMEOUT_MS = 100;  // Socket send timeout to prevent blocking
const int MAX_SILENT_SEND_SEC = 30;  // Allow 30s of backpressure before disconnect (increased from 2s)
const int RMS_LOG_INTERVAL_SEC = 5;  // Log RMS/peak every 5 seconds

enum DeviceType {
    DEVICE_MIC,
    DEVICE_LOOPBACK
};

// Send result codes
enum SendResult {
    SEND_OK,
    SEND_DROPPED,      // Backpressure, frame dropped
    SEND_DISCONNECTED  // Client connection lost
};

// Helper function to convert float samples to int16
void convert_float_to_int16(const float* input, int16_t* output, int num_samples) {
    for (int i = 0; i < num_samples; i++) {
        float sample = input[i];
        // Clamp to [-1.0, 1.0]
        if (sample > 1.0f) sample = 1.0f;
        if (sample < -1.0f) sample = -1.0f;
        // Convert to int16 range
        output[i] = static_cast<int16_t>(sample * 32767.0f);
    }
}

// Helper function to convert stereo to mono
void convert_stereo_to_mono(const int16_t* stereo, int16_t* mono, int num_frames) {
    for (int i = 0; i < num_frames; i++) {
        // Average left and right channels
        int32_t avg = (static_cast<int32_t>(stereo[i * 2]) + static_cast<int32_t>(stereo[i * 2 + 1])) / 2;
        mono[i] = static_cast<int16_t>(avg);
    }
}

// Helper function to send data with timeout and backpressure handling
// Returns SEND_OK, SEND_DROPPED (backpressure), or SEND_DISCONNECTED (client gone)
SendResult send_all_with_timeout(SOCKET socket, const char* data, int length, const char* stream_name) {
    int total_sent = 0;
    
    while (total_sent < length) {
        int sent = send(socket, data + total_sent, length - total_sent, 0);
        
        if (sent == SOCKET_ERROR) {
            int error = WSAGetLastError();
            
            // Backpressure errors - drop frame and continue
            if (error == WSAETIMEDOUT || error == WSAEWOULDBLOCK || error == WSAENOBUFS) {
                return SEND_DROPPED;
            }
            
            // Connection errors - client disconnected
            if (error == WSAECONNRESET || error == WSAECONNABORTED || error == WSAENOTCONN) {
                std::cerr << "[" << stream_name << "] Client disconnected (WSAError " << error << ")" << std::endl;
                return SEND_DISCONNECTED;
            }
            
            // Other errors - treat as disconnection
            std::cerr << "[" << stream_name << "] send() failed with WSAError " << error << std::endl;
            return SEND_DISCONNECTED;
        }
        
        if (sent == 0) {
            // Connection closed gracefully
            return SEND_DISCONNECTED;
        }
        
        total_sent += sent;
    }
    
    return SEND_OK;
}

// Helper function to get environment variable (Windows-specific)
std::string get_env_var(const char* name) {
    char* buf = nullptr;
    size_t sz = 0;
    if (_dupenv_s(&buf, &sz, name) == 0 && buf != nullptr) {
        std::string result(buf);
        free(buf);
        return result;
    }
    return "";
}

// Helper function to convert wide string to narrow string
std::string wstring_to_string(const std::wstring& wstr) {
    if (wstr.empty()) return std::string();
    int size_needed = WideCharToMultiByte(CP_UTF8, 0, &wstr[0], (int)wstr.size(), NULL, 0, NULL, NULL);
    std::string str(size_needed, 0);
    WideCharToMultiByte(CP_UTF8, 0, &wstr[0], (int)wstr.size(), &str[0], size_needed, NULL, NULL);
    return str;
}

// Enumerate and optionally select a specific audio device by name or ID
IMMDevice* select_audio_device(IMMDeviceEnumerator* pEnumerator, DeviceType device_type) {
    EDataFlow dataFlow = (device_type == DEVICE_MIC) ? eCapture : eRender;
    const char* stream_name = (device_type == DEVICE_MIC) ? "MIC" : "LOOPBACK";
    
    // Check for device selection environment variables
    std::string device_name_filter = get_env_var("MIC_DEVICE_NAME");
    std::string device_id_filter = get_env_var("MIC_DEVICE_ID");
    
    IMMDeviceCollection* pCollection = nullptr;
    HRESULT hr = pEnumerator->EnumAudioEndpoints(dataFlow, DEVICE_STATE_ACTIVE, &pCollection);
    
    if (FAILED(hr)) {
        std::cerr << "[" << stream_name << "] Failed to enumerate devices: 0x" << std::hex << hr << std::dec << std::endl;
        return nullptr;
    }
    
    UINT count = 0;
    pCollection->GetCount(&count);
    
    std::cout << "\n[" << stream_name << "] === AUDIO DEVICE LIST ===" << std::endl;
    std::cout << "[" << stream_name << "] Found " << count << " active " 
              << (device_type == DEVICE_MIC ? "capture" : "render") << " device(s):" << std::endl;
    
    IMMDevice* selected_device = nullptr;
    
    for (UINT i = 0; i < count; i++) {
        IMMDevice* pDevice = nullptr;
        hr = pCollection->Item(i, &pDevice);
        
        if (FAILED(hr)) continue;
        
        // Get device ID
        LPWSTR deviceId = nullptr;
        hr = pDevice->GetId(&deviceId);
        std::string device_id = (SUCCEEDED(hr) && deviceId) ? wstring_to_string(deviceId) : "<unknown>";
        
        // Get friendly name
        IPropertyStore* pProps = nullptr;
        hr = pDevice->OpenPropertyStore(STGM_READ, &pProps);
        
        std::string friendly_name = "<unknown>";
        if (SUCCEEDED(hr)) {
            PROPVARIANT varName;
            PropVariantInit(&varName);
            hr = pProps->GetValue(PKEY_Device_FriendlyName, &varName);
            if (SUCCEEDED(hr)) {
                friendly_name = wstring_to_string(varName.pwszVal);
                PropVariantClear(&varName);
            }
            pProps->Release();
        }
        
        std::cout << "[" << stream_name << "]   [" << i << "] " << friendly_name << std::endl;
        std::cout << "[" << stream_name << "]       ID: " << device_id << std::endl;
        
        // Check if this device matches selection criteria
        bool matches = false;
        
        if (!device_id_filter.empty()) {
            // Exact ID match (case-sensitive)
            if (device_id == device_id_filter) {
                matches = true;
                std::cout << "[" << stream_name << "]       -> MATCHED by MIC_DEVICE_ID" << std::endl;
            }
        } else if (!device_name_filter.empty()) {
            // Substring match (case-insensitive)
            std::string name_lower = friendly_name;
            std::string filter_lower = device_name_filter;
            for (auto& c : name_lower) c = tolower(c);
            for (auto& c : filter_lower) c = tolower(c);
            
            if (name_lower.find(filter_lower) != std::string::npos) {
                matches = true;
                std::cout << "[" << stream_name << "]       -> MATCHED by MIC_DEVICE_NAME (contains \"" 
                          << device_name_filter << "\")" << std::endl;
            }
        }
        
        if (matches && !selected_device) {
            selected_device = pDevice;
            selected_device->AddRef();  // Keep reference
        }
        
        if (deviceId) {
            CoTaskMemFree(deviceId);
        }
        
        pDevice->Release();
    }
    
    pCollection->Release();
    
    std::cout << "[" << stream_name << "] === END DEVICE LIST ===" << std::endl;
    
    // If no device matched filters, use default
    if (!selected_device) {
        if (!device_name_filter.empty() || !device_id_filter.empty()) {
            std::cout << "[" << stream_name << "] No device matched filter, falling back to default device" << std::endl;
        }
        
        hr = pEnumerator->GetDefaultAudioEndpoint(dataFlow, eConsole, &selected_device);
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] Failed to get default device: 0x" << std::hex << hr << std::dec << std::endl;
            return nullptr;
        }
        std::cout << "[" << stream_name << "] Using DEFAULT device" << std::endl;
    } else {
        std::cout << "[" << stream_name << "] Using SELECTED device" << std::endl;
    }
    
    // Log final selection
    IPropertyStore* pProps = nullptr;
    hr = selected_device->OpenPropertyStore(STGM_READ, &pProps);
    if (SUCCEEDED(hr)) {
        PROPVARIANT varName;
        PropVariantInit(&varName);
        hr = pProps->GetValue(PKEY_Device_FriendlyName, &varName);
        if (SUCCEEDED(hr)) {
            std::string name = wstring_to_string(varName.pwszVal);
            std::cout << "[" << stream_name << "] Selected device name: " << name << std::endl;
            PropVariantClear(&varName);
        }
        pProps->Release();
    }
    
    return selected_device;
}

// Helper to compute RMS and peak from int16 samples
void compute_audio_stats(const int16_t* samples, int num_samples, float& rms_out, int16_t& peak_out) {
    if (num_samples == 0) {
        rms_out = 0.0f;
        peak_out = 0;
        return;
    }
    
    int64_t sum_squares = 0;
    int16_t peak = 0;
    
    for (int i = 0; i < num_samples; i++) {
        int16_t sample = samples[i];
        sum_squares += (int64_t)sample * sample;
        int16_t abs_sample = (sample < 0) ? -sample : sample;
        if (abs_sample > peak) peak = abs_sample;
    }
    
    float mean_square = (float)sum_squares / num_samples;
    rms_out = sqrtf(mean_square);
    peak_out = peak;
}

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
            std::cerr << "[" << stream_name << "] === Capture thread EXITING (COM init failed) ===" << std::endl;
            closesocket(client_socket);
            return;
        }
        std::cout << "[" << stream_name << "] COM initialized successfully" << std::endl;
    
        IMMDeviceEnumerator* pEnumerator = nullptr;
        IMMDevice* pDevice = nullptr;
        IAudioClient* pAudioClient = nullptr;
        IAudioCaptureClient* pCaptureClient = nullptr;
        WAVEFORMATEX* pwfx = nullptr;
        
        // Create device enumerator
        std::cout << "[" << stream_name << "] Creating device enumerator..." << std::endl;
        hr = CoCreateInstance(
            CLSID_MMDeviceEnumerator, nullptr,
            CLSCTX_ALL, IID_IMMDeviceEnumerator,
            (void**)&pEnumerator);
        
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] FATAL: Failed to create device enumerator: 0x" << std::hex << hr << std::dec << std::endl;
            std::cerr << "[" << stream_name << "] === Capture thread EXITING (device enumerator failed) ===" << std::endl;
            CoUninitialize();
            closesocket(client_socket);
            return;
        }
        std::cout << "[" << stream_name << "] Device enumerator created" << std::endl;
        
        // Select device (with optional filtering)
        std::cout << "[" << stream_name << "] Selecting audio device..." << std::endl;
        pDevice = select_audio_device(pEnumerator, device_type);
        
        if (!pDevice) {
            std::cerr << "[" << stream_name << "] FATAL: Failed to select audio device" << std::endl;
            pEnumerator->Release();
            CoUninitialize();
            closesocket(client_socket);
            return;
        }
        std::cout << "[" << stream_name << "] Device selected" << std::endl;
        
        // Activate audio client
        std::cout << "[" << stream_name << "] Activating audio client..." << std::endl;
        hr = pDevice->Activate(IID_IAudioClient, CLSCTX_ALL, nullptr, (void**)&pAudioClient);
        
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] FATAL: Failed to activate audio client: 0x" << std::hex << hr << std::dec << std::endl;
            pDevice->Release();
            pEnumerator->Release();
            CoUninitialize();
            closesocket(client_socket);
            return;
        }
        std::cout << "[" << stream_name << "] Audio client activated" << std::endl;
        
        // Get the device's mix format
        std::cout << "[" << stream_name << "] Getting mix format..." << std::endl;
        hr = pAudioClient->GetMixFormat(&pwfx);
        
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] FATAL: Failed to get mix format: 0x" << std::hex << hr << std::dec << std::endl;
            pAudioClient->Release();
            pDevice->Release();
            pEnumerator->Release();
            CoUninitialize();
            closesocket(client_socket);
            return;
        }
        
        std::cout << "[" << stream_name << "] Device format: " << pwfx->nSamplesPerSec << "Hz, " 
                  << pwfx->nChannels << " channels, " << pwfx->wBitsPerSample << " bits" << std::endl;
        
        // Initialize audio client
        DWORD streamFlags = (device_type == DEVICE_LOOPBACK) ? AUDCLNT_STREAMFLAGS_LOOPBACK : 0;
        std::cout << "[" << stream_name << "] Initializing audio client (mode: " 
                  << (device_type == DEVICE_LOOPBACK ? "LOOPBACK" : "CAPTURE") << ")..." << std::endl;
        
        hr = pAudioClient->Initialize(
            AUDCLNT_SHAREMODE_SHARED,
            streamFlags,
            10000000,  // 1 second buffer
            0,
            pwfx,
            nullptr);
        
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] FATAL: Failed to initialize audio client: 0x" << std::hex << hr << std::dec << std::endl;
            if (hr == 0x88890008) {
                std::cerr << "[" << stream_name << "] Error 0x88890008 = AUDCLNT_E_UNSUPPORTED_FORMAT" << std::endl;
            } else if (hr == 0x88890017) {
                std::cerr << "[" << stream_name << "] Error 0x88890017 = AUDCLNT_E_DEVICE_IN_USE" << std::endl;
            }
            CoTaskMemFree(pwfx);
            pAudioClient->Release();
            pDevice->Release();
            pEnumerator->Release();
            CoUninitialize();
            closesocket(client_socket);
            return;
        }
        std::cout << "[" << stream_name << "] Audio client initialized" << std::endl;
        
        // Get capture client
        std::cout << "[" << stream_name << "] Getting capture client service..." << std::endl;
        hr = pAudioClient->GetService(IID_IAudioCaptureClient, (void**)&pCaptureClient);
        
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] FATAL: Failed to get capture client: 0x" << std::hex << hr << std::dec << std::endl;
            CoTaskMemFree(pwfx);
            pAudioClient->Release();
            pDevice->Release();
            pEnumerator->Release();
            CoUninitialize();
            closesocket(client_socket);
            return;
        }
        std::cout << "[" << stream_name << "] Capture client obtained" << std::endl;
        
        // Start audio capture
        std::cout << "[" << stream_name << "] Starting audio capture..." << std::endl;
        hr = pAudioClient->Start();
        
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] FATAL: Failed to start audio client: 0x" << std::hex << hr << std::dec << std::endl;
            pCaptureClient->Release();
            CoTaskMemFree(pwfx);
            pAudioClient->Release();
            pDevice->Release();
            pEnumerator->Release();
            CoUninitialize();
            closesocket(client_socket);
            return;
        }
        
        std::cout << "[" << stream_name << "] === Audio capture started successfully ===" << std::endl;
        
        // Capture and send audio
        std::vector<int16_t> output_buffer(SAMPLES_PER_FRAME);
        std::vector<int16_t> accumulated_buffer;
        int sample_count = 0;
        bool is_float = (pwfx->wFormatTag == WAVE_FORMAT_IEEE_FLOAT || 
                         (pwfx->wFormatTag == WAVE_FORMAT_EXTENSIBLE && 
                          ((WAVEFORMATEXTENSIBLE*)pwfx)->SubFormat == KSDATAFORMAT_SUBTYPE_IEEE_FLOAT));
        
        // Time-based log throttling and tracking variables
        auto last_log_time = std::chrono::steady_clock::now();
        auto last_rms_log_time = std::chrono::steady_clock::now();
        auto last_successful_send = std::chrono::steady_clock::now();
        int total_bytes_sent = 0;
        int bytes_since_last_log = 0;
        int total_frames_dropped = 0;
        int frames_dropped_since_last_log = 0;
        
        // RMS/peak tracking for periodic logging
        std::vector<int16_t> rms_accumulator;
        
        std::cout << "[" << stream_name << "] === Entering capture loop (logging throttled to 5s intervals) ===" << std::endl;
        
        while (true) {
        BYTE* pData;
        UINT32 numFramesAvailable;
        DWORD flags;
        
        // Get available data
        hr = pCaptureClient->GetBuffer(&pData, &numFramesAvailable, &flags, nullptr, nullptr);
        
        if (hr == AUDCLNT_S_BUFFER_EMPTY) {
            // Buffer empty is normal (silence/no audio), just continue
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
            continue;
        }
        
        if (FAILED(hr)) {
            std::cerr << "[" << stream_name << "] GetBuffer failed: 0x" << std::hex << hr << std::endl;
            std::cerr << "[" << stream_name << "] === Capture thread EXITING (WASAPI GetBuffer error) ===" << std::endl;
            std::cerr << "[" << stream_name << "] (TCP server remains active and will accept new connections)" << std::endl;
            break;
        }
        
        if (numFramesAvailable > 0) {
            std::vector<int16_t> temp_buffer;
            
            if (flags & AUDCLNT_BUFFERFLAGS_SILENT) {
                // Silent buffer, fill with zeros
                temp_buffer.resize(numFramesAvailable, 0);
            } else {
                // Convert audio to mono int16
                if (is_float) {
                    // Float format
                    const float* float_data = reinterpret_cast<const float*>(pData);
                    
                    if (pwfx->nChannels == 1) {
                        // Mono float to mono int16
                        temp_buffer.resize(numFramesAvailable);
                        convert_float_to_int16(float_data, temp_buffer.data(), numFramesAvailable);
                    } else {
                        // Stereo float to mono int16
                        std::vector<int16_t> stereo_buffer(numFramesAvailable * 2);
                        convert_float_to_int16(float_data, stereo_buffer.data(), numFramesAvailable * 2);
                        temp_buffer.resize(numFramesAvailable);
                        convert_stereo_to_mono(stereo_buffer.data(), temp_buffer.data(), numFramesAvailable);
                    }
                } else {
                    // Int16 format
                    const int16_t* int16_data = reinterpret_cast<const int16_t*>(pData);
                    
                    if (pwfx->nChannels == 1) {
                        // Already mono int16
                        temp_buffer.assign(int16_data, int16_data + numFramesAvailable);
                    } else {
                        // Stereo int16 to mono int16
                        temp_buffer.resize(numFramesAvailable);
                        convert_stereo_to_mono(int16_data, temp_buffer.data(), numFramesAvailable);
                    }
                }
            }
            
            // Add to accumulated buffer
            accumulated_buffer.insert(accumulated_buffer.end(), temp_buffer.begin(), temp_buffer.end());
            
            // Also accumulate for RMS computation
            rms_accumulator.insert(rms_accumulator.end(), temp_buffer.begin(), temp_buffer.end());
            
            // Send complete frames
            while (accumulated_buffer.size() >= SAMPLES_PER_FRAME) {
                // Copy one frame to output buffer
                std::copy(accumulated_buffer.begin(), 
                         accumulated_buffer.begin() + SAMPLES_PER_FRAME, 
                         output_buffer.begin());
                
                // Send via TCP with timeout and backpressure handling
                SendResult result = send_all_with_timeout(
                    client_socket, 
                    reinterpret_cast<const char*>(output_buffer.data()), 
                    FRAME_SIZE, 
                    stream_name);
                
                if (result == SEND_DISCONNECTED) {
                    std::cerr << "[" << stream_name << "] === Capture thread EXITING (client disconnected) ===" << std::endl;
                    std::cerr << "[" << stream_name << "] Total stats: " << total_bytes_sent << " bytes sent, " 
                              << total_frames_dropped << " frames dropped" << std::endl;
                    std::cerr << "[" << stream_name << "] (TCP server remains active and will accept new connections)" << std::endl;
                    pCaptureClient->ReleaseBuffer(numFramesAvailable);
                    goto cleanup;
                } else if (result == SEND_DROPPED) {
                    // Backpressure - drop this frame and continue
                    total_frames_dropped++;
                    frames_dropped_since_last_log++;
                } else {
                    // Successful send
                    last_successful_send = std::chrono::steady_clock::now();
                    total_bytes_sent += FRAME_SIZE;
                    bytes_since_last_log += FRAME_SIZE;
                }
                
                // Remove processed samples from accumulated buffer
                accumulated_buffer.erase(accumulated_buffer.begin(), 
                                        accumulated_buffer.begin() + SAMPLES_PER_FRAME);
                
                sample_count++;
            }
            
            // Check if client is stalled (no successful sends for too long)
            auto current_time = std::chrono::steady_clock::now();
            auto silent_duration = std::chrono::duration_cast<std::chrono::seconds>(
                current_time - last_successful_send).count();
            
            if (silent_duration >= MAX_SILENT_SEND_SEC) {
                std::cerr << "[" << stream_name << "] Client appears stalled (no successful sends for " 
                          << silent_duration << "s, threshold=" << MAX_SILENT_SEND_SEC << "s), disconnecting..." << std::endl;
                std::cerr << "[" << stream_name << "] === Capture thread EXITING (client stalled) ===" << std::endl;
                std::cerr << "[" << stream_name << "] Total stats: " << total_bytes_sent << " bytes sent, " 
                          << total_frames_dropped << " frames dropped" << std::endl;
                pCaptureClient->ReleaseBuffer(numFramesAvailable);
                goto cleanup;
            }
            
            // Time-based stats logging: print every 5 seconds regardless of send status
            auto elapsed_sec = std::chrono::duration_cast<std::chrono::seconds>(
                current_time - last_log_time).count();
            
            if (elapsed_sec >= 5) {
                double bytes_per_sec = bytes_since_last_log / (double)elapsed_sec;
                std::cout << "[" << stream_name << "] Stats: " 
                          << total_bytes_sent << " bytes total, " 
                          << static_cast<int>(bytes_per_sec) << " bytes/sec" << std::endl;
                
                if (frames_dropped_since_last_log > 0) {
                    std::cout << "[" << stream_name << "] Backpressure: dropped " 
                              << frames_dropped_since_last_log << " frames in last " 
                              << elapsed_sec << "s (total drops: " << total_frames_dropped << ")" << std::endl;
                }
                
                last_log_time = current_time;
                bytes_since_last_log = 0;
                frames_dropped_since_last_log = 0;
            }
            
            // RMS/peak logging every RMS_LOG_INTERVAL_SEC
            auto rms_elapsed_sec = std::chrono::duration_cast<std::chrono::seconds>(
                current_time - last_rms_log_time).count();
            
            if (rms_elapsed_sec >= RMS_LOG_INTERVAL_SEC && rms_accumulator.size() > 0) {
                float rms = 0.0f;
                int16_t peak = 0;
                compute_audio_stats(rms_accumulator.data(), rms_accumulator.size(), rms, peak);
                
                std::cout << "[" << stream_name << "] Audio level: RMS=" << static_cast<int>(rms) 
                          << ", peak=" << peak << " (samples=" << rms_accumulator.size() << ")" << std::endl;
                
                last_rms_log_time = current_time;
                rms_accumulator.clear();
            }
        }
            
            pCaptureClient->ReleaseBuffer(numFramesAvailable);
        }
        
cleanup:
        std::cout << "[" << stream_name << "] Cleaning up audio resources..." << std::endl;
        // Stop audio
        pAudioClient->Stop();
        
        // Release resources
        pCaptureClient->Release();
        CoTaskMemFree(pwfx);
        pAudioClient->Release();
        pDevice->Release();
        pEnumerator->Release();
        
        CoUninitialize();
        closesocket(client_socket);
        
        std::cout << "[" << stream_name << "] === Capture thread STOPPED (cleanup complete) ===" << std::endl;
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
        
        // Set SO_REUSEADDR to allow quick rebind after disconnect
        std::cout << "[" << stream_name << "] Setting SO_REUSEADDR..." << std::endl;
        int reuse = 1;
        if (setsockopt(listen_socket, SOL_SOCKET, SO_REUSEADDR, (char*)&reuse, sizeof(reuse)) < 0) {
            std::cerr << "[" << stream_name << "] WARNING: Failed to set SO_REUSEADDR (WSAError " << WSAGetLastError() << ")" << std::endl;
        } else {
            std::cout << "[" << stream_name << "] SO_REUSEADDR set" << std::endl;
        }
        
        sockaddr_in server_addr;
        server_addr.sin_family = AF_INET;
        server_addr.sin_addr.s_addr = inet_addr("127.0.0.1");
        server_addr.sin_port = htons(port);
        
        std::cout << "[" << stream_name << "] Binding to 127.0.0.1:" << port << "..." << std::endl;
        if (bind(listen_socket, (sockaddr*)&server_addr, sizeof(server_addr)) == SOCKET_ERROR) {
            int error = WSAGetLastError();
            std::cerr << "[" << stream_name << "] FATAL: Bind failed on port " << port << " with WSAError " << error;
            if (error == 10048) {
                std::cerr << " (WSAEADDRINUSE - port already in use)";
            } else if (error == 10049) {
                std::cerr << " (WSAEADDRNOTAVAIL - address not available)";
            }
            std::cerr << std::endl;
            closesocket(listen_socket);
            WSACleanup();
            return;
        }
        std::cout << "[" << stream_name << "] Socket bound successfully" << std::endl;
        
        std::cout << "[" << stream_name << "] Starting listen (backlog=1)..." << std::endl;
        if (listen(listen_socket, 1) == SOCKET_ERROR) {
            int error = WSAGetLastError();
            std::cerr << "[" << stream_name << "] FATAL: Listen failed with WSAError " << error << std::endl;
            closesocket(listen_socket);
            WSACleanup();
            return;
        }
        
        std::cout << "[" << stream_name << "] === TCP server listening on 127.0.0.1:" << port << " ===" << std::endl;
        
        int connection_count = 0;
        while (true) {
            sockaddr_in client_addr;
            int client_addr_len = sizeof(client_addr);
            std::cout << "[" << stream_name << "] === Waiting for client connection (accept loop iteration " << (connection_count + 1) << ") ===" << std::endl;
            
            SOCKET client_socket = accept(listen_socket, (sockaddr*)&client_addr, &client_addr_len);
            
            if (client_socket == INVALID_SOCKET) {
                int error = WSAGetLastError();
                std::cerr << "[" << stream_name << "] Accept failed with WSAError " << error << std::endl;
                std::cerr << "[" << stream_name << "] (Will retry accept - TCP server remains active)" << std::endl;
                std::this_thread::sleep_for(std::chrono::milliseconds(100));
                continue;
            }
            
            connection_count++;
            std::cout << "[" << stream_name << "] === Client connected from " 
                      << inet_ntoa(client_addr.sin_addr) << " (connection #" << connection_count << ") ===" << std::endl;
            
            // Configure socket for non-blocking send with timeout
            std::cout << "[" << stream_name << "] Configuring client socket (send timeout=" << SEND_TIMEOUT_MS << "ms)..." << std::endl;
            
            // Set send timeout to prevent blocking
            int timeout_ms = SEND_TIMEOUT_MS;
            if (setsockopt(client_socket, SOL_SOCKET, SO_SNDTIMEO, (char*)&timeout_ms, sizeof(timeout_ms)) < 0) {
                std::cerr << "[" << stream_name << "] WARNING: Failed to set SO_SNDTIMEO (WSAError " << WSAGetLastError() << ")" << std::endl;
            } else {
                std::cout << "[" << stream_name << "] SO_SNDTIMEO set to " << timeout_ms << "ms" << std::endl;
            }
            
            // Disable Nagle's algorithm for lower latency
            int nodelay = 1;
            if (setsockopt(client_socket, IPPROTO_TCP, TCP_NODELAY, (char*)&nodelay, sizeof(nodelay)) < 0) {
                std::cerr << "[" << stream_name << "] WARNING: Failed to set TCP_NODELAY (WSAError " << WSAGetLastError() << ")" << std::endl;
            } else {
                std::cout << "[" << stream_name << "] TCP_NODELAY enabled" << std::endl;
            }
            
            // Handle client in separate thread
            std::cout << "[" << stream_name << "] Spawning capture thread for client..." << std::endl;
            std::thread client_thread(send_wasapi_audio, client_socket, stream_name, device_type);
            client_thread.detach();
            
            std::cout << "[" << stream_name << "] Capture thread spawned and detached, accept loop continues..." << std::endl;
        }
        
        closesocket(listen_socket);
        WSACleanup();
        std::cout << "[" << stream_name << "] === TCP Server thread STOPPED ===" << std::endl;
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

int main() {
    std::cout << "========================================" << std::endl;
    std::cout << "Audio Engine v2.2 - WASAPI Capture" << std::endl;
    std::cout << "Process ID: " << GetCurrentProcessId() << std::endl;
    std::cout << "Port " << MIC_PORT << " = Microphone" << std::endl;
    std::cout << "Port " << LOOPBACK_PORT << " = Loopback" << std::endl;
    std::cout << "Capturing real audio: 48kHz, mono, int16, 20ms frames" << std::endl;
    std::cout << "Network send mode: timeout=" << SEND_TIMEOUT_MS << "ms drop-on-backpressure" << std::endl;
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
