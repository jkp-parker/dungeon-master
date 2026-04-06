# app.py — Flask web UI for the AI Dungeon Master config
#
# This provides a parent-friendly web interface at http://localhost:8080
# for configuring the campaign, characters, guardrails, and adventure.
# It reads and writes campaign.yaml and can signal the main app to restart.
#
# Endpoints:
#   GET  /                  — Main config page (single page app)
#   GET  /api/config        — Returns current campaign config as JSON
#   POST /api/config        — Saves updated config to campaign.yaml
#   GET  /api/voices        — Returns list of available Piper voice models
#   POST /api/preview_voice — Synthesize sample text and return audio
#   POST /api/restart       — Signal the main app to reload and restart
#
# Usage:
#   from web.app import create_app
#   app = create_app(restart_callback=my_restart_fn)
#   app.run(host="0.0.0.0", port=8080)

import os
import json
import logging
import subprocess

import yaml
from flask import Flask, render_template, request, jsonify, send_file

from config import CAMPAIGN_FILE, WEB_HOST, WEB_PORT, PIPER_BINARY

logger = logging.getLogger(__name__)

# This callback is set by main.py so the web UI can trigger a session restart
_restart_callback = None


def create_app(restart_callback=None) -> Flask:
    """
    Create and configure the Flask app.

    Args:
        restart_callback: Function to call when /api/restart is hit.
                          Should reload campaign.yaml and restart the
                          DM session (clear conversation history, replay
                          opening scene).

    Returns:
        Configured Flask app instance.
    """
    global _restart_callback
    _restart_callback = restart_callback

    app = Flask(
        __name__,
        template_folder=os.path.join(os.path.dirname(__file__), "templates"),
        static_folder=os.path.join(os.path.dirname(__file__), "static"),
    )

    # ── Routes ───────────────────────────────────────────────────────

    @app.route("/")
    def index():
        """Serve the main config page."""
        return render_template("index.html")

    @app.route("/api/config", methods=["GET"])
    def get_config():
        """Return the current campaign.yaml as JSON."""
        try:
            with open(CAMPAIGN_FILE, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f)
            return jsonify(config)
        except FileNotFoundError:
            return jsonify({"error": "campaign.yaml not found"}), 404
        except yaml.YAMLError as e:
            return jsonify({"error": f"YAML parse error: {e}"}), 500

    @app.route("/api/config", methods=["POST"])
    def save_config():
        """
        Save updated config to campaign.yaml.

        Expects JSON body matching the campaign.yaml structure.
        Validates basic structure before saving.
        """
        try:
            new_config = request.get_json()
            if not new_config:
                return jsonify({"error": "No JSON data received"}), 400

            # Basic validation — make sure required top-level keys exist
            required_keys = ["campaign", "guardrails", "party", "characters", "adventure"]
            for key in required_keys:
                if key not in new_config:
                    return jsonify({"error": f"Missing required key: {key}"}), 400

            # Write to YAML file
            with open(CAMPAIGN_FILE, "w", encoding="utf-8") as f:
                yaml.dump(
                    new_config,
                    f,
                    default_flow_style=False,
                    allow_unicode=True,
                    sort_keys=False,
                    width=80,
                )

            logger.info("Campaign config saved via web UI.")
            return jsonify({"status": "saved"})

        except Exception as e:
            logger.error("Failed to save config: %s", e)
            return jsonify({"error": str(e)}), 500

    @app.route("/api/voices", methods=["GET"])
    def get_voices():
        """
        Return a list of available Piper voice models.

        Calls 'piper --list-voices' or returns a default list if Piper
        is not available.
        """
        try:
            result = subprocess.run(
                [PIPER_BINARY, "--list-voices"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                voices = [
                    line.strip()
                    for line in result.stdout.strip().split("\n")
                    if line.strip()
                ]
                return jsonify({"voices": voices})
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        # Fallback: return commonly available Piper voices
        default_voices = [
            "en_US-ryan-high",
            "en_US-danny-low",
            "en_GB-alba-medium",
            "en_GB-cori-high",
            "en_US-lessac-medium",
            "en_US-amy-medium",
            "en_US-joe-medium",
        ]
        return jsonify({"voices": default_voices})

    @app.route("/api/preview_voice", methods=["POST"])
    def preview_voice():
        """
        Preview a Piper voice by synthesizing sample text.

        Expects JSON body with:
            voice: Piper voice model name
            text: Sample text to synthesize (optional, defaults to a sample)

        Returns the synthesized audio as a WAV file.
        """
        data = request.get_json()
        if not data or "voice" not in data:
            return jsonify({"error": "Missing 'voice' parameter"}), 400

        voice = data["voice"]
        text = data.get("text", "Welcome, brave adventurers, to a tale of mystery and wonder!")

        try:
            # Call Piper to synthesize the text
            result = subprocess.run(
                [PIPER_BINARY, "--model", voice, "--output_raw"],
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=15,
            )

            if result.returncode != 0:
                return jsonify({"error": f"Piper TTS failed: {result.stderr.decode()}"}), 500

            # Wrap raw PCM in a WAV header for browser playback
            import io
            import wave

            raw_audio = result.stdout
            wav_buffer = io.BytesIO()
            with wave.open(wav_buffer, "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)  # 16-bit
                wav_file.setframerate(22050)  # Piper default rate
                wav_file.writeframes(raw_audio)

            wav_buffer.seek(0)
            return send_file(wav_buffer, mimetype="audio/wav")

        except FileNotFoundError:
            return jsonify({
                "error": "Piper binary not found. Install Piper TTS first."
            }), 500
        except subprocess.TimeoutExpired:
            return jsonify({"error": "Voice preview timed out"}), 500

    @app.route("/api/restart", methods=["POST"])
    def restart_session():
        """
        Signal the main DM app to reload config and restart the session.

        This clears the conversation history and replays the opening scene.
        """
        if _restart_callback:
            try:
                _restart_callback()
                logger.info("Session restart triggered via web UI.")
                return jsonify({"status": "restarting"})
            except Exception as e:
                logger.error("Restart failed: %s", e)
                return jsonify({"error": str(e)}), 500
        else:
            return jsonify({"error": "Restart callback not configured"}), 500

    return app


def run_web_server(restart_callback=None):
    """
    Start the Flask web server in a background thread.

    This is called from main.py so the web UI runs alongside the
    pygame display without blocking.

    Args:
        restart_callback: Function to call on session restart.
    """
    app = create_app(restart_callback)

    # Run Flask in a daemon thread so it doesn't block shutdown
    import threading

    server_thread = threading.Thread(
        target=lambda: app.run(
            host=WEB_HOST,
            port=WEB_PORT,
            debug=False,       # No debug mode in threaded context
            use_reloader=False, # No auto-reload in production
        ),
        daemon=True,
    )
    server_thread.start()
    logger.info("Web config UI running at http://%s:%d", WEB_HOST, WEB_PORT)
