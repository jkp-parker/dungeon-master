# audio.py — Audio capture and playback for the AI Dungeon Master
#
# This module handles recording audio from the microphone (triggered by PTT)
# and playing audio back through the speaker. It abstracts the device selection
# so the rest of the code doesn't need to worry about DEV_MODE vs production.
#
# In DEV_MODE: Uses the Jabra Speak 710 for both input and output
# In production: Uses ReSpeaker for input, MAX98357A I2S amp for output
#
# Usage:
#   from core.audio import AudioManager
#   audio = AudioManager()
#   audio.start_recording()
#   audio.stop_recording()  # returns numpy array of recorded audio

import logging
import threading
import numpy as np

from config import (
    DEV_MODE,
    AUDIO_SAMPLE_RATE,
    AUDIO_CHANNELS,
    AUDIO_CHUNK_SIZE,
    DEV_INPUT_DEVICE_NAME,
    PROD_INPUT_DEVICE_NAME,
)

logger = logging.getLogger(__name__)


class AudioManager:
    """
    Manages audio recording from the microphone.

    Recording is controlled by the PTT handler — start_recording() begins
    capturing audio and stop_recording() returns the captured data as a
    numpy array ready for Whisper STT.
    """

    def __init__(self):
        """Initialize the audio manager and find the correct input device."""
        self._pa = None          # PyAudio instance (created on first use)
        self._stream = None      # Active recording stream
        self._recording = False  # Currently recording flag
        self._frames: list[bytes] = []  # Recorded audio chunks
        self._lock = threading.Lock()   # Thread safety for recording state

        # Find the correct input device index
        self._input_device_index = self._find_input_device()

    def _get_pyaudio(self):
        """Lazy-initialize PyAudio to avoid import issues at module level."""
        if self._pa is None:
            import pyaudio
            self._pa = pyaudio.PyAudio()
        return self._pa

    def _find_input_device(self) -> int | None:
        """
        Find the audio input device index by name.

        In DEV_MODE: looks for the Jabra Speak 710
        In production: looks for the ReSpeaker USB Mic Array

        Returns the device index, or None to use the system default.
        """
        pa = self._get_pyaudio()
        target_name = DEV_INPUT_DEVICE_NAME if DEV_MODE else PROD_INPUT_DEVICE_NAME

        for i in range(pa.get_device_count()):
            info = pa.get_device_info_by_index(i)
            if (
                target_name.lower() in info["name"].lower()
                and info["maxInputChannels"] > 0
            ):
                logger.info(
                    "Found input device: '%s' (index %d)",
                    info["name"],
                    i,
                )
                return i

        logger.warning(
            "Input device '%s' not found. Using system default.",
            target_name,
        )
        return None

    def start_recording(self):
        """
        Start recording audio from the microphone.

        Called when the PTT button is pressed. Opens a PyAudio stream and
        begins capturing audio chunks in a background thread.
        """
        import pyaudio

        with self._lock:
            if self._recording:
                logger.warning("Already recording, ignoring duplicate start.")
                return

            self._recording = True
            self._frames = []

        pa = self._get_pyaudio()

        try:
            self._stream = pa.open(
                format=pyaudio.paInt16,
                channels=AUDIO_CHANNELS,
                rate=AUDIO_SAMPLE_RATE,
                input=True,
                input_device_index=self._input_device_index,
                frames_per_buffer=AUDIO_CHUNK_SIZE,
            )
            logger.info("Recording started.")

            # Record in a background thread so we don't block the UI
            self._record_thread = threading.Thread(
                target=self._record_loop, daemon=True
            )
            self._record_thread.start()

        except Exception as e:
            logger.error("Failed to start recording: %s", e)
            self._recording = False

    def _record_loop(self):
        """
        Background loop that captures audio chunks until recording stops.

        Runs in a daemon thread started by start_recording(). Each chunk
        is appended to self._frames for later assembly.
        """
        while self._recording and self._stream:
            try:
                data = self._stream.read(
                    AUDIO_CHUNK_SIZE,
                    exception_on_overflow=False,  # Don't crash on buffer overflow
                )
                self._frames.append(data)
            except Exception as e:
                logger.error("Error during recording: %s", e)
                break

    def stop_recording(self) -> np.ndarray | None:
        """
        Stop recording and return the captured audio as a numpy array.

        Called when the PTT button is released. Stops the stream, joins
        the recording thread, and assembles the audio data.

        Returns:
            NumPy array of int16 audio samples, or None if no audio captured.
        """
        with self._lock:
            if not self._recording:
                logger.warning("Not recording, nothing to stop.")
                return None
            self._recording = False

        # Wait for the recording thread to finish
        if hasattr(self, "_record_thread"):
            self._record_thread.join(timeout=2.0)

        # Close the stream
        if self._stream:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

        # Assemble the recorded frames into a numpy array
        if not self._frames:
            logger.warning("No audio frames captured.")
            return None

        raw_data = b"".join(self._frames)
        audio_array = np.frombuffer(raw_data, dtype=np.int16)

        duration = len(audio_array) / AUDIO_SAMPLE_RATE
        logger.info("Recording stopped. Captured %.1f seconds of audio.", duration)

        return audio_array

    def cleanup(self):
        """Release PyAudio resources on shutdown."""
        self._recording = False
        if self._stream:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
        if self._pa:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None
        logger.info("Audio manager cleaned up.")
