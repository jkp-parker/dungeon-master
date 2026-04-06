# mouth.py — Animated hooded figure with mouth for the AI Dungeon Master
#
# Draws a mysterious hooded figure (like a DM behind a screen) where only
# the lower face is visible — nose and mouth in shadow. The mouth opens
# and closes driven by TTS audio amplitude.
#
# States:
#   IDLE      — gentle breathing, mouth barely moves
#   LISTENING — subtle glow around hood, mouth slightly open
#   SPEAKING  — mouth driven by audio amplitude
#
# To replace with custom art:
#   Place 5 PNGs in display/assets/mouth/ named:
#   closed.png, slight.png, half.png, open.png, wide.png
#   (approx 300x350px with transparency, auto-detected on launch)

import math
import os
import logging
import pygame

from config import BASE_DIR

logger = logging.getLogger(__name__)

# Amplitude-to-mouth-frame mapping
FRAME_THRESHOLDS = [
    (0.0, 0.2, "CLOSED"),
    (0.2, 0.4, "SLIGHT"),
    (0.4, 0.6, "HALF"),
    (0.6, 0.8, "OPEN"),
    (0.8, 1.0, "WIDE"),
]
FRAME_NAMES = ["CLOSED", "SLIGHT", "HALF", "OPEN", "WIDE"]

# ── Colors ───────────────────────────────────────────────────────────
COLOR_HOOD_DARK = (15, 12, 10)          # Darkest part of hood
COLOR_HOOD = (30, 25, 20)               # Main hood fabric
COLOR_HOOD_EDGE = (55, 48, 38)          # Hood edge highlights
COLOR_HOOD_STITCH = (70, 60, 48)        # Hood outline strokes
COLOR_FACE_SHADOW = (6, 4, 3)           # Deep shadow inside hood
COLOR_SKIN = (195, 168, 140)            # Visible skin (nose, chin)
COLOR_SKIN_SHADOW = (140, 115, 90)      # Shaded skin areas
COLOR_NOSE_SHADOW = (160, 135, 110)     # Nose bridge shadow
COLOR_LIP_TOP = (165, 125, 115)         # Upper lip
COLOR_LIP_BOTTOM = (180, 140, 125)      # Lower lip (slightly lighter)
COLOR_MOUTH_INSIDE = (40, 15, 15)       # Dark mouth interior
COLOR_CHIN_LINE = (170, 145, 120)       # Chin crease
COLOR_GLOW_LISTEN = (50, 160, 240)      # Blue glow when listening
COLOR_GLOW_SPEAK = (200, 160, 80, 30)   # Warm subtle glow when speaking
COLOR_SHOULDER = (25, 22, 18)           # Shoulders/cloak


