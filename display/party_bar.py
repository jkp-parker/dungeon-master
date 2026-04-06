# party_bar.py — Player stats bar at the bottom of the DM display
#
# This module renders the party status panel at the bottom 30% of the screen.
# It shows one card per player character with their name, race/class, HP bar,
# gold, and condition status. HP bars animate smoothly when values change.
#
# The party data is updated by llm.py after each LLM response via the shared
# party_state dict.
#
# Usage:
#   from display.party_bar import PartyBar
#   bar = PartyBar(campaign_party_config)
#   bar.update_party(party_data_from_llm)
#   bar.update(dt)
#   bar.draw(screen)

import logging
import pygame

from config import SCREEN_WIDTH, SCREEN_HEIGHT

logger = logging.getLogger(__name__)

# ── Layout constants ─────────────────────────────────────────────────
BAR_TOP = 420          # Y position where the party bar starts
BAR_HEIGHT = 180       # 600 - 420 = 180px for party bar
CARD_PADDING = 10      # Padding between cards and edges
CARD_CORNER_RADIUS = 8

# ── Colors ───────────────────────────────────────────────────────────
COLOR_BAR_BG = (20, 15, 10)          # Very dark panel background
COLOR_BAR_BORDER = (60, 45, 30)      # Dark wood-colored border
COLOR_CARD_BG = (35, 28, 20)         # Dark parchment card
COLOR_CARD_BORDER = (80, 60, 40)     # Card border
COLOR_TEXT_NAME = (240, 220, 180)    # Warm gold for names
COLOR_TEXT_INFO = (180, 165, 140)    # Muted text for race/class
COLOR_TEXT_HP = (220, 210, 190)      # HP numbers
COLOR_TEXT_GOLD = (255, 215, 0)      # Gold coin color
COLOR_CONDITION_NORMAL = (100, 180, 100)   # Green dot
COLOR_CONDITION_POISONED = (120, 200, 50)  # Sickly green
COLOR_CONDITION_BLESSED = (100, 160, 255)  # Blue glow
COLOR_CONDITION_STUNNED = (255, 200, 50)   # Yellow stars
COLOR_CONDITION_UNCONSCIOUS = (120, 120, 120)  # Grey

# HP bar colors by percentage
HP_GREEN = (0, 204, 68)       # 75-100%
HP_YELLOW = (255, 204, 0)     # 40-74%
HP_RED = (204, 34, 0)         # 1-39%
HP_DEAD = (80, 80, 80)        # 0% (unconscious)
HP_BAR_BG = (40, 35, 30)      # Background of HP bar

# Condition display config
CONDITION_COLORS = {
    "normal": COLOR_CONDITION_NORMAL,
    "poisoned": COLOR_CONDITION_POISONED,
    "blessed": COLOR_CONDITION_BLESSED,
    "stunned": COLOR_CONDITION_STUNNED,
    "unconscious": COLOR_CONDITION_UNCONSCIOUS,
}


