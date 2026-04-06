# stt.py — Whisper Speech-to-Text for the AI Dungeon Master
#
# This module handles converting player speech into text using OpenAI's
# Whisper model. It loads the model once on startup and then transcribes
# audio data as it comes in from the PTT button recordings.
#
# Usage:
#   from core.stt import SpeechToText
#   stt = SpeechToText()          # loads Whisper model (takes a few seconds)
#   text = stt.transcribe(audio_data, sample_rate=16000)

import io
import logging
import tempfile
import numpy as np
import whisper

from config import WHISPER_MODEL, MIN_RECORDING_SECONDS, AUDIO_SAMPLE_RATE

logger = logging.getLogger(__name__)


class SpeechToText:
    """
    Whisper-based speech-to-text engine.

    Loads the Whisper model once on initialization and reuses it for all
    transcriptions during the session. The model stays in GPU memory (if
    available) for fast inference.
    """

    def __init__(self):
        """Load the Whisper model. This takes a few seconds on first run."""
        logger.info("Loading Whisper '%s' model...", WHISPER_MODEL)
        self.model = whisper.load_model(WHISPER_MODEL)
        logger.info("Whisper model loaded and ready.")

    def transcribe(
        self,
        audio_data: np.ndarray,
        sample_rate: int = AUDIO_SAMPLE_RATE,
    ) -> str | None:
        """
        Transcribe audio data to text.

        Args:
            audio_data: NumPy array of audio samples (float32, mono).
            sample_rate: Sample rate of the audio (default 16000 for Whisper).

        Returns:
            Transcribed text string, or None if the audio was too short or
            empty.
        """
        # Check minimum recording length
        duration = len(audio_data) / sample_rate
        if duration < MIN_RECORDING_SECONDS:
            logger.debug(
                "Recording too short (%.2fs < %.2fs), ignoring.",
                duration,
                MIN_RECORDING_SECONDS,
            )
            return None

        logger.info("Transcribing %.1f seconds of audio...", duration)

        # Whisper expects float32 audio normalized to [-1, 1]
        # If the audio is int16 (from PyAudio), convert it
        if audio_data.dtype == np.int16:
            audio_data = audio_data.astype(np.float32) / 32768.0

        # Run Whisper transcription
        result = self.model.transcribe(
            audio_data,
            language="en",       # Force English for faster, more accurate results
            fp16=False,          # Use fp32 for compatibility (fp16 needs CUDA)
        )

        text = result["text"].strip()

        if not text:
            logger.debug("Whisper returned empty transcription.")
            return None

        logger.info("Transcribed: '%s'", text)
        return text

    def transcribe_file(self, filepath: str) -> str | None:
        """
        Transcribe audio from a WAV file.

        This is a convenience method for testing or when audio is saved
        to a temp file instead of kept in memory.

        Args:
            filepath: Path to a WAV audio file.

        Returns:
            Transcribed text string, or None if transcription failed.
        """
        logger.info("Transcribing file: %s", filepath)

        result = self.model.transcribe(
            filepath,
            language="en",
            fp16=False,
        )

        text = result["text"].strip()
        if not text:
            return None

        logger.info("Transcribed from file: '%s'", text)
        return text
