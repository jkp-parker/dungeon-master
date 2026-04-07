# ui.py — Main pygame UI manager for the AI Dungeon Master
#
# This module runs the pygame display loop at 30fps. The screen is 1024x600
# and divided into two zones:
#   Top 70%  (0-420px):  Mouth animation, speaker name, narration text
#   Bottom 30% (420-600px): Party status bar
#
# The UI never blocks — all LLM/STT/TTS work happens in background threads.
# This module only reads shared state and renders the current frame.
#
# Usage:
#   from display.ui import GameUI
#   ui = GameUI(campaign_config)
#   ui.run()  # starts the pygame main loop (blocking)

import threading
import logging
import pygame

from config import SCREEN_WIDTH, SCREEN_HEIGHT, TARGET_FPS, DEV_MODE
from display.mouth import MouthAnimator
from display.party_bar import PartyBar

logger = logging.getLogger(__name__)

# ── Colors ───────────────────────────────────────────────────────────
COLOR_BG = (18, 12, 8)                   # Very dark dungeon stone
COLOR_TEXT_NARRATION = (230, 220, 200)    # Warm white for narration
COLOR_TEXT_SHADOW = (0, 0, 0)             # Text shadow
COLOR_TEXT_SPEAKER = (200, 180, 100)      # Gold for speaker names
COLOR_TEXT_STATUS = (150, 140, 120)       # Muted status text
COLOR_TEXT_BOX_BG = (10, 8, 5, 180)       # Semi-transparent dark bg

# ── Layout ───────────────────────────────────────────────────────────
MOUTH_CENTER_X = SCREEN_WIDTH // 2
MOUTH_CENTER_Y = 200                      # Center of the mouth area
NARRATION_BOTTOM = 415                    # Bottom edge of narration area (just above party bar)
NARRATION_TOP = 310                       # Top edge — narration text fills between TOP and BOTTOM
NARRATION_MAX_WIDTH = SCREEN_WIDTH - 80   # Max width for text wrapping
SPEAKER_Y = 80                            # Y position for speaker name
STATUS_Y = 20                             # Y position for status indicator


