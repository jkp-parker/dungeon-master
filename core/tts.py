# tts.py — Piper TTS multi-voice router for the AI Dungeon Master
#
# This module handles text-to-speech using Piper TTS. It parses LLM narration
# text by speaker tags (e.g. [NARRATOR], [GRIMJAW]) and routes each segment
# to the correct Piper voice model. While audio plays, it emits amplitude
# values to drive the mouth animation.
#
# Usage:
#   from core.tts import TextToSpeech
#   tts = TextToSpeech(campaign_config)
#   tts.parse_and_speak(narration_text, amplitude_callback=on_amplitude)

import io
import os
import re
import wave
import struct
import logging
import subprocess
import threading
import numpy as np

from config import (
    DEV_MODE, PIPER_BINARY, DEFAULT_VOICES, VOICES_DIR,
    DEV_OUTPUT_DEVICE_NAME, PROD_OUTPUT_DEVICE_NAME,
)

logger = logging.getLogger(__name__)

# Regex to split narration on speaker tags like [NARRATOR], [GRIMJAW],
# or [VILLAGE WOMAN]. Allows letters, spaces, underscores inside brackets.
SPEAKER_TAG_PATTERN = re.compile(
    r"\[([A-Z][A-Z_ ]*)\]\s*",
)


class TextToSpeech:
    """
    Multi-voice TTS engine using Piper.

    Each character in the campaign gets their own Piper voice model.
    When the LLM returns narration with speaker tags, this class splits it
    into segments and synthesizes each one with the correct voice.
    """

    def __init__(self, campaign_config: dict):
        """
        Initialize the TTS engine with voice mappings from campaign config.

        Args:
            campaign_config: The full campaign YAML config dict. Used to build
                             a mapping of character names to Piper voice models.
        """
        # Build the voice map: character name (uppercase) -> Piper model name
        self.voices: dict[str, str] = {}
        self._build_voice_map(campaign_config)

        # Callback for sending amplitude values to the mouth animator.
        # Set this externally or pass it to parse_and_speak().
        self.amplitude_callback = None

        # Callback for reporting playback progress (0.0 to 1.0) so the
        # UI can reveal words in sync with the audio.
        self.progress_callback = None

        # Flag to stop playback (used when session restarts)
        self._stop_flag = False

        # Lock to prevent overlapping audio playback from multiple threads
        self._playback_lock = threading.Lock()

        # Find the correct output device index at init time
        self._output_device_index = self._find_output_device()

        logger.info("TTS initialized with %d voice mappings.", len(self.voices))
        for name, voice in self.voices.items():
            logger.info("  %s -> %s", name, voice)

    def _find_output_device(self) -> int | None:
        """
        Find the audio output device index by name.

        In DEV_MODE: looks for the configured dev output device
        In production: uses the ALSA default for MAX98357A

        Returns the device index, or None to use system default.
        """
        try:
            import pyaudio
            pa = pyaudio.PyAudio()
            target = DEV_OUTPUT_DEVICE_NAME if DEV_MODE else PROD_OUTPUT_DEVICE_NAME

            for i in range(pa.get_device_count()):
                info = pa.get_device_info_by_index(i)
                if (target.lower() in info["name"].lower()
                        and info["maxOutputChannels"] > 0):
                    logger.info("Found output device: '%s' (index %d)", info["name"], i)
                    pa.terminate()
                    return i

            # Fallback: use the default output device
            default_idx = pa.get_default_output_device_info()["index"]
            default_name = pa.get_default_output_device_info()["name"]
            logger.info("Output device '%s' not found. Using default: '%s' (index %d)",
                        target, default_name, default_idx)
            pa.terminate()
            return default_idx
        except Exception as e:
            logger.warning("Could not detect output device: %s", e)
            return None

    def _build_voice_map(self, config: dict):
        """
        Build the character-to-voice mapping from campaign config.

        Reads the narrator voice and all NPC voices. Falls back to
        DEFAULT_VOICES for any characters without explicit voice config.
        """
        characters = config.get("characters", {})

        # Narrator voice
        narrator = characters.get("narrator", {})
        self.voices["NARRATOR"] = narrator.get(
            "voice", DEFAULT_VOICES["narrator"]
        )

        # NPC voices
        for npc in characters.get("npcs", []):
            name_key = npc["name"].upper()
            if "voice" in npc:
                self.voices[name_key] = npc["voice"]
            elif not npc.get("friendly", True):
                # Villains get the villain voice by default
                self.voices[name_key] = DEFAULT_VOICES["villain"]
            else:
                # Friendly NPCs get the female voice by default
                self.voices[name_key] = DEFAULT_VOICES["female"]

    def get_voice(self, speaker: str) -> str:
        """
        Look up the Piper voice model for a speaker name.

        For named NPCs, returns their configured voice.
        For unnamed characters (VILLAGER, GUARD, etc.), returns the female
        voice so they sound different from the narrator.
        Falls back to narrator voice only for [NARRATOR].
        """
        key = speaker.upper().strip()

        # Also try with spaces replaced by underscores (e.g. "VILLAGE WOMAN" -> "VILLAGE_WOMAN")
        key_underscore = key.replace(" ", "_")

        if key in self.voices:
            voice_name = self.voices[key]
        elif key_underscore in self.voices:
            voice_name = self.voices[key_underscore]
        elif key == "NARRATOR":
            voice_name = self.voices.get("NARRATOR", DEFAULT_VOICES["narrator"])
        else:
            # Unnamed character — use female voice so they sound distinct
            voice_name = DEFAULT_VOICES["female"]
            logger.debug("Unknown speaker '%s', using female voice.", key)
        return self._resolve_voice_path(voice_name)

    def _resolve_voice_path(self, voice_name: str) -> str:
        """
        Resolve a voice name to a full file path.

        Checks the voices/ directory for a matching .onnx file.
        If found, returns the full path so Piper can load it directly.
        If not found, returns the voice name as-is (Piper may find it
        in its own default model directory).
        """
        onnx_path = os.path.join(VOICES_DIR, f"{voice_name}.onnx")
        if os.path.exists(onnx_path):
            return onnx_path
        return voice_name

    def parse_and_speak(
        self,
        text: str,
        amplitude_callback=None,
        segment_callback=None,
        progress_callback=None,
        done_callback=None,
    ):
        """
        Parse narration text by speaker tags and speak each segment.

        This is the main entry point. It:
        1. Splits the text on [SPEAKER] tags
        2. For each segment, calls segment_callback with the cleaned text
        3. Calls Piper to synthesize audio
        4. Plays the audio while emitting amplitude and progress values
        5. Calls done_callback when finished

        Args:
            text: The narration text with [SPEAKER] tags.
            amplitude_callback: Function(float) called with amplitude 0.0-1.0
                                while audio plays, to drive mouth animation.
            segment_callback: Function(speaker, cleaned_text) called just before
                              each segment is spoken, so the UI can display it.
            progress_callback: Function(float) called with playback progress 0.0-1.0
                               so the UI can reveal words in sync with audio.
            done_callback: Function() called when all speech is done.
        """
        if amplitude_callback:
            self.amplitude_callback = amplitude_callback
        if progress_callback:
            self.progress_callback = progress_callback

        self._stop_flag = False

        # Parse the text into (speaker, text) segments
        segments = self._parse_segments(text)

        if not segments:
            # Fallback: if no speaker tags found, treat entire text as narrator
            logger.info("No speaker tags found — treating entire text as NARRATOR.")
            segments = [("NARRATOR", self._clean_text_for_speech(text))]

        for speaker, segment_text in segments:
            if self._stop_flag:
                break

            voice = self.get_voice(speaker)
            cleaned = self._clean_text_for_speech(segment_text)
            if not cleaned:
                continue

            logger.info("Speaking as %s with voice %s: %.50s...", speaker, voice, cleaned)

            # Tell the UI what text is being spoken right now
            if segment_callback:
                segment_callback(speaker, cleaned)

            # Synthesize and play the audio
            self._synthesize_and_play(cleaned, voice)

        # Signal that speaking is done
        if self.amplitude_callback:
            self.amplitude_callback(0.0)
        if done_callback:
            done_callback()

    def _parse_segments(self, text: str) -> list[tuple[str, str]]:
        """
        Split narration text into (speaker, text) segments.

        Example input:
            "[NARRATOR] The door creaks open. [GRIMJAW] Who dares enter?"
        Returns:
            [("NARRATOR", "The door creaks open."), ("GRIMJAW", "Who dares enter?")]
        """
        segments = []

        # Split on speaker tags, keeping the tag as a group
        parts = SPEAKER_TAG_PATTERN.split(text)

        # parts will look like: ['', 'NARRATOR', ' The door creaks...', 'GRIMJAW', ' Who dares...']
        # Index 0 is any text before the first tag (usually empty)
        # Then alternating: tag, text, tag, text, ...

        i = 0
        # Skip any text before the first speaker tag
        if parts and not parts[0].strip():
            i = 1

        while i < len(parts):
            if i + 1 < len(parts):
                speaker = parts[i].strip()
                content = parts[i + 1].strip()
                if speaker and content:
                    segments.append((speaker, content))
                i += 2
            else:
                break

        return segments

    def _clean_text_for_speech(self, text: str) -> str:
        """
        Clean text before sending to Piper TTS.

        Strips speaker tags, markdown formatting, asterisks, hashes, and
        other characters that Piper would read aloud instead of ignoring.
        """
        # Remove any remaining [SPEAKER] tags the parser might have missed
        cleaned = re.sub(r"\[[A-Z][A-Z_ ]*\]", "", text)
        # Remove LLM artifacts like (player's name): or (Finn): or **Finn:**
        cleaned = re.sub(r"\([\w\s']+\)\s*:?\s*", "", cleaned)
        # Remove character name prefixes like "Finn:" or "NARRATOR:" at start of lines
        cleaned = re.sub(r"^[A-Za-z_]+:\s*", "", cleaned)
        # Remove markdown bold/italic markers (**, *, __)
        cleaned = re.sub(r"\*{1,3}", "", cleaned)
        cleaned = re.sub(r"_{1,3}", "", cleaned)
        # Remove markdown headings (## etc)
        cleaned = re.sub(r"#{1,6}\s*", "", cleaned)
        # Remove JSON/code blocks the LLM sometimes outputs
        cleaned = re.sub(r"```[\s\S]*?```", "", cleaned)
        cleaned = re.sub(r"`[^`]*`", "", cleaned)
        # Remove <party_update>...</party_update> blocks if any leaked through
        cleaned = re.sub(r"<party_update>.*?</party_update>", "", cleaned, flags=re.DOTALL)
        # Remove any other XML-like tags
        cleaned = re.sub(r"<[^>]+>", "", cleaned)
        # Remove raw JSON objects
        cleaned = re.sub(r"\{[^}]*\}", "", cleaned)
        # Remove plain-text stat lines (HP:, Gold:, Condition:, etc.)
        cleaned = re.sub(r"(?i)\b(HP|Gold|Condition|Max HP|Status)\s*:\s*\S+", "", cleaned)
        # Remove lines that look like player stat summaries (e.g. "Finn: HP 100/100, Gold 10")
        cleaned = re.sub(r"(?m)^\s*\w+\s*:.*(?:HP|Gold|Condition).*$", "", cleaned)
        # Remove "Party Update" or "Party Stats" headings
        cleaned = re.sub(r"(?i)party\s*(update|stats)\s*:?\s*", "", cleaned)
        # Collapse multiple spaces and trim
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned

    def _synthesize_and_play(self, text: str, voice: str):
        """
        Call Piper TTS to synthesize text and play the resulting audio.

        Piper is called as a subprocess. The synthesized WAV audio is captured
        and played back while emitting amplitude values for mouth animation.

        Args:
            text: The text to synthesize.
            voice: The Piper voice model name (e.g. "en_US-ryan-high").
        """
        # Clean the text so Piper doesn't read tags and markdown aloud
        text = self._clean_text_for_speech(text)
        if not text:
            return

        try:
            # Call Piper to synthesize speech to WAV on stdout
            # Piper command: echo "text" | piper --model <voice> --output_raw
            result = subprocess.run(
                [
                    PIPER_BINARY,
                    "--model", voice,
                    "--output-raw",
                ],
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=120,
            )

            if result.returncode != 0:
                logger.error("Piper TTS failed: %s", result.stderr.decode())
                return

            # Piper outputs raw 16-bit mono PCM at 22050 Hz
            raw_audio = result.stdout
            if not raw_audio:
                logger.warning("Piper returned empty audio.")
                return

            # Convert raw bytes to numpy array for amplitude analysis
            audio_array = np.frombuffer(raw_audio, dtype=np.int16)

            # Play the audio and emit amplitude values
            self._play_audio_with_amplitude(audio_array, sample_rate=22050)

        except FileNotFoundError:
            logger.error(
                "Piper binary not found at '%s'. "
                "Install Piper TTS or check PIPER_BINARY path in config.py.",
                PIPER_BINARY,
            )
        except subprocess.TimeoutExpired:
            logger.error("Piper TTS timed out after 30 seconds.")
        except Exception as e:
            logger.error("TTS synthesis error: %s", e)

    def _play_audio_with_amplitude(
        self, audio: np.ndarray, sample_rate: int = 22050
    ):
        """
        Play audio through the speaker while emitting amplitude values.

        The audio is played using PyAudio. While playing, we calculate the
        RMS amplitude of each chunk and emit it via the amplitude callback
        to drive the mouth animation.

        Uses a lock to prevent two threads from playing audio at the same time.

        Args:
            audio: NumPy array of int16 audio samples.
            sample_rate: Sample rate of the audio (Piper default is 22050).
        """
        # Acquire the lock so only one playback happens at a time
        with self._playback_lock:
            self._play_audio_locked(audio, sample_rate)

    def _play_audio_locked(self, audio: np.ndarray, sample_rate: int):
        """Inner playback method, called while holding _playback_lock."""
        try:
            import pyaudio
        except ImportError:
            logger.error("PyAudio not installed. Cannot play audio.")
            return

        pa = pyaudio.PyAudio()
        chunk_size = 1024

        # Open the output stream on the detected device
        stream = pa.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=sample_rate,
            output=True,
            output_device_index=self._output_device_index,
        )

        try:
            total_chunks = max(1, len(audio) // chunk_size)

            # Play audio in chunks, calculating amplitude for each
            for i in range(0, len(audio), chunk_size):
                if self._stop_flag:
                    break

                chunk = audio[i : i + chunk_size]
                chunk_index = i // chunk_size

                # Calculate RMS amplitude normalized to 0.0 - 1.0
                if len(chunk) > 0:
                    rms = np.sqrt(np.mean(chunk.astype(np.float32) ** 2))
                    amplitude = min(rms / 16000.0, 1.0)  # Normalize

                    # Send amplitude to mouth animator
                    if self.amplitude_callback:
                        self.amplitude_callback(amplitude)

                # Send playback progress (0.0 to 1.0) for word reveal
                if self.progress_callback:
                    progress = min(1.0, (chunk_index + 1) / total_chunks)
                    self.progress_callback(progress)

                # Play the chunk
                stream.write(chunk.tobytes())

            # Signal playback complete
            if self.progress_callback:
                self.progress_callback(1.0)

        finally:
            stream.stop_stream()
            stream.close()
            pa.terminate()

    def stop(self):
        """Stop any currently playing audio. Called on session restart."""
        self._stop_flag = True
        logger.info("TTS playback stopped.")
