# main.py — Application entry point for the AI Dungeon Master
#
# Flow:
#   1. Show start screen — edit party, then click "Start Adventure"
#   2. Load heavy components (Whisper STT, Piper TTS, Ollama LLM)
#   3. Run the game loop with PTT -> Record -> STT -> LLM -> TTS -> Display
#   4. Pause menu allows saving game state and resuming later
#
# Run with: python main.py

import sys
import os
import logging
import threading

from config import DEV_MODE, CAMPAIGN_FILE, SCREEN_WIDTH, SCREEN_HEIGHT, TARGET_FPS

# ── Single instance lock ────────────────────────────────────────
LOCK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".dm.lock")

def _acquire_lock():
    """Ensure only one instance of the app runs at a time."""
    import fcntl
    lock_fd = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("Dungeon Master is already running.")
        sys.exit(0)
    lock_fd.write(str(os.getpid()))
    lock_fd.flush()
    return lock_fd

_lock_fd = _acquire_lock()

# ── Logging setup ────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)-14s] %(levelname)-7s %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("main")

if DEV_MODE:
    logger.info("=" * 50)
    logger.info("  AI DUNGEON MASTER — DEVELOPMENT MODE")
    logger.info("  PTT: SPACEBAR | Audio: default device")
    logger.info("=" * 50)
else:
    logger.info("=" * 50)
    logger.info("  AI DUNGEON MASTER — PRODUCTION MODE (Jetson)")
    logger.info("  PTT: GPIO pin 18 | Audio: Jabra Speak 710")
    logger.info("=" * 50)


