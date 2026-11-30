"""Türkçe Metin Seslendirme (TTS) ve konsol fallback paketi."""

from tts.speaker import (
    ConsoleTTS,
    EspeakTTS,
    MacOSSayTTS,
    Pyttsx3TTS,
    TTSProvider,
    TTSResult,
    create_tts_provider,
)

__all__ = [
    "ConsoleTTS",
    "EspeakTTS",
    "MacOSSayTTS",
    "Pyttsx3TTS",
    "TTSProvider",
    "TTSResult",
    "create_tts_provider",
]
