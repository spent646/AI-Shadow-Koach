"""Audio diagnostics module for verifying audio signal quality and format conversion."""

import struct
import numpy as np
from typing import Tuple, Optional, Dict
import time
import threading


class AudioDiagnostics:
    """Provides RMS computation and audio signal analysis for diagnostics."""
    
    def __init__(self, log_interval_seconds: float = 5.0):
        """Initialize audio diagnostics.
        
        Args:
            log_interval_seconds: Minimum seconds between log messages per stream
        """
        self.log_interval = log_interval_seconds
        self.last_log_time = {"A": 0.0, "B": 0.0}
        self.lock = threading.Lock()
        
        # Cumulative stats for each stream
        self.total_frames = {"A": 0, "B": 0}
        self.total_samples = {"A": 0, "B": 0}
        self.silent_frames = {"A": 0, "B": 0}  # Frames with RMS below silence threshold
        
        # Prolonged silence detection
        self.silent_duration: Dict[str, float] = {}  # Track consecutive silence duration
        self.last_warning_time: Dict[str, float] = {}  # Rate limit warnings
        self.last_rms_check_time: Dict[str, float] = {}  # Time of last RMS check
    
    @staticmethod
    def compute_rms_int16(audio_data: bytes) -> float:
        """Compute RMS (root mean square) level of int16 audio data.
        
        Args:
            audio_data: Raw PCM audio bytes (int16 little-endian)
        
        Returns:
            RMS level as a float (0.0 = silence, ~32767 = max for int16)
        """
        if not audio_data or len(audio_data) < 2:
            return 0.0
        
        # Unpack int16 samples
        num_samples = len(audio_data) // 2
        samples = struct.unpack(f'<{num_samples}h', audio_data)
        
        # Compute RMS
        sum_squares = sum(s * s for s in samples)
        mean_square = sum_squares / num_samples
        rms = np.sqrt(mean_square)
        
        return float(rms)
    
    @staticmethod
    def get_peak_int16(audio_data: bytes) -> Tuple[int, int]:
        """Get min and max sample values from int16 audio data.
        
        Args:
            audio_data: Raw PCM audio bytes (int16 little-endian)
        
        Returns:
            Tuple of (min_sample, max_sample)
        """
        if not audio_data or len(audio_data) < 2:
            return (0, 0)
        
        num_samples = len(audio_data) // 2
        samples = struct.unpack(f'<{num_samples}h', audio_data)
        
        return (min(samples), max(samples))
    
    @staticmethod
    def is_silence(rms: float, threshold: float = 100.0) -> bool:
        """Check if RMS level indicates silence.
        
        Args:
            rms: RMS level
            threshold: Silence threshold (default 100.0 for int16, ~0.003 normalized)
        
        Returns:
            True if audio is considered silent
        """
        return rms < threshold
    
    def log_audio_stats(self, stream_label: str, audio_data: bytes, force: bool = False) -> Optional[dict]:
        """Compute and log audio statistics with rate limiting.
        
        Args:
            stream_label: Stream identifier ("A" or "B")
            audio_data: Raw PCM audio bytes
            force: If True, bypass rate limiting
        
        Returns:
            Dictionary of stats if logged, None if rate-limited
        """
        current_time = time.time()
        
        # Check if we should log (rate limiting)
        with self.lock:
            last_log = self.last_log_time.get(stream_label, 0.0)
            should_log = force or (current_time - last_log >= self.log_interval)
            
            if not should_log:
                return None
            
            # Update log timestamp
            self.last_log_time[stream_label] = current_time
        
        # Compute stats
        rms = self.compute_rms_int16(audio_data)
        min_sample, max_sample = self.get_peak_int16(audio_data)
        is_silent = self.is_silence(rms)
        
        num_samples = len(audio_data) // 2
        
        # Update cumulative stats
        with self.lock:
            self.total_frames[stream_label] = self.total_frames.get(stream_label, 0) + 1
            self.total_samples[stream_label] = self.total_samples.get(stream_label, 0) + num_samples
            if is_silent:
                self.silent_frames[stream_label] = self.silent_frames.get(stream_label, 0) + 1
        
        stats = {
            "stream": stream_label,
            "rms": rms,
            "min_sample": min_sample,
            "max_sample": max_sample,
            "is_silent": is_silent,
            "num_samples": num_samples,
            "total_frames": self.total_frames[stream_label],
            "silent_frames": self.silent_frames[stream_label]
        }
        
        # Log to console
        silence_pct = (self.silent_frames[stream_label] / self.total_frames[stream_label] * 100) if self.total_frames[stream_label] > 0 else 0
        print(f"[AUDIO-DIAG {stream_label}] RMS={rms:.1f} peak=[{min_sample},{max_sample}] samples={num_samples} "
              f"silent={is_silent} (total_frames={self.total_frames[stream_label]}, {silence_pct:.1f}% silent)")
        
        return stats
    
    def check_prolonged_silence(self, stream_label: str, is_silent: bool, bytes_per_sec: int = 0) -> Optional[str]:
        """Check for prolonged silence and emit warnings if detected.
        
        Args:
            stream_label: Stream identifier ("A" or "B")
            is_silent: Whether current audio is silent
            bytes_per_sec: Current bytes/sec throughput (0 if unknown)
            
        Returns:
            Warning message if silence detected, None otherwise
        """
        current_time = time.time()
        
        with self.lock:
            # Initialize tracking if first call for this stream
            if stream_label not in self.last_rms_check_time:
                self.last_rms_check_time[stream_label] = current_time
                self.silent_duration[stream_label] = 0.0
                self.last_warning_time[stream_label] = 0.0
                return None
            
            # Track silence duration
            last_check = self.last_rms_check_time[stream_label]
            elapsed = current_time - last_check
            self.last_rms_check_time[stream_label] = current_time
            
            if is_silent and bytes_per_sec > 20000:
                # Silent but data is flowing - accumulate duration
                self.silent_duration[stream_label] += elapsed
                
                # Check if we've exceeded threshold
                if self.silent_duration[stream_label] >= 5.0:
                    # Rate limit warnings to once per 30 seconds
                    last_warning = self.last_warning_time[stream_label]
                    if current_time - last_warning >= 30.0:
                        self.last_warning_time[stream_label] = current_time
                        warning_msg = (
                            f"[AUDIO-WARNING {stream_label}] Silent for {self.silent_duration[stream_label]:.1f}s "
                            f"while bytes/sec={bytes_per_sec}. Check output device routing or volume."
                        )
                        print(warning_msg)
                        return warning_msg
            else:
                # Not silent or no data flowing - reset duration
                self.silent_duration[stream_label] = 0.0
        
        return None
    
    @staticmethod
    def verify_conversion_float32_to_int16(float_samples: np.ndarray) -> bytes:
        """Convert float32 samples [-1.0, 1.0] to int16 PCM with verification.
        
        Args:
            float_samples: numpy array of float32 samples in range [-1.0, 1.0]
        
        Returns:
            Raw PCM bytes (int16 little-endian)
        
        Raises:
            ValueError: If input format is invalid
        """
        if not isinstance(float_samples, np.ndarray):
            raise ValueError(f"Expected numpy array, got {type(float_samples)}")
        
        if float_samples.dtype != np.float32:
            raise ValueError(f"Expected float32 dtype, got {float_samples.dtype}")
        
        # Clip to [-1.0, 1.0]
        float_samples = np.clip(float_samples, -1.0, 1.0)
        
        # Convert to int16
        int16_samples = (float_samples * 32767.0).astype(np.int16)
        
        # Verify conversion
        if int16_samples.dtype != np.int16:
            raise ValueError(f"Conversion failed: output dtype is {int16_samples.dtype}")
        
        # Convert to bytes (little-endian)
        audio_bytes = int16_samples.tobytes()
        
        return audio_bytes
    
    @staticmethod
    def verify_stereo_to_mono(stereo_samples: np.ndarray) -> np.ndarray:
        """Convert stereo to mono by averaging channels with verification.
        
        Args:
            stereo_samples: numpy array of shape (N, 2) or (2*N,) with interleaved stereo
        
        Returns:
            numpy array of shape (N,) with mono samples
        
        Raises:
            ValueError: If input format is invalid
        """
        if not isinstance(stereo_samples, np.ndarray):
            raise ValueError(f"Expected numpy array, got {type(stereo_samples)}")
        
        # Reshape if necessary (interleaved -> separate channels)
        if len(stereo_samples.shape) == 1:
            # Interleaved format: [L, R, L, R, ...]
            if len(stereo_samples) % 2 != 0:
                raise ValueError(f"Interleaved stereo must have even length, got {len(stereo_samples)}")
            stereo_samples = stereo_samples.reshape(-1, 2)
        elif len(stereo_samples.shape) == 2:
            if stereo_samples.shape[1] != 2:
                raise ValueError(f"Stereo samples must have 2 channels, got {stereo_samples.shape[1]}")
        else:
            raise ValueError(f"Invalid shape for stereo samples: {stereo_samples.shape}")
        
        # Average left and right channels
        mono_samples = np.mean(stereo_samples, axis=1)
        
        # Preserve dtype
        mono_samples = mono_samples.astype(stereo_samples.dtype)
        
        return mono_samples