class PlayerCard:
    """
    Data and animated display state for a single player character.

    Tracks the current and target HP for smooth animation, as well as
    all the display info for the card.
    """

    def __init__(self, data: dict):
        """
        Initialize a player card from campaign party config.

        Args:
            data: Dict with keys: name, race, class, max_hp, starting_gold,
                  special_ability
        """
        self.name = data["name"]
        self.race = data["race"]
        self.char_class = data["class"]
        self.max_hp = data["max_hp"]
        self.special_ability = data.get("special_ability", "")

        # Current display values (these animate toward targets)
        self.display_hp = float(data["max_hp"])
        self.target_hp = float(data["max_hp"])
        self.gold = data.get("starting_gold", 0)
        self.condition = "normal"

    def update_from_llm(self, data: dict):
        """
        Update this card from LLM party_update data.

        The HP animates smoothly, gold and condition update instantly.

        Args:
            data: Dict with keys: name, hp, max_hp, gold, condition
        """
        self.target_hp = float(data.get("hp", self.target_hp))
        self.max_hp = data.get("max_hp", self.max_hp)
        self.gold = data.get("gold", self.gold)
        self.condition = data.get("condition", "normal")

        # Auto-set unconscious if HP hits 0
        if self.target_hp <= 0:
            self.condition = "unconscious"

    def update(self, dt: float):
        """
        Animate the HP bar toward its target value.

        Args:
            dt: Delta time in seconds.
        """
        # Smoothly interpolate HP display toward target
        hp_speed = 30.0  # HP points per second animation speed
        if abs(self.display_hp - self.target_hp) > 0.5:
            if self.display_hp < self.target_hp:
                self.display_hp = min(
                    self.display_hp + hp_speed * dt, self.target_hp
                )
            else:
                self.display_hp = max(
                    self.display_hp - hp_speed * dt, self.target_hp
                )
        else:
            self.display_hp = self.target_hp

    def get_hp_color(self) -> tuple:
        """Get the HP bar color based on current percentage."""
        if self.max_hp <= 0:
            return HP_DEAD
        pct = self.display_hp / self.max_hp * 100
        if pct <= 0:
            return HP_DEAD
        elif pct < 40:
            return HP_RED
        elif pct < 75:
            return HP_YELLOW
        else:
            return HP_GREEN


