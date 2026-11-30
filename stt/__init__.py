"""Türkçe Konuşma Tanıma (STT) ve metin fallback paketi."""

from stt.recognizer import (
    FasterWhisperSTT,
    SpeechRecognitionSTT,
    STTProvider,
    STTResult,
    TextFallbackSTT,
    VoskOfflineSTT,
    create_stt_provider,
)

__all__ = [
    "FasterWhisperSTT",
    "STTProvider",
    "STTResult",
    "SpeechRecognitionSTT",
    "TextFallbackSTT",
    "VoskOfflineSTT",
    "create_stt_provider",
]