class GameUI:
    """
    Main pygame display manager.

    Handles the game loop, renders the mouth animation, narration text,
    and party bar. All state is updated externally by the game engine
    via thread-safe setters.
    """

    def __init__(self, campaign_config: dict, existing_screen=None):
        """
        Initialize the UI with campaign config.

        Args:
            campaign_config: Full campaign YAML config dict, used to
                             initialize the party bar with player data.
            existing_screen: If provided, reuse this pygame surface
                             instead of creating a new window.
        """
        # ── Pygame init ──────────────────────────────────────────────
        if existing_screen:
            self.screen = existing_screen
        else:
            pygame.init()
            pygame.display.set_caption("AI Dungeon Master")
            if DEV_MODE:
                self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
            else:
                self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)

        self.clock = pygame.time.Clock()

        # ── Sub-components ───────────────────────────────────────────
        self.mouth = MouthAnimator()
        self.party_bar = PartyBar(campaign_config.get("party", []))

        # ── PTT callbacks (set by main.py for DEV_MODE spacebar PTT) ──
        self._ptt_press_callback = None
        self._ptt_release_callback = None
        self._space_held = False
        self._touch_held = False  # Touch-to-talk state for touchscreen

        # ── Shared state (updated from other threads) ────────────────
        self._lock = threading.Lock()
        self._running = True
        self._paused = False              # True when pause overlay is shown
        self._segment_words = []          # All words in the current segment
        self._words_revealed = 0          # How many words to show (driven by TTS progress)
        self._speaker_name = ""           # Current speaker name above mouth
        self._status_text = ""            # Status line (e.g. "Thinking...")
        self._state = "idle"              # idle, listening, thinking, speaking

        # ── Pause menu callbacks (set by main.py) ────────────────────
        self._on_save_callback = None     # Called when user clicks Save in pause menu
        self._on_quit_callback = None     # Called when user clicks Quit in pause menu

        # ── Fonts ────────────────────────────────────────────────────
        self._font_narration = pygame.font.SysFont("georgia", 20)
        self._font_speaker = pygame.font.SysFont("georgia", 24, bold=True)
        self._font_status = pygame.font.SysFont("arial", 16, italic=True)
        self._font_pause_title = pygame.font.SysFont("georgia", 32, bold=True)
        self._font_pause_btn = pygame.font.SysFont("georgia", 18)

        # ── Pause menu button rects ──────────────────────────────────
        btn_w, btn_h = 200, 45
        btn_x = (SCREEN_WIDTH - btn_w) // 2
        self._pause_resume_rect = pygame.Rect(btn_x, 230, btn_w, btn_h)
        self._pause_save_rect = pygame.Rect(btn_x, 290, btn_w, btn_h)
        self._pause_quit_rect = pygame.Rect(btn_x, 350, btn_w, btn_h)
        self._pause_saved_msg = ""        # Shows "Game saved!" briefly
        self._pause_saved_timer = 0.0

        # ── Pause button in top-right corner ─────────────────────────
        self._pause_btn_rect = pygame.Rect(SCREEN_WIDTH - 50, 8, 40, 28)

        logger.info("UI initialized: %dx%d @ %dfps", SCREEN_WIDTH, SCREEN_HEIGHT, TARGET_FPS)

    # ── State setters (called from other threads) ────────────────────

    def set_narration(self, text: str, speaker: str = "NARRATOR"):
        """
        Set the narration text for the current segment.

        Thread-safe. Called by the TTS engine as each segment starts speaking.
        Words are revealed progressively as set_progress() is called.

        Args:
            text: The cleaned text being spoken right now.
            speaker: The speaker name to show above the mouth.
        """
        with self._lock:
            self._segment_words = text.split() if text else []
            self._words_revealed = 0
            self._speaker_name = speaker

    def set_progress(self, progress: float):
        """
        Set the playback progress for the current segment (0.0 to 1.0).

        Thread-safe. Called by the TTS playback loop as audio plays.
        Controls how many words are visible on screen.

        Args:
            progress: Float from 0.0 (start) to 1.0 (all words visible).
        """
        with self._lock:
            if self._segment_words:
                total = len(self._segment_words)
                self._words_revealed = max(1, int(progress * total))

    def clear_narration(self):
        """Clear the narration text from the display. Thread-safe."""
        with self._lock:
            self._segment_words = []
            self._words_revealed = 0
            self._speaker_name = ""

    def set_state(self, state: str):
        """
        Set the overall UI state.

        Thread-safe. Controls mouth animation state and status text.

        Args:
            state: One of "idle", "listening", "thinking", "speaking"
        """
        with self._lock:
            self._state = state

            if state == "idle":
                self.mouth.set_state("idle")
                self._status_text = "Press and hold the button to speak"
            elif state == "listening":
                self.mouth.set_state("listening")
                self._status_text = "Listening..."
            elif state == "thinking":
                self.mouth.set_state("idle")
                self._status_text = "The Dungeon Master is thinking..."
            elif state == "speaking":
                self.mouth.set_state("speaking")
                self._status_text = ""

    def set_amplitude(self, amplitude: float):
        """
        Set the current TTS audio amplitude for mouth animation.

        Thread-safe. Called by the TTS engine while speaking.
        """
        self.mouth.set_amplitude(amplitude)

    def update_party(self, party_data: dict | None):
        """
        Update the party bar with new data from the LLM.

        Thread-safe.
        """
        with self._lock:
            self.party_bar.update_party(party_data)

    def request_quit(self):
        """Signal the UI to shut down."""
        self._running = False

    # ── Main game loop ───────────────────────────────────────────────

    def run(self):
        """
        Run the pygame main loop. This blocks until the window is closed.

        Call this from the main thread. All rendering happens here.
        """
        logger.info("Starting pygame display loop.")

        while self._running:
            dt = self.clock.tick(TARGET_FPS) / 1000.0  # Delta time in seconds

            # ── Handle events ────────────────────────────────────────
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self._running = False

                elif self._paused:
                    # ── Pause menu event handling ────────────────────
                    if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                        self._paused = False  # Resume
                    elif event.type == pygame.MOUSEBUTTONDOWN:
                        if self._pause_resume_rect.collidepoint(event.pos):
                            self._paused = False
                        elif self._pause_save_rect.collidepoint(event.pos):
                            if self._on_save_callback:
                                self._on_save_callback()
                                self._pause_saved_msg = "Game saved!"
                                self._pause_saved_timer = 2.0
                        elif self._pause_quit_rect.collidepoint(event.pos):
                            if self._on_quit_callback:
                                self._on_quit_callback()
                            self._running = False

                else:
                    # ── Normal game event handling ───────────────────
                    if event.type == pygame.MOUSEBUTTONDOWN:
                        if self._pause_btn_rect.collidepoint(event.pos):
                            self._paused = True
                        elif not self._touch_held:
                            # Touch-to-talk: touch anywhere else to start recording
                            self._touch_held = True
                            if self._ptt_press_callback:
                                self._ptt_press_callback()
                    elif event.type == pygame.MOUSEBUTTONUP:
                        if self._touch_held:
                            self._touch_held = False
                            if self._ptt_release_callback:
                                self._ptt_release_callback()
                    if event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_ESCAPE:
                            self._paused = True  # Open pause menu
                        elif event.key == pygame.K_SPACE and not self._space_held:
                            self._space_held = True
                            if self._ptt_press_callback:
                                self._ptt_press_callback()
                    elif event.type == pygame.KEYUP:
                        if event.key == pygame.K_SPACE and self._space_held:
                            self._space_held = False
                            if self._ptt_release_callback:
                                self._ptt_release_callback()

            # ── Update ───────────────────────────────────────────────
            if not self._paused:
                self._update(dt)

            # Tick down the "saved" message timer
            if self._pause_saved_timer > 0:
                self._pause_saved_timer -= dt
                if self._pause_saved_timer <= 0:
                    self._pause_saved_msg = ""

            # ── Draw ─────────────────────────────────────────────────
            self._draw()
            if self._paused:
                self._draw_pause_overlay()

            # ── Flip display ─────────────────────────────────────────
            pygame.display.flip()

        logger.info("Pygame display loop ended.")

    def _update(self, dt: float):
        """Update all animated elements."""
        self.mouth.update(dt)
        self.party_bar.update(dt)

    def _draw(self):
        """Draw the complete frame."""
        # ── Background ───────────────────────────────────────────────
        self.screen.fill(COLOR_BG)

        # ── Status text at top ───────────────────────────────────────
        with self._lock:
            status = self._status_text
            speaker = self._speaker_name
            state = self._state
            # Build visible text from revealed words
            if self._segment_words and self._words_revealed > 0:
                displayed = " ".join(self._segment_words[:self._words_revealed])
            else:
                displayed = ""

        if status:
            self._draw_text_centered(
                status, self._font_status, COLOR_TEXT_STATUS, STATUS_Y
            )

        # ── Speaker name above mouth ─────────────────────────────────
        if speaker and state == "speaking":
            display_name = speaker if speaker != "NARRATOR" else ""
            if display_name:
                self._draw_text_centered(
                    display_name, self._font_speaker, COLOR_TEXT_SPEAKER, SPEAKER_Y
                )

        # ── Mouth animation ──────────────────────────────────────────
        self.mouth.draw(self.screen, MOUTH_CENTER_X, MOUTH_CENTER_Y)

        # ── Narration text (synced to TTS) ───────────────────────────
        if displayed:
            self._draw_narration(displayed)

        # ── Party bar ────────────────────────────────────────────────
        self.party_bar.draw(self.screen)

        # ── Pause button (top-right corner) ──────────────────────────
        mouse = pygame.mouse.get_pos()
        hovered = self._pause_btn_rect.collidepoint(mouse)
        btn_color = (60, 50, 35) if hovered else (40, 33, 25)
        pygame.draw.rect(self.screen, btn_color, self._pause_btn_rect, border_radius=4)
        pygame.draw.rect(self.screen, (80, 65, 45), self._pause_btn_rect, 1, border_radius=4)
        # Draw two vertical bars (pause icon)
        bx = self._pause_btn_rect.centerx
        by = self._pause_btn_rect.centery
        pygame.draw.rect(self.screen, (180, 170, 150), (bx - 6, by - 7, 4, 14))
        pygame.draw.rect(self.screen, (180, 170, 150), (bx + 2, by - 7, 4, 14))

    def _draw_narration(self, text: str):
        """
        Draw narration text with word wrap on a semi-transparent background.

        Text fills upward from the party bar. If there are more lines than
        fit in the available space, only the last lines are shown so the
        most recent text is always visible.

        Args:
            text: The visible narration text to render.
        """
        if not text:
            return

        # Word-wrap the text to fit the screen width
        lines = self._wrap_text(text, self._font_narration, NARRATION_MAX_WIDTH)

        line_height = self._font_narration.get_linesize()
        available_height = NARRATION_BOTTOM - NARRATION_TOP
        max_visible_lines = available_height // line_height

        # If too many lines, show only the last ones (scroll effect)
        if len(lines) > max_visible_lines:
            lines = lines[-max_visible_lines:]

        # Calculate where to start drawing (grow upward from NARRATION_BOTTOM)
        total_height = len(lines) * line_height
        text_start_y = NARRATION_BOTTOM - total_height

        # Semi-transparent background box
        box_width = NARRATION_MAX_WIDTH + 40
        box_x = (SCREEN_WIDTH - box_width) // 2
        box_rect = pygame.Rect(
            box_x,
            text_start_y - 10,
            box_width,
            total_height + 20,
        )
        box_surface = pygame.Surface((box_rect.width, box_rect.height), pygame.SRCALPHA)
        box_surface.fill(COLOR_TEXT_BOX_BG)
        self.screen.blit(box_surface, box_rect)

        # Render each line centered
        for i, line in enumerate(lines):
            y = text_start_y + i * line_height
            self._draw_text_centered(
                line, self._font_narration, COLOR_TEXT_NARRATION, y
            )

    def _draw_text_centered(
        self,
        text: str,
        font: pygame.font.Font,
        color: tuple,
        y: int,
    ):
        """Draw text centered horizontally with a subtle shadow."""
        # Shadow
        shadow_surf = font.render(text, True, COLOR_TEXT_SHADOW)
        shadow_rect = shadow_surf.get_rect(center=(SCREEN_WIDTH // 2 + 1, y + 1))
        self.screen.blit(shadow_surf, shadow_rect)

        # Main text
        text_surf = font.render(text, True, color)
        text_rect = text_surf.get_rect(center=(SCREEN_WIDTH // 2, y))
        self.screen.blit(text_surf, text_rect)

    def _wrap_text(
        self, text: str, font: pygame.font.Font, max_width: int
    ) -> list[str]:
        """
        Word-wrap text to fit within max_width pixels.

        Returns a list of lines that each fit within the width.
        """
        words = text.split()
        lines = []
        current_line = ""

        for word in words:
            test_line = f"{current_line} {word}".strip()
            if font.size(test_line)[0] <= max_width:
                current_line = test_line
            else:
                if current_line:
                    lines.append(current_line)
                current_line = word

        if current_line:
            lines.append(current_line)

        return lines if lines else [""]

    def _draw_pause_overlay(self):
        """Draw the pause menu overlay on top of the game."""
        # Semi-transparent dark overlay
        overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 180))
        self.screen.blit(overlay, (0, 0))

        # Title
        title = self._font_pause_title.render("PAUSED", True, (240, 210, 120))
        title_rect = title.get_rect(center=(SCREEN_WIDTH // 2, 180))
        self.screen.blit(title, title_rect)

        # Buttons
        mouse_pos = pygame.mouse.get_pos()

        for rect, label in [
            (self._pause_resume_rect, "Resume"),
            (self._pause_save_rect, "Save Game"),
            (self._pause_quit_rect, "Quit"),
        ]:
            hovered = rect.collidepoint(mouse_pos)
            bg = (130, 95, 40) if hovered else (80, 60, 30)
            pygame.draw.rect(self.screen, bg, rect, border_radius=6)
            pygame.draw.rect(self.screen, (100, 80, 50), rect, 1, border_radius=6)

            btn_text = self._font_pause_btn.render(label, True, (240, 230, 210))
            btn_rect = btn_text.get_rect(center=rect.center)
            self.screen.blit(btn_text, btn_rect)

        # "Game saved!" confirmation message
        if self._pause_saved_msg:
            saved_surf = self._font_status.render(self._pause_saved_msg, True, (100, 220, 100))
            saved_rect = saved_surf.get_rect(center=(SCREEN_WIDTH // 2, 420))
            self.screen.blit(saved_surf, saved_rect)

        # Hint at bottom
        hint = self._font_status.render("Press ESC to resume", True, (120, 110, 90))
        hint_rect = hint.get_rect(center=(SCREEN_WIDTH // 2, 470))
        self.screen.blit(hint, hint_rect)
