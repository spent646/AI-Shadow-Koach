"""Configuration management for API keys and settings."""

import os
from pathlib import Path
from typing import Optional


class ConfigValidationError(Exception):
    """Raised when configuration validation fails."""

    pass


class Config:
    """Application configuration from environment variables."""

    # Deepgram API key (required for transcription)
    DEEPGRAM_API_KEY: Optional[str] = os.getenv("DEEPGRAM_API_KEY")

    # Gemini API settings (for 4 signals analysis)
    GEMINI_API_KEY: Optional[str] = os.getenv("GEMINI_API_KEY")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

    # LLM Provider selection (default: gemini)
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "gemini")

    # Analysis throttling settings
    ANALYSIS_COOLDOWN_SECONDS: float = float(os.getenv("ANALYSIS_COOLDOWN_SECONDS", "5.0"))
    ANALYSIS_MIN_NEW_LINES: int = int(os.getenv("ANALYSIS_MIN_NEW_LINES", "1"))
    
    # Speech detection settings (VAD-gated stall detection)
    SPEECH_RMS_THRESHOLD: float = float(os.getenv("SPEECH_RMS_THRESHOLD", "70"))
    STALL_AFTER_SPEECH_SECONDS: float = float(os.getenv("STALL_AFTER_SPEECH_SECONDS", "15"))
    SPEECH_DETECTION_WINDOW: float = float(os.getenv("SPEECH_DETECTION_WINDOW", "20"))

    # Ollama settings (no API key needed, it's local)
    OLLAMA_URL: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "gemma3:4b")

    # Audio engine path
    ENGINE_EXE: str = os.getenv("ENGINE_EXE", "engine/build/Release/audio_engine.exe")

    # Server settings
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))

    # Debug settings
    FAULTHANDLER_DEBUG: bool = os.getenv("FAULTHANDLER_DEBUG", "0").lower() in ("1", "true", "yes")

    @classmethod
    def validate(cls, strict: bool = False) -> list[str]:
        """Validate configuration and return list of issues.

        Args:
            strict: If True, raise exception on validation failure

        Returns:
            List of validation warnings/errors

        Raises:
            ConfigValidationError: If strict=True and validation fails
        """
        issues = []

        # Check for required API keys based on provider
        if cls.LLM_PROVIDER == "gemini":
            if not cls.GEMINI_API_KEY:
                issues.append("GEMINI_API_KEY is not set but LLM_PROVIDER=gemini")
        elif cls.LLM_PROVIDER == "ollama":
            # Ollama doesn't need API key, but warn if URL looks wrong
            if not cls.OLLAMA_URL.startswith("http"):
                issues.append(f"OLLAMA_URL looks invalid: {cls.OLLAMA_URL}")
        else:
            issues.append(f"Unknown LLM_PROVIDER: {cls.LLM_PROVIDER}")

        # Validate numeric settings
        if cls.ANALYSIS_COOLDOWN_SECONDS < 0:
            issues.append(f"ANALYSIS_COOLDOWN_SECONDS must be >= 0, got {cls.ANALYSIS_COOLDOWN_SECONDS}")

        if cls.ANALYSIS_MIN_NEW_LINES < 1:
            issues.append(f"ANALYSIS_MIN_NEW_LINES must be >= 1, got {cls.ANALYSIS_MIN_NEW_LINES}")

        # Check engine executable exists
        engine_path = Path(cls.ENGINE_EXE)
        if not engine_path.exists():
            issues.append(f"Audio engine executable not found: {engine_path}")

        # Check port is valid
        if not (1024 <= cls.PORT <= 65535):
            issues.append(f"PORT must be between 1024-65535, got {cls.PORT}")

        if strict and issues:
            raise ConfigValidationError("Configuration validation failed:\n" + "\n".join(f"  - {i}" for i in issues))

        return issues

    @classmethod
    def get_deepgram_key(cls) -> Optional[str]:
        """Get Deepgram API key, checking environment and .env file."""
        if cls.DEEPGRAM_API_KEY:
            return cls.DEEPGRAM_API_KEY

        # Try loading from .env file if python-dotenv is available
        try:
            from dotenv import load_dotenv

            env_path = Path(__file__).parent.parent / ".env"
            if env_path.exists():
                load_dotenv(env_path)
                return os.getenv("DEEPGRAM_API_KEY")
        except ImportError:
            pass

        return None

    @classmethod
    def print_config(cls) -> None:
        """Print current configuration (masking secrets)."""

        def mask_secret(value: Optional[str]) -> str:
            if not value:
                return "<not set>"
            if len(value) <= 8:
                return "***"
            return value[:4] + "***" + value[-4:]

        print("\n" + "=" * 60)
        print("CONFIGURATION")
        print("=" * 60)
        print(f"LLM Provider:            {cls.LLM_PROVIDER}")
        print(f"Gemini API Key:          {mask_secret(cls.GEMINI_API_KEY)}")
        print(f"Gemini Model:            {cls.GEMINI_MODEL}")
        print(f"Deepgram API Key:        {mask_secret(cls.DEEPGRAM_API_KEY)}")
        print(f"Ollama URL:              {cls.OLLAMA_URL}")
        print(f"Ollama Model:            {cls.OLLAMA_MODEL}")
        print(f"Analysis Cooldown:       {cls.ANALYSIS_COOLDOWN_SECONDS}s")
        print(f"Analysis Min New Lines:  {cls.ANALYSIS_MIN_NEW_LINES}")
        print(f"Engine Executable:       {cls.ENGINE_EXE}")
        print(f"Server Host:             {cls.HOST}")
        print(f"Server Port:             {cls.PORT}")
        print("=" * 60 + "\n")