class MouthAnimator:
    """
    Animated hooded DM figure with amplitude-driven mouth.
    """

    def __init__(self):
        self.state = "idle"
        self.amplitude = 0.0
        self._current_openness = 0.0
        self._target_openness = 0.0
        self._idle_timer = 0.0
        self._idle_speed = 0.8
        self._listen_timer = 0.0
        self._listen_pulse_speed = 2.0
        self._glow_intensity = 0.0
        self.current_speaker = ""

        # Sprite override
        self.use_sprites = False
        self._sprites: dict[str, pygame.Surface] = {}
        self._try_load_sprites()

    def _try_load_sprites(self):
        """Load sprite PNGs from display/assets/mouth/ if all 5 exist."""
        sprite_dir = os.path.join(BASE_DIR, "display", "assets", "mouth")
        sprite_files = {
            "CLOSED": "closed.png", "SLIGHT": "slight.png",
            "HALF": "half.png", "OPEN": "open.png", "WIDE": "wide.png",
        }
        loaded = 0
        for frame_name, filename in sprite_files.items():
            filepath = os.path.join(sprite_dir, filename)
            if os.path.exists(filepath):
                try:
                    self._sprites[frame_name] = pygame.image.load(filepath).convert_alpha()
                    loaded += 1
                except pygame.error as e:
                    logger.warning("Failed to load sprite %s: %s", filepath, e)
        if loaded == len(sprite_files):
            self.use_sprites = True
            logger.info("Loaded %d mouth sprite frames.", loaded)
        elif loaded > 0:
            logger.warning("Found %d of %d sprites. Using placeholder.", loaded, len(sprite_files))

    def set_state(self, state: str):
        if state != self.state:
            self.state = state

    def set_amplitude(self, amplitude: float):
        self.amplitude = max(0.0, min(1.0, amplitude))

    def update(self, dt: float):
        if self.state == "idle":
            self._idle_timer += dt * self._idle_speed
            breath = (math.sin(self._idle_timer) + 1.0) / 2.0
            self._target_openness = breath * 0.12
            self._glow_intensity = 0.15 + breath * 0.1
        elif self.state == "listening":
            self._listen_timer += dt * self._listen_pulse_speed
            pulse = (math.sin(self._listen_timer) + 1.0) / 2.0
            self._target_openness = 0.15 + pulse * 0.1
            self._glow_intensity = 0.4 + pulse * 0.5
        elif self.state == "speaking":
            self._target_openness = self.amplitude
            self._glow_intensity = 0.3 + self.amplitude * 0.4

        # Smooth interpolation
        speed = 12.0
        self._current_openness += (self._target_openness - self._current_openness) * speed * dt
        self._current_openness = max(0.0, min(1.0, self._current_openness))

    def get_current_frame(self) -> str:
        for low, high, name in FRAME_THRESHOLDS:
            if low <= self._current_openness < high:
                return name
        return "WIDE"

    def draw(self, screen: pygame.Surface, center_x: int, center_y: int):
        frame = self.get_current_frame()
        if self.use_sprites and frame in self._sprites:
            sprite = self._sprites[frame]
            rect = sprite.get_rect(center=(center_x, center_y))
            screen.blit(sprite, rect)
        else:
            self._draw_hooded_figure(screen, center_x, center_y)

    def _draw_hooded_figure(self, screen: pygame.Surface, cx: int, cy: int):
        """
        Draw a hooded figure with an animated mouth.

        The figure has:
        - Dark cloak/shoulders at the bottom
        - A pointed hood framing the face
        - Deep shadow where the eyes would be
        - Visible nose, mouth, and chin in the lower opening
        - Mouth that opens based on self._current_openness
        """
        openness = self._current_openness
        glow = self._glow_intensity

        # ── Subtle glow behind the figure ────────────────────────────
        if self.state == "listening":
            glow_color = COLOR_GLOW_LISTEN
            glow_alpha = int(glow * 50)
        elif self.state == "speaking":
            glow_color = (200, 160, 80)
            glow_alpha = int(glow * 25)
        else:
            glow_color = (80, 60, 40)
            glow_alpha = int(glow * 15)

        glow_surf = pygame.Surface((320, 380), pygame.SRCALPHA)
        pygame.draw.ellipse(glow_surf, (*glow_color, glow_alpha), (0, 0, 320, 380))
        screen.blit(glow_surf, (cx - 160, cy - 190))

        # ── Shoulders / cloak ────────────────────────────────────────
        shoulder_points = [
            (cx - 160, cy + 160),   # far left
            (cx - 100, cy + 60),    # left shoulder
            (cx - 40, cy + 30),     # left neck
            (cx + 40, cy + 30),     # right neck
            (cx + 100, cy + 60),    # right shoulder
            (cx + 160, cy + 160),   # far right
        ]
        pygame.draw.polygon(screen, COLOR_SHOULDER, shoulder_points)

        # ── Hood shape ───────────────────────────────────────────────
        # The hood is a pointed shape, wide at the bottom, pointed at top
        hood_points = [
            (cx, cy - 175),          # hood tip (pointed top)
            (cx - 30, cy - 165),     # left of peak
            (cx - 80, cy - 130),     # left upper curve
            (cx - 110, cy - 70),     # left mid
            (cx - 115, cy - 10),     # left lower
            (cx - 105, cy + 30),     # left jaw level
            (cx - 80, cy + 55),      # left bottom
            (cx + 80, cy + 55),      # right bottom
            (cx + 105, cy + 30),     # right jaw level
            (cx + 115, cy - 10),     # right lower
            (cx + 110, cy - 70),     # right mid
            (cx + 80, cy - 130),     # right upper curve
            (cx + 30, cy - 165),     # right of peak
        ]
        pygame.draw.polygon(screen, COLOR_HOOD, hood_points)

        # Hood edge highlights (inner edge, slightly lighter)
        inner_hood = [
            (cx, cy - 160),
            (cx - 25, cy - 150),
            (cx - 70, cy - 120),
            (cx - 95, cy - 60),
            (cx - 100, cy - 5),
            (cx - 90, cy + 25),
            (cx - 70, cy + 45),
            (cx + 70, cy + 45),
            (cx + 90, cy + 25),
            (cx + 100, cy - 5),
            (cx + 95, cy - 60),
            (cx + 70, cy - 120),
            (cx + 25, cy - 150),
        ]
        pygame.draw.polygon(screen, COLOR_HOOD_EDGE, inner_hood)

        # ── Deep shadow inside hood (the darkness) ───────────────────
        shadow_points = [
            (cx, cy - 145),
            (cx - 20, cy - 137),
            (cx - 60, cy - 110),
            (cx - 82, cy - 50),
            (cx - 85, cy - 5),
            (cx - 78, cy + 20),
            (cx - 60, cy + 38),
            (cx + 60, cy + 38),
            (cx + 78, cy + 20),
            (cx + 85, cy - 5),
            (cx + 82, cy - 50),
            (cx + 60, cy - 110),
            (cx + 20, cy - 137),
        ]
        pygame.draw.polygon(screen, COLOR_FACE_SHADOW, shadow_points)

        # ── Hood outline strokes (sketchy pen look) ──────────────────
        pygame.draw.lines(screen, COLOR_HOOD_STITCH, False, hood_points, 2)
        pygame.draw.lines(screen, (40, 35, 28), False, inner_hood, 1)

        # ── Visible lower face (nose, mouth, chin) ───────────────────
        # The face skin is only visible in the lower part of the hood opening
        face_y = cy + 2  # Vertical center of the visible face area

        # Skin area — a curved region for nose/mouth/chin
        skin_points = [
            (cx - 45, face_y - 35),   # left cheek upper
            (cx - 50, face_y - 10),   # left cheek
            (cx - 45, face_y + 15),   # left jaw
            (cx - 30, face_y + 30),   # left chin
            (cx, face_y + 35),        # chin center
            (cx + 30, face_y + 30),   # right chin
            (cx + 45, face_y + 15),   # right jaw
            (cx + 50, face_y - 10),   # right cheek
            (cx + 45, face_y - 35),   # right cheek upper
        ]
        pygame.draw.polygon(screen, COLOR_SKIN, skin_points)

        # Skin shadow on sides of face
        left_shadow = [
            (cx - 45, face_y - 35),
            (cx - 50, face_y - 10),
            (cx - 45, face_y + 15),
            (cx - 35, face_y + 10),
            (cx - 38, face_y - 10),
            (cx - 38, face_y - 30),
        ]
        pygame.draw.polygon(screen, COLOR_SKIN_SHADOW, left_shadow)
        right_shadow = [
            (cx + 45, face_y - 35),
            (cx + 50, face_y - 10),
            (cx + 45, face_y + 15),
            (cx + 35, face_y + 10),
            (cx + 38, face_y - 10),
            (cx + 38, face_y - 30),
        ]
        pygame.draw.polygon(screen, COLOR_SKIN_SHADOW, right_shadow)

        # ── Nose ─────────────────────────────────────────────────────
        nose_y = face_y - 18
        # Nose bridge/tip as simple lines
        pygame.draw.line(screen, COLOR_NOSE_SHADOW, (cx, nose_y - 8), (cx - 3, nose_y + 5), 2)
        pygame.draw.line(screen, COLOR_NOSE_SHADOW, (cx - 3, nose_y + 5), (cx - 8, nose_y + 8), 1)
        pygame.draw.line(screen, COLOR_NOSE_SHADOW, (cx - 3, nose_y + 5), (cx + 5, nose_y + 8), 1)

        # ── Mouth ────────────────────────────────────────────────────
        mouth_y = face_y + 5
        mouth_w = 35  # Half-width of mouth

        # Mouth opening height based on amplitude
        open_h = int(2 + openness * 18)  # 2px closed, up to 20px wide open

        if open_h <= 3:
            # Closed mouth — just a line with slight curve
            pygame.draw.arc(
                screen, COLOR_LIP_TOP,
                (cx - mouth_w, mouth_y - 3, mouth_w * 2, 8),
                3.3, 6.1, 2  # slight frown/neutral arc
            )
        else:
            # Open mouth — dark interior with lips around it
            mouth_rect = pygame.Rect(
                cx - mouth_w, mouth_y - open_h // 2,
                mouth_w * 2, open_h,
            )

            # Dark mouth interior
            pygame.draw.ellipse(screen, COLOR_MOUTH_INSIDE, mouth_rect)

            # Upper lip
            lip_points_top = [
                (cx - mouth_w - 2, mouth_y - open_h // 2 + 2),
                (cx - 12, mouth_y - open_h // 2 - 1),
                (cx, mouth_y - open_h // 2 - 3),  # Cupid's bow
                (cx + 12, mouth_y - open_h // 2 - 1),
                (cx + mouth_w + 2, mouth_y - open_h // 2 + 2),
            ]
            pygame.draw.lines(screen, COLOR_LIP_TOP, False, lip_points_top, 2)

            # Lower lip
            lip_points_bot = [
                (cx - mouth_w, mouth_y + open_h // 2 - 1),
                (cx - 15, mouth_y + open_h // 2 + 2),
                (cx, mouth_y + open_h // 2 + 3),
                (cx + 15, mouth_y + open_h // 2 + 2),
                (cx + mouth_w, mouth_y + open_h // 2 - 1),
            ]
            pygame.draw.lines(screen, COLOR_LIP_BOTTOM, False, lip_points_bot, 2)

        # ── Chin crease ──────────────────────────────────────────────
        chin_y = face_y + 22
        pygame.draw.arc(
            screen, COLOR_CHIN_LINE,
            (cx - 15, chin_y, 30, 10),
            3.4, 6.0, 1,
        )

        # ── Listening glow ring ──────────────────────────────────────
        if self.state == "listening":
            pulse_alpha = int(self._glow_intensity * 160)
            ring_surf = pygame.Surface((280, 400), pygame.SRCALPHA)
            pygame.draw.ellipse(
                ring_surf, (*COLOR_GLOW_LISTEN, pulse_alpha),
                (0, 0, 280, 400), 3,
            )
            screen.blit(ring_surf, (cx - 140, cy - 200))