class PartyBar:
    """
    Renders the party status bar at the bottom of the display.

    Shows one card per player character with name, race/class, HP bar,
    gold, and condition.
    """

    def __init__(self, party_config: list[dict]):
        """
        Initialize the party bar from campaign party config.

        Args:
            party_config: List of player character dicts from campaign.yaml.
        """
        self.cards: list[PlayerCard] = []
        for pc in party_config:
            self.cards.append(PlayerCard(pc))

        # Initialize fonts (pygame must be initialized first)
        self._font_name = None
        self._font_info = None
        self._font_hp = None
        self._font_gold = None
        self._fonts_loaded = False

    def _ensure_fonts(self):
        """Lazy-load fonts after pygame is initialized."""
        if self._fonts_loaded:
            return
        self._font_name = pygame.font.SysFont("arial", 18, bold=True)
        self._font_info = pygame.font.SysFont("arial", 13, italic=True)
        self._font_hp = pygame.font.SysFont("arial", 14)
        self._font_gold = pygame.font.SysFont("arial", 14, bold=True)
        self._fonts_loaded = True

    def update_party(self, party_data: dict | None):
        """
        Update all player cards from LLM party_update data.

        Args:
            party_data: Dict with "party" key containing list of player
                        stat dicts from the LLM response. Can be None if
                        the LLM didn't include a party update.
        """
        if not party_data or "party" not in party_data:
            return

        # Match LLM data to our cards by player name
        for player_data in party_data["party"]:
            name = player_data.get("name", "")
            for card in self.cards:
                if card.name.lower() == name.lower():
                    card.update_from_llm(player_data)
                    break

    def update(self, dt: float):
        """Update all card animations."""
        for card in self.cards:
            card.update(dt)

    def draw(self, screen: pygame.Surface):
        """
        Draw the complete party status bar.

        Args:
            screen: The pygame surface to draw on.
        """
        self._ensure_fonts()

        # ── Background panel ─────────────────────────────────────────
        bar_rect = pygame.Rect(0, BAR_TOP, SCREEN_WIDTH, BAR_HEIGHT)
        pygame.draw.rect(screen, COLOR_BAR_BG, bar_rect)
        pygame.draw.line(
            screen, COLOR_BAR_BORDER, (0, BAR_TOP), (SCREEN_WIDTH, BAR_TOP), 2
        )

        if not self.cards:
            return

        # ── Calculate card layout ────────────────────────────────────
        num_cards = len(self.cards)
        total_padding = CARD_PADDING * (num_cards + 1)
        card_width = (SCREEN_WIDTH - total_padding) // num_cards
        card_height = BAR_HEIGHT - CARD_PADDING * 2

        for i, card in enumerate(self.cards):
            card_x = CARD_PADDING + i * (card_width + CARD_PADDING)
            card_y = BAR_TOP + CARD_PADDING
            self._draw_card(screen, card, card_x, card_y, card_width, card_height)

    def _draw_card(
        self,
        screen: pygame.Surface,
        card: PlayerCard,
        x: int,
        y: int,
        w: int,
        h: int,
    ):
        """
        Draw a single player card.

        Args:
            screen: Surface to draw on.
            card: The PlayerCard to render.
            x, y: Top-left position of the card.
            w, h: Width and height of the card.
        """
        # Card background
        card_rect = pygame.Rect(x, y, w, h)
        pygame.draw.rect(screen, COLOR_CARD_BG, card_rect, border_radius=CARD_CORNER_RADIUS)
        pygame.draw.rect(
            screen, COLOR_CARD_BORDER, card_rect,
            width=1, border_radius=CARD_CORNER_RADIUS,
        )

        inner_x = x + 10
        inner_w = w - 20
        cy = y + 10  # Current Y position, moves down as we draw elements

        # ── Player name ──────────────────────────────────────────────
        name_surf = self._font_name.render(card.name, True, COLOR_TEXT_NAME)
        screen.blit(name_surf, (inner_x, cy))
        cy += 22

        # ── Race and class ───────────────────────────────────────────
        info_text = f"{card.race} {card.char_class}"
        info_surf = self._font_info.render(info_text, True, COLOR_TEXT_INFO)
        screen.blit(info_surf, (inner_x, cy))
        cy += 20

        # ── HP bar ───────────────────────────────────────────────────
        hp_bar_height = 16
        hp_bar_rect = pygame.Rect(inner_x, cy, inner_w, hp_bar_height)

        # Background
        pygame.draw.rect(screen, HP_BAR_BG, hp_bar_rect, border_radius=3)

        # Filled portion
        if card.max_hp > 0:
            fill_pct = max(0.0, card.display_hp / card.max_hp)
            fill_width = int(inner_w * fill_pct)
            if fill_width > 0:
                fill_rect = pygame.Rect(inner_x, cy, fill_width, hp_bar_height)
                pygame.draw.rect(
                    screen, card.get_hp_color(), fill_rect, border_radius=3
                )

        # HP text centered on the bar
        hp_text = f"{int(card.display_hp)}/{card.max_hp}"
        hp_surf = self._font_hp.render(hp_text, True, COLOR_TEXT_HP)
        hp_text_rect = hp_surf.get_rect(
            center=(inner_x + inner_w // 2, cy + hp_bar_height // 2)
        )
        screen.blit(hp_surf, hp_text_rect)
        cy += hp_bar_height + 8

        # ── Gold ─────────────────────────────────────────────────────
        # Draw a small coin circle then the gold amount
        coin_radius = 6
        pygame.draw.circle(
            screen, COLOR_TEXT_GOLD, (inner_x + coin_radius, cy + coin_radius), coin_radius
        )
        pygame.draw.circle(
            screen, (200, 170, 0), (inner_x + coin_radius, cy + coin_radius), coin_radius, 1
        )
        gold_surf = self._font_gold.render(
            str(card.gold), True, COLOR_TEXT_GOLD
        )
        screen.blit(gold_surf, (inner_x + coin_radius * 2 + 6, cy))
        cy += 22

        # ── Condition ────────────────────────────────────────────────
        condition = card.condition.lower()
        cond_color = CONDITION_COLORS.get(condition, COLOR_CONDITION_NORMAL)

        # Colored circle indicator
        pygame.draw.circle(screen, cond_color, (inner_x + 6, cy + 7), 5)

        # Condition label
        cond_surf = self._font_info.render(
            condition.capitalize(), True, cond_color
        )
        screen.blit(cond_surf, (inner_x + 16, cy))