class DungeonMasterApp:
    """
    Main application class that orchestrates all components.

    The flow is:
    1. Start screen — user edits party and clicks Start
    2. Load heavy components (STT, TTS, LLM)
    3. PTT -> Record -> STT -> LLM -> TTS -> Display loop
    4. Pause menu for save/resume
    """

    def __init__(self):
        """Lightweight init — just load config and init pygame."""
        import pygame
        pygame.init()
        pygame.display.set_caption("AI Dungeon Master")
        if DEV_MODE:
            self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
        else:
            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)

        # Load campaign config (lightweight, just YAML parsing)
        from core.prompt_builder import load_campaign
        self.campaign_config = load_campaign(CAMPAIGN_FILE)
        logger.info("Campaign loaded: %s", self.campaign_config["campaign"]["name"])

        # These are initialized later when the user clicks Start
        self.llm = None
        self.stt = None
        self.tts = None
        self.audio = None
        self.ui = None
        self.ptt = None
        self._processing = False
        self._session_active = True
        self._loaded_save = None  # Set if user loads a saved game

        # Start web config UI immediately so it's always available
        from web.app import run_web_server
        run_web_server(restart_callback=self._restart_session)
        logger.info("Web config UI available at http://localhost:8080")

    def run(self):
        """
        Main application loop:
        1. Show start screen
        2. If user clicks Start, load components and run the game
        3. When game ends (quit from pause), return to start screen
        4. Only exit when user quits from the start screen
        """
        import pygame

        while True:
            # ── Show start screen ────────────────────────────────────
            from display.start_screen import StartScreen
            from core.prompt_builder import load_campaign

            self.campaign_config = load_campaign(CAMPAIGN_FILE)
            start_screen = StartScreen(self.campaign_config)
            result = start_screen.run(self.screen)

            if result == "quit":
                pygame.quit()
                return

            # Check if user selected a saved game
            self._loaded_save = None
            if result == "load" and start_screen.selected_save:
                from core.save_manager import load_save
                self._loaded_save = load_save(start_screen.selected_save)
                logger.info("Loading saved game: %s", start_screen.selected_save)

            # Reload config (start screen may have edited party)
            self.campaign_config = load_campaign(CAMPAIGN_FILE)
            logger.info("Starting adventure with %d players.", len(self.campaign_config.get("party", [])))

            # ── Initialize heavy components ──────────────────────────
            self._init_game_components()

            # ── Wire up PTT ──────────────────────────────────────────
            # Always set UI callbacks for touch-to-talk and spacebar PTT
            self.ui._ptt_press_callback = self._on_ptt_press
            self.ui._ptt_release_callback = self._on_ptt_release
            if DEV_MODE:
                logger.info("PTT: Using pygame SPACEBAR/touch events (DEV_MODE)")
            else:
                try:
                    self.ptt.start()
                    logger.info("PTT: GPIO + touch-to-talk active.")
                except Exception as e:
                    logger.warning("GPIO unavailable (%s), using touch-to-talk only.", e)
                    self.ptt = None

            # ── Wire up pause menu callbacks ─────────────────────────
            self.ui._on_save_callback = self._save_game
            self.ui._on_quit_callback = lambda: None

            # ── Load saved game or deliver opening narration ─────────
            if self._loaded_save:
                self._restore_from_save(self._loaded_save)
            else:
                threading.Thread(target=self._deliver_opening, daemon=True).start()

            # ── Run the game display loop (blocks) ───────────────────
            logger.info("Starting display. Press SPACE to talk, ESC to quit.")
            self.ui.set_state("thinking")
            self.ui.run()

            # ── Cleanup game resources (but not pygame) ──────────────
            self._cleanup_game()
            logger.info("Returning to main menu.")

    def _init_game_components(self):
        """
        Initialize the heavy components: STT, TTS, LLM, Audio, UI.
        Called after the user clicks Start on the start screen.
        """
        logger.info("Loading game components...")

        # Show a loading message on screen
        self._show_loading("Loading speech recognition...")

        from core.prompt_builder import build_system_prompt
        self.system_prompt = build_system_prompt(CAMPAIGN_FILE)

        from core.llm import LLMClient
        max_words = self.campaign_config.get("guardrails", {}).get("max_narration_words", 60)
        self.llm = LLMClient(self.system_prompt, max_words=max_words)

        from core.stt import SpeechToText
        self.stt = SpeechToText()

        self._show_loading("Loading voices...")

        from core.tts import TextToSpeech
        self.tts = TextToSpeech(self.campaign_config)

        from core.audio import AudioManager
        self.audio = AudioManager()

        from display.ui import GameUI
        self.ui = GameUI(self.campaign_config, existing_screen=self.screen)

        from core.gpio_handler import PTTHandler
        self.ptt = PTTHandler(
            on_press=self._on_ptt_press,
            on_release=self._on_ptt_release,
        )

        logger.info("All components initialized.")

    def _show_loading(self, message: str):
        """Show a loading message on the pygame screen."""
        import pygame
        self.screen.fill((18, 12, 8))
        font = pygame.font.SysFont("georgia", 24)
        text = font.render(message, True, (200, 180, 140))
        rect = text.get_rect(center=(SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2))
        self.screen.blit(text, rect)

        # Small subtitle
        sub_font = pygame.font.SysFont("arial", 14, italic=True)
        sub = sub_font.render("Preparing the adventure...", True, (120, 110, 90))
        sub_rect = sub.get_rect(center=(SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2 + 40))
        self.screen.blit(sub, sub_rect)

        pygame.display.flip()

        # Pump events so the window doesn't freeze
        for event in pygame.event.get():
            pass

    def _deliver_opening(self):
        """Get and deliver the opening scene narration from the LLM."""
        try:
            self._processing = True
            self.ui.set_state("thinking")
            logger.info("Requesting opening narration from LLM...")

            narration, party_data = self.llm.get_opening_narration()

            if narration:
                logger.info("Opening narration received (%d chars).", len(narration))
                self.ui.update_party(party_data)
                self._speak_narration(narration)
            else:
                logger.warning("LLM returned empty opening narration.")
                self.ui.set_state("idle")

        except Exception as e:
            logger.error("Failed to get opening narration: %s", e)
            self.ui.set_state("idle")
        finally:
            self._processing = False

    def _on_ptt_press(self):
        """Called when PTT is pressed. Starts recording."""
        if self._processing:
            return
        logger.info("PTT pressed — recording started.")
        self.ui.set_state("listening")
        self.audio.start_recording()

    def _on_ptt_release(self):
        """Called when PTT is released. Triggers the STT -> LLM -> TTS pipeline."""
        if self._processing:
            return

        self._processing = True
        audio_data = self.audio.stop_recording()

        if audio_data is None:
            self._processing = False
            self.ui.set_state("idle")
            return

        threading.Thread(
            target=self._process_player_input,
            args=(audio_data,),
            daemon=True,
        ).start()

    def _process_player_input(self, audio_data):
        """STT -> LLM -> TTS -> Display pipeline. Runs in background thread."""
        try:
            self.ui.set_state("thinking")

            text = self.stt.transcribe(audio_data)
            if not text:
                self._processing = False
                self.ui.set_state("idle")
                return

            logger.info("Player said: '%s'", text)

            narration, party_data = self.llm.send(text)
            if not narration:
                self._processing = False
                self.ui.set_state("idle")
                return

            logger.info("LLM responded (%d chars).", len(narration))
            self.ui.update_party(party_data)
            self._speak_narration(narration)

        except ConnectionError as e:
            logger.error("LLM connection error: %s", e)
            self.ui.set_state("idle")
        except Exception as e:
            logger.error("Error processing player input: %s", e)
            self.ui.set_state("idle")
        finally:
            self._processing = False

    def _speak_narration(self, narration: str):
        """Parse narration and speak via TTS with UI sync."""
        logger.debug("Raw narration to TTS:\n%s", narration)
        self.ui.set_state("speaking")

        self.tts.parse_and_speak(
            narration,
            amplitude_callback=self.ui.set_amplitude,
            segment_callback=lambda speaker, text: self.ui.set_narration(text, speaker),
            progress_callback=self.ui.set_progress,
            done_callback=lambda: self.ui.set_state("idle"),
        )

    def _save_game(self):
        """Save the current game state. Called from the pause menu."""
        from core.save_manager import save_game

        # Get the last narration from conversation history as a summary
        summary = "Adventure in progress"
        if self.llm and len(self.llm.history) > 2:
            last_response = self.llm.history[-1].get("content", "")
            # Use first 100 chars of the last LLM response as summary
            clean = last_response.replace("\n", " ").strip()[:100]
            if clean:
                summary = clean + "..."

        campaign_name = self.campaign_config.get("campaign", {}).get("name", "Unknown")
        save_game(
            conversation_history=self.llm.history if self.llm else [],
            party_state=None,  # Could track this separately
            summary=summary,
            campaign_name=campaign_name,
        )
        logger.info("Game saved from pause menu.")

    def _restore_from_save(self, save_data: dict):
        """Restore game state from a save file."""
        if not save_data:
            return

        # Restore conversation history into the LLM client
        history = save_data.get("conversation_history", [])
        if history and self.llm:
            self.llm.history = history
            logger.info("Restored %d messages of conversation history.", len(history))

        # Set UI to idle — the player picks up where they left off
        self.ui.set_state("idle")
        self.ui.set_narration(save_data.get("summary", "Welcome back, adventurers..."), "NARRATOR")
        self.ui.set_progress(1.0)  # Show full text

    def _restart_session(self):
        """Restart the DM session (called from web UI)."""
        logger.info("Restarting session...")
        self.tts.stop()

        from core.prompt_builder import load_campaign, build_system_prompt
        self.campaign_config = load_campaign(CAMPAIGN_FILE)
        self.system_prompt = build_system_prompt(CAMPAIGN_FILE)

        from core.llm import LLMClient
        max_words = self.campaign_config.get("guardrails", {}).get("max_narration_words", 60)
        self.llm = LLMClient(self.system_prompt, max_words=max_words)

        from core.tts import TextToSpeech
        self.tts = TextToSpeech(self.campaign_config)

        from display.party_bar import PartyBar
        self.ui.party_bar = PartyBar(self.campaign_config.get("party", []))

        self._processing = False
        threading.Thread(target=self._deliver_opening, daemon=True).start()
        logger.info("Session restarted.")

    def _cleanup_game(self):
        """Clean up game resources when returning to menu (keep pygame alive)."""
        if self.tts:
            self.tts.stop()
        if self.ptt:
            self.ptt.cleanup()
        if self.audio:
            self.audio.cleanup()
        self._processing = False


def main():
    try:
        app = DungeonMasterApp()
        app.run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
    except Exception as e:
        logger.error("Fatal error: %s", e, exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