def test_audio_conversion():
    """Unit test for audio format conversion."""
    print("\n" + "="*60)
    print("AUDIO CONVERSION TEST")
    print("="*60)
    
    # Test 1: Float32 to int16 conversion
    print("\n[TEST 1] Float32 to int16 conversion")
    # Create test signal: 440Hz sine wave, 1 second at 48kHz
    sample_rate = 48000
    duration = 1.0
    frequency = 440.0
    
    t = np.linspace(0, duration, int(sample_rate * duration), dtype=np.float32)
    sine_wave = np.sin(2 * np.pi * frequency * t).astype(np.float32)
    
    print(f"  Input: {len(sine_wave)} float32 samples, range [{sine_wave.min():.3f}, {sine_wave.max():.3f}]")
    
    # Convert to int16
    diag = AudioDiagnostics()
    audio_bytes = diag.verify_conversion_float32_to_int16(sine_wave)
    
    print(f"  Output: {len(audio_bytes)} bytes")
    
    # Verify RMS
    rms = diag.compute_rms_int16(audio_bytes)
    expected_rms = 32767.0 / np.sqrt(2)  # RMS of full-scale sine wave
    print(f"  RMS: {rms:.1f} (expected ~{expected_rms:.1f})")
    
    if abs(rms - expected_rms) / expected_rms < 0.01:
        print("  ✓ PASS: RMS within 1% of expected")
    else:
        print(f"  ✗ FAIL: RMS error {abs(rms - expected_rms) / expected_rms * 100:.1f}%")
    
    # Test 2: Stereo to mono conversion
    print("\n[TEST 2] Stereo to mono conversion")
    # Create stereo signal with different L/R levels
    left_channel = np.sin(2 * np.pi * 440 * t).astype(np.float32) * 0.8
    right_channel = np.sin(2 * np.pi * 880 * t).astype(np.float32) * 0.4
    
    stereo_samples = np.stack([left_channel, right_channel], axis=1)
    print(f"  Input: {stereo_samples.shape} stereo float32")
    
    mono_samples = diag.verify_stereo_to_mono(stereo_samples)
    print(f"  Output: {mono_samples.shape} mono float32")
    
    # Verify mono is average of L/R
    expected_mono = (left_channel + right_channel) / 2
    error = np.mean(np.abs(mono_samples - expected_mono))
    print(f"  Mean error: {error:.6f}")
    
    if error < 1e-6:
        print("  ✓ PASS: Mono is correct average of L/R")
    else:
        print(f"  ✗ FAIL: Mono error too high")
    
    # Test 3: Silence detection
    print("\n[TEST 3] Silence detection")
    silence = np.zeros(960, dtype=np.int16)
    silence_bytes = silence.tobytes()
    
    silence_rms = diag.compute_rms_int16(silence_bytes)
    print(f"  Silence RMS: {silence_rms:.1f}")
    print(f"  Is silent: {diag.is_silence(silence_rms)}")
    
    if silence_rms < 1.0 and diag.is_silence(silence_rms):
        print("  ✓ PASS: Silence detected correctly")
    else:
        print("  ✗ FAIL: Silence detection failed")
    
    # Test 4: Non-silent audio detection
    print("\n[TEST 4] Non-silent audio detection")
    # Convert sine wave to int16
    sine_int16_bytes = diag.verify_conversion_float32_to_int16(sine_wave[:960])
    sine_rms = diag.compute_rms_int16(sine_int16_bytes)
    print(f"  Sine wave RMS: {sine_rms:.1f}")
    print(f"  Is silent: {diag.is_silence(sine_rms)}")
    
    if sine_rms > 1000.0 and not diag.is_silence(sine_rms):
        print("  ✓ PASS: Non-silent audio detected correctly")
    else:
        print("  ✗ FAIL: Non-silent detection failed")
    
    print("\n" + "="*60)
    print("TEST COMPLETE")
    print("="*60 + "\n")


if __name__ == "__main__":
    test_audio_conversion()
