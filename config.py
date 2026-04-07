# config.py — Global settings and platform switching for AI Dungeon Master
#
# DEV_MODE is the master switch that controls ALL platform-specific behavior.
# Set to True when developing on Windows, False when deploying to Jetson.

import os

# ──────────────────────────────────────────────────────────────────────
# PLATFORM SWITCH — Change this single flag to switch between dev and production
# ──────────────────────────────────────────────────────────────────────
DEV_MODE = False  # True = Windows desktop dev, False = Jetson production

# ──────────────────────────────────────────────────────────────────────
# PATHS
# ──────────────────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CAMPAIGN_FILE = os.path.join(BASE_DIR, "campaign.yaml")

# ──────────────────────────────────────────────────────────────────────
# LLM SETTINGS
# ──────────────────────────────────────────────────────────────────────
OLLAMA_URL = "http://172.16.160.31:11434"
LLM_MODEL = "gemma3:12b"  # Options: gemma3:1b, gemma3:4b, gemma3:12b, mistral:7b-instruct-q4_K_M

# ──────────────────────────────────────────────────────────────────────
# STT SETTINGS
# ──────────────────────────────────────────────────────────────────────
WHISPER_MODEL = "base"              # Options: tiny, base, small, medium, large
MIN_RECORDING_SECONDS = 0.5         # Ignore recordings shorter than this

# ──────────────────────────────────────────────────────────────────────
# TTS SETTINGS
# ──────────────────────────────────────────────────────────────────────
# Default Piper voice models mapped by character archetype.
# These are used when campaign.yaml doesn't specify a voice.
DEFAULT_VOICES = {
    "narrator":  "en_US-ryan-high",
    "villain":   "en_US-danny-low",
    "female":    "en_GB-alba-medium",
    "elderly":   "en_GB-cori-high",
}

# Path to the Piper TTS binary — adjust if installed elsewhere
PIPER_BINARY = os.path.join(BASE_DIR, "piper", "piper")

# Directory containing Piper .onnx voice model files
VOICES_DIR = os.path.join(BASE_DIR, "voices")

# ──────────────────────────────────────────────────────────────────────
# GPIO SETTINGS (Jetson production only, ignored in DEV_MODE)
# ──────────────────────────────────────────────────────────────────────
PTT_PIN = 18   # Physical push-to-talk button, input with 10k pull-up, active LOW
LED_PIN = 24   # Illuminated button LED, output, HIGH when listening

# ──────────────────────────────────────────────────────────────────────
# AUDIO SETTINGS
# ──────────────────────────────────────────────────────────────────────
AUDIO_SAMPLE_RATE = 16000   # 16 kHz for Whisper compatibility
AUDIO_CHANNELS = 1          # Mono recording
AUDIO_CHUNK_SIZE = 1024     # Frames per buffer

# In DEV_MODE we use the Jabra Speak 710 (detected by name).
# In production we use the ReSpeaker USB Mic Array for input
# and the MAX98357A I2S amp for output via ALSA.
DEV_INPUT_DEVICE_NAME = "Echo Cancelling Speakerphone"
DEV_OUTPUT_DEVICE_NAME = "Echo Cancelling Speakerphone"
PROD_INPUT_DEVICE_NAME = "Jabra"
PROD_OUTPUT_DEVICE_NAME = "Jabra"

# ──────────────────────────────────────────────────────────────────────
# DISPLAY SETTINGS
# ──────────────────────────────────────────────────────────────────────
SCREEN_WIDTH = 1024
SCREEN_HEIGHT = 600
TARGET_FPS = 30

# ──────────────────────────────────────────────────────────────────────
# WEB UI SETTINGS
# ──────────────────────────────────────────────────────────────────────
WEB_HOST = "0.0.0.0"
WEB_PORT = 8080
