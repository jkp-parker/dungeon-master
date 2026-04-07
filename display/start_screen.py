# start_screen.py — Multi-screen start menu for the AI Dungeon Master
#
# Screen flow:
#   MAIN MENU — Campaign title, player list, Edit/Start buttons, saved games
#   PLAYER LIST — Shows all players with Edit buttons, Add/Remove
#   PLAYER EDITOR — Full screen editor for one player (name, race, class, ability)
#
# Usage:
#   from display.start_screen import StartScreen
#   result = StartScreen(config).run(screen)  # returns "start", "load", or "quit"

import logging
import yaml
import pygame

from config import SCREEN_WIDTH, SCREEN_HEIGHT, TARGET_FPS, CAMPAIGN_FILE

logger = logging.getLogger(__name__)

# ── Colors ───────────────────────────────────────────────────────────
BG = (18, 12, 8)
PANEL = (30, 24, 18)
PANEL_BORDER = (65, 50, 35)
GOLD = (240, 210, 120)
TEXT = (220, 210, 190)
TEXT_DIM = (140, 130, 110)
TEXT_BRIGHT = (255, 245, 230)
INPUT_BG = (20, 16, 12)
INPUT_BORDER = (65, 50, 35)
INPUT_ACTIVE = (200, 170, 80)
BTN_BG = (80, 60, 30)
BTN_HOVER = (110, 85, 40)
BTN_SUCCESS = (40, 90, 45)
BTN_SUCCESS_HOVER = (55, 120, 60)
BTN_DANGER = (130, 40, 35)
BTN_DANGER_HOVER = (170, 55, 45)
BTN_BLUE = (40, 55, 80)
BTN_BLUE_HOVER = (55, 75, 110)
HP_GREEN = (0, 180, 60)
GOLD_COLOR = (255, 215, 0)

# ── Dropdown options ─────────────────────────────────────────────────
RACE_OPTIONS = ["Human", "Elf", "Dwarf", "Halfling", "Gnome", "Half-Orc", "Dragonborn", "Tiefling"]
CLASS_OPTIONS = ["Warrior", "Mage", "Ranger", "Rogue", "Cleric", "Paladin", "Bard", "Druid"]


def draw_button(screen, rect, text, font, hovered=False, bg=BTN_BG, hover_bg=BTN_HOVER):
    """Draw a styled button and return its rect."""
    color = hover_bg if hovered else bg
    pygame.draw.rect(screen, color, rect, border_radius=6)
    pygame.draw.rect(screen, PANEL_BORDER, rect, 1, border_radius=6)
    surf = font.render(text, True, TEXT_BRIGHT)
    screen.blit(surf, surf.get_rect(center=rect.center))


def draw_centered_text(screen, text, font, color, y):
    """Draw text centered horizontally at the given y position."""
    surf = font.render(text, True, color)
    screen.blit(surf, surf.get_rect(center=(SCREEN_WIDTH // 2, y)))


class StartScreen:
    """
    Multi-screen start menu.

    Screens:
    - "main": Campaign title, player summary, buttons
    - "players": Player list with edit/add/remove
    - "edit": Full editor for a single player
    """

    def __init__(self, campaign_config: dict):
        self.config = campaign_config
        self.campaign = campaign_config.get("campaign", {})
        self.party = list(campaign_config.get("party", []))
        self.selected_save = None

        # Load saved games
        from core.save_manager import list_saves
        self.saves = list_saves()

        # Current screen
        self._screen_name = "main"
        self._editing_index = 0  # Which player we're editing

        # Fonts
        self._f_title = pygame.font.SysFont("georgia", 38, bold=True)
        self._f_subtitle = pygame.font.SysFont("georgia", 18, italic=True)
        self._f_heading = pygame.font.SysFont("georgia", 22, bold=True)
        self._f_normal = pygame.font.SysFont("arial", 16)
        self._f_small = pygame.font.SysFont("arial", 13)
        self._f_button = pygame.font.SysFont("georgia", 18, bold=True)
        self._f_big_button = pygame.font.SysFont("georgia", 22, bold=True)

        # Editor state
        self._edit_fields = {}        # field_name -> current value string
        self._active_field = None     # Which field is being typed in
        self._dropdown_open = None    # Which dropdown is open ("race" or "class")
        self._cursor_timer = 0.0

    def run(self, screen: pygame.Surface) -> str:
        """Run the start screen. Returns 'start', 'load', or 'quit'."""
        clock = pygame.time.Clock()

        while True:
            dt = clock.tick(TARGET_FPS) / 1000.0
            self._cursor_timer += dt

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return "quit"

                result = self._handle_event(event)
                if result:
                    return result

            self._draw(screen)
            pygame.display.flip()

    def _handle_event(self, event) -> str | None:
        """Route events to the current screen handler. Returns action or None."""
        if self._screen_name == "main":
            return self._handle_main(event)
        elif self._screen_name == "players":
            return self._handle_players(event)
        elif self._screen_name == "edit":
            return self._handle_edit(event)
        return None

    # ═══════════════════════════════════════════════════════════════════
    # MAIN MENU
    # ═══════════════════════════════════════════════════════════════════

    def _handle_main(self, event) -> str | None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            return "quit"

        if event.type == pygame.MOUSEBUTTONDOWN:
            mx, my = event.pos

            # Start Adventure button
            if self._btn_rect("start").collidepoint(mx, my):
                self._save_to_yaml()
                return "start"

            # Exit button
            if self._btn_rect("exit").collidepoint(mx, my):
                return "quit"

            # Edit Players button
            if self._btn_rect("players").collidepoint(mx, my):
                self._screen_name = "players"

            # Saved game buttons
            for i, save in enumerate(self.saves[:3]):
                rect = pygame.Rect(SCREEN_WIDTH // 2 - 220, 370 + i * 45, 440, 38)
                if rect.collidepoint(mx, my):
                    self.selected_save = save["filename"]
                    self._save_to_yaml()
                    return "load"

        return None

    def _draw_main(self, screen):
        """Draw the main menu screen."""
        screen.fill(BG)

        # Title
        name = self.campaign.get("name", "AI Dungeon Master")
        draw_centered_text(screen, name, self._f_title, GOLD, 50)

        setting = self.campaign.get("setting", "fantasy")
        tone = self.campaign.get("tone", "adventurous")
        draw_centered_text(screen, f"A {tone} {setting} adventure", self._f_subtitle, TEXT_DIM, 90)

        # Divider
        pygame.draw.line(screen, PANEL_BORDER, (60, 120), (SCREEN_WIDTH - 60, 120), 1)

        # Party summary panel
        panel_rect = pygame.Rect(60, 140, SCREEN_WIDTH - 120, 160)
        pygame.draw.rect(screen, PANEL, panel_rect, border_radius=8)
        pygame.draw.rect(screen, PANEL_BORDER, panel_rect, 1, border_radius=8)

        # "Your Party" heading
        heading = self._f_heading.render("Your Party", True, GOLD)
        screen.blit(heading, (80, 148))

        # Player summary lines
        for i, pc in enumerate(self.party[:4]):
            y = 178 + i * 28
            name_str = pc.get("name", "Unnamed")
            race = pc.get("race", "?")
            cls = pc.get("class", "?")
            hp = pc.get("max_hp", 100)
            line = f"{name_str}  —  {race} {cls}  (HP: {hp})"
            surf = self._f_normal.render(line, True, TEXT)
            screen.blit(surf, (90, y))

        if len(self.party) > 4:
            more = self._f_small.render(f"...and {len(self.party) - 4} more", True, TEXT_DIM)
            screen.blit(more, (90, 178 + 4 * 28))

        # Edit Players button (right side of panel)
        edit_rect = self._btn_rect("players")
        mouse = pygame.mouse.get_pos()
        draw_button(screen, edit_rect, "Edit Players", self._f_button, edit_rect.collidepoint(mouse))

        # Start Adventure button
        start_rect = self._btn_rect("start")
        draw_button(screen, start_rect, "Start Adventure", self._f_big_button,
                     start_rect.collidepoint(mouse), BTN_SUCCESS, BTN_SUCCESS_HOVER)

        # Exit button
        exit_rect = self._btn_rect("exit")
        draw_button(screen, exit_rect, "Exit", self._f_button,
                     exit_rect.collidepoint(mouse), BTN_DANGER, BTN_DANGER_HOVER)

        # Saved games
        if self.saves:
            draw_centered_text(screen, "Saved Adventures", self._f_heading, TEXT, 348)

            for i, save in enumerate(self.saves[:3]):
                rect = pygame.Rect(SCREEN_WIDTH // 2 - 220, 370 + i * 45, 440, 38)
                hovered = rect.collidepoint(mouse)
                draw_button(screen, rect, "", self._f_small, hovered, BTN_BLUE, BTN_BLUE_HOVER)

                # Summary text
                summary = save["summary"][:55]
                surf = self._f_small.render(summary, True, TEXT)
                screen.blit(surf, (rect.x + 12, rect.y + 4))

                # Timestamp
                ts = save["timestamp"][:16].replace("T", " ") if save["timestamp"] else ""
                ts_surf = self._f_small.render(ts, True, TEXT_DIM)
                screen.blit(ts_surf, (rect.x + 12, rect.y + 20))

    def _btn_rect(self, name):
        """Get the rect for a named button."""
        if name == "start":
            return pygame.Rect(SCREEN_WIDTH // 2 - 130, SCREEN_HEIGHT - 75, 260, 55)
        elif name == "players":
            return pygame.Rect(SCREEN_WIDTH - 230, 148, 140, 35)
        elif name == "back":
            return pygame.Rect(30, 15, 80, 32)
        elif name == "add":
            return pygame.Rect(SCREEN_WIDTH // 2 - 80, SCREEN_HEIGHT - 130, 160, 36)
        elif name == "save_player":
            return pygame.Rect(SCREEN_WIDTH // 2 - 100, SCREEN_HEIGHT - 75, 200, 45)
        elif name == "exit":
            return pygame.Rect(30, SCREEN_HEIGHT - 60, 100, 40)
        return pygame.Rect(0, 0, 0, 0)

    # ═══════════════════════════════════════════════════════════════════
    # PLAYER LIST SCREEN
    # ═══════════════════════════════════════════════════════════════════

    def _handle_players(self, event) -> str | None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self._screen_name = "main"
            return None

        if event.type == pygame.MOUSEBUTTONDOWN:
            mx, my = event.pos

            # Back button
            if self._btn_rect("back").collidepoint(mx, my):
                self._screen_name = "main"
                return None

            # Add player
            if self._btn_rect("add").collidepoint(mx, my):
                self.party.append({
                    "name": "", "race": "Human", "class": "Warrior",
                    "player_age": 10, "special_ability": "",
                    "max_hp": 100, "starting_gold": 10,
                })
                return None

            # Player card clicks
            for i in range(len(self.party)):
                card_y = 80 + i * 70
                card_rect = pygame.Rect(60, card_y, SCREEN_WIDTH - 120, 60)

                # Edit button
                edit_btn = pygame.Rect(card_rect.right - 160, card_y + 15, 70, 30)
                if edit_btn.collidepoint(mx, my):
                    self._editing_index = i
                    self._open_editor(i)
                    return None

                # Remove button
                if len(self.party) > 1:
                    rem_btn = pygame.Rect(card_rect.right - 75, card_y + 15, 60, 30)
                    if rem_btn.collidepoint(mx, my):
                        self.party.pop(i)
                        return None

        return None

    def _draw_players(self, screen):
        """Draw the player list screen."""
        screen.fill(BG)
        mouse = pygame.mouse.get_pos()

        # Back button
        back_rect = self._btn_rect("back")
        draw_button(screen, back_rect, "Back", self._f_small, back_rect.collidepoint(mouse))

        draw_centered_text(screen, "Players", self._f_title, GOLD, 30)
        pygame.draw.line(screen, PANEL_BORDER, (60, 65), (SCREEN_WIDTH - 60, 65), 1)

        # Player cards
        for i, pc in enumerate(self.party):
            card_y = 80 + i * 70
            card_rect = pygame.Rect(60, card_y, SCREEN_WIDTH - 120, 60)
            pygame.draw.rect(screen, PANEL, card_rect, border_radius=8)
            pygame.draw.rect(screen, PANEL_BORDER, card_rect, 1, border_radius=8)

            # Player info
            name = pc.get("name", "Unnamed") or "Unnamed"
            race = pc.get("race", "?")
            cls = pc.get("class", "?")
            hp = pc.get("max_hp", 100)
            gold = pc.get("starting_gold", 10)

            name_surf = self._f_heading.render(name, True, GOLD)
            screen.blit(name_surf, (80, card_y + 5))

            info_str = f"{race} {cls}   HP: {hp}   Gold: {gold}"
            info_surf = self._f_small.render(info_str, True, TEXT_DIM)
            screen.blit(info_surf, (80, card_y + 32))

            ability = pc.get("special_ability", "")
            if ability:
                ab_surf = self._f_small.render(ability[:40], True, TEXT_DIM)
                screen.blit(ab_surf, (300, card_y + 32))

            # Edit button
            edit_btn = pygame.Rect(card_rect.right - 160, card_y + 15, 70, 30)
            draw_button(screen, edit_btn, "Edit", self._f_small, edit_btn.collidepoint(mouse))

            # Remove button
            if len(self.party) > 1:
                rem_btn = pygame.Rect(card_rect.right - 75, card_y + 15, 60, 30)
                draw_button(screen, rem_btn, "Remove", self._f_small,
                            rem_btn.collidepoint(mouse), BTN_DANGER, BTN_DANGER_HOVER)

        # Add player button
        add_rect = self._btn_rect("add")
        draw_button(screen, add_rect, "+ Add Player", self._f_button,
                     add_rect.collidepoint(mouse), BTN_SUCCESS, BTN_SUCCESS_HOVER)

    # ═══════════════════════════════════════════════════════════════════
    # PLAYER EDITOR SCREEN
    # ═══════════════════════════════════════════════════════════════════

    def _open_editor(self, index):
        """Open the editor for a player."""
        self._screen_name = "edit"
        self._editing_index = index
        pc = self.party[index]
        self._edit_fields = {
            "name": str(pc.get("name", "")),
            "race": str(pc.get("race", "Human")),
            "class": str(pc.get("class", "Warrior")),
            "ability": str(pc.get("special_ability", "")),
        }
        self._active_field = None
        self._dropdown_open = None

    def _handle_edit(self, event) -> str | None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self._save_editor()
                self._screen_name = "players"
                return None

            # Typing into active field
            if self._active_field and self._dropdown_open is None:
                if event.key == pygame.K_BACKSPACE:
                    self._edit_fields[self._active_field] = self._edit_fields[self._active_field][:-1]
                elif event.key in (pygame.K_TAB, pygame.K_RETURN):
                    self._active_field = None
                elif event.unicode and event.unicode.isprintable():
                    max_len = 50 if self._active_field == "ability" else 20
                    if len(self._edit_fields[self._active_field]) < max_len:
                        self._edit_fields[self._active_field] += event.unicode

        if event.type == pygame.MOUSEBUTTONDOWN:
            mx, my = event.pos

            # Close dropdown if clicking elsewhere
            if self._dropdown_open:
                # Check if clicking an option
                options = RACE_OPTIONS if self._dropdown_open == "race" else CLASS_OPTIONS
                dd_rect = self._get_field_rect(self._dropdown_open)
                for j, opt in enumerate(options):
                    opt_rect = pygame.Rect(dd_rect.x, dd_rect.bottom + 2 + j * 30, dd_rect.width, 30)
                    if opt_rect.collidepoint(mx, my):
                        self._edit_fields[self._dropdown_open] = opt
                        self._dropdown_open = None
                        return None
                self._dropdown_open = None
                return None

            # Back button
            if self._btn_rect("back").collidepoint(mx, my):
                self._save_editor()
                self._screen_name = "players"
                return None

            # Save button
            if self._btn_rect("save_player").collidepoint(mx, my):
                self._save_editor()
                self._screen_name = "players"
                return None

            # Field clicks
            self._active_field = None
            for field_name in ["name", "ability"]:
                rect = self._get_field_rect(field_name)
                if rect.collidepoint(mx, my):
                    self._active_field = field_name

            # Dropdown clicks
            for field_name in ["race", "class"]:
                rect = self._get_field_rect(field_name)
                if rect.collidepoint(mx, my):
                    self._dropdown_open = field_name
                    self._active_field = None

        return None

    def _save_editor(self):
        """Save editor fields back to the party data."""
        pc = self.party[self._editing_index]
        pc["name"] = self._edit_fields.get("name", "") or "Unnamed"
        pc["race"] = self._edit_fields.get("race", "Human")
        pc["class"] = self._edit_fields.get("class", "Warrior")
        pc["special_ability"] = self._edit_fields.get("ability", "")

    def _get_field_rect(self, name):
        """Get the rect for an editor field."""
        x = 120
        w = SCREEN_WIDTH - 240
        if name == "name":
            return pygame.Rect(x, 140, w, 40)
        elif name == "race":
            return pygame.Rect(x, 230, w // 2 - 10, 40)
        elif name == "class":
            return pygame.Rect(x + w // 2 + 10, 230, w // 2 - 10, 40)
        elif name == "ability":
            return pygame.Rect(x, 320, w, 40)
        return pygame.Rect(0, 0, 0, 0)

    def _draw_edit(self, screen):
        """Draw the player editor screen."""
        screen.fill(BG)
        mouse = pygame.mouse.get_pos()

        # Back button
        back_rect = self._btn_rect("back")
        draw_button(screen, back_rect, "Back", self._f_small, back_rect.collidepoint(mouse))

        pc_name = self._edit_fields.get("name", "") or "New Player"
        draw_centered_text(screen, f"Edit Player: {pc_name}", self._f_title, GOLD, 35)
        pygame.draw.line(screen, PANEL_BORDER, (60, 75), (SCREEN_WIDTH - 60, 75), 1)

        # Field: Name
        self._draw_field(screen, "name", "Character Name", is_text=True)

        # Field: Race (dropdown)
        self._draw_field(screen, "race", "Race", is_dropdown=True, options=RACE_OPTIONS)

        # Field: Class (dropdown)
        self._draw_field(screen, "class", "Class", is_dropdown=True, options=CLASS_OPTIONS)

        # Field: Special Ability
        self._draw_field(screen, "ability", "Special Ability", is_text=True)

        # Player stats (non-editable summary)
        pc = self.party[self._editing_index]
        stats_y = 400
        pygame.draw.line(screen, PANEL_BORDER, (120, stats_y - 10), (SCREEN_WIDTH - 120, stats_y - 10), 1)
        hp = pc.get("max_hp", 100)
        gold = pc.get("starting_gold", 10)
        age = pc.get("player_age", 10)
        stats_text = f"HP: {hp}    Gold: {gold}    Player Age: {age}"
        surf = self._f_normal.render(stats_text, True, TEXT_DIM)
        screen.blit(surf, (120, stats_y))

        # Save button
        save_rect = self._btn_rect("save_player")
        draw_button(screen, save_rect, "Done", self._f_big_button,
                     save_rect.collidepoint(mouse), BTN_SUCCESS, BTN_SUCCESS_HOVER)

        # Draw dropdown menus ON TOP of everything
        if self._dropdown_open:
            self._draw_dropdown_menu(screen, self._dropdown_open,
                                     RACE_OPTIONS if self._dropdown_open == "race" else CLASS_OPTIONS)

    def _draw_field(self, screen, name, label, is_text=False, is_dropdown=False, options=None):
        """Draw an editor field with label."""
        rect = self._get_field_rect(name)
        value = self._edit_fields.get(name, "")

        # Label
        label_surf = self._f_small.render(label, True, TEXT_DIM)
        screen.blit(label_surf, (rect.x, rect.y - 20))

        # Box
        pygame.draw.rect(screen, INPUT_BG, rect, border_radius=4)
        active = (self._active_field == name) or (self._dropdown_open == name)
        border = INPUT_ACTIVE if active else INPUT_BORDER
        pygame.draw.rect(screen, border, rect, 1, border_radius=4)

        # Value text
        val_surf = self._f_normal.render(value, True, TEXT)
        screen.blit(val_surf, (rect.x + 12, rect.y + (rect.height - val_surf.get_height()) // 2))

        # Cursor for text fields
        if is_text and self._active_field == name and int(self._cursor_timer * 2) % 2 == 0:
            cx = rect.x + 12 + val_surf.get_width()
            cy = rect.y + 8
            pygame.draw.line(screen, TEXT, (cx, cy), (cx, cy + 24), 1)

        # Arrow for dropdowns
        if is_dropdown:
            ax = rect.right - 20
            ay = rect.centery
            pygame.draw.polygon(screen, TEXT_DIM, [(ax - 5, ay - 3), (ax + 5, ay - 3), (ax, ay + 4)])

    def _draw_dropdown_menu(self, screen, field_name, options):
        """Draw an open dropdown menu on top of everything."""
        rect = self._get_field_rect(field_name)
        current = self._edit_fields.get(field_name, "")
        mouse = pygame.mouse.get_pos()

        menu_y = rect.bottom + 2
        opt_h = 30
        menu_h = len(options) * opt_h
        menu_rect = pygame.Rect(rect.x, menu_y, rect.width, menu_h)

        pygame.draw.rect(screen, (25, 20, 15), menu_rect, border_radius=4)
        pygame.draw.rect(screen, INPUT_ACTIVE, menu_rect, 1, border_radius=4)

        for i, opt in enumerate(options):
            opt_rect = pygame.Rect(rect.x, menu_y + i * opt_h, rect.width, opt_h)
            if opt_rect.collidepoint(mouse):
                pygame.draw.rect(screen, (55, 45, 30), opt_rect)
            elif opt == current:
                pygame.draw.rect(screen, (40, 33, 22), opt_rect)

            surf = self._f_normal.render(opt, True, TEXT)
            screen.blit(surf, (opt_rect.x + 12, opt_rect.y + (opt_h - surf.get_height()) // 2))

    # ═══════════════════════════════════════════════════════════════════
    # ROUTING
    # ═══════════════════════════════════════════════════════════════════

    def _draw(self, screen):
        """Draw the current screen."""
        if self._screen_name == "main":
            self._draw_main(screen)
        elif self._screen_name == "players":
            self._draw_players(screen)
        elif self._screen_name == "edit":
            self._draw_edit(screen)

    def _save_to_yaml(self):
        """Save party data back to campaign.yaml."""
        self.config["party"] = self.party
        try:
            with open(CAMPAIGN_FILE, "w", encoding="utf-8") as f:
                yaml.dump(self.config, f, default_flow_style=False,
                          allow_unicode=True, sort_keys=False, width=80)
            logger.info("Saved %d players to campaign.yaml", len(self.party))
        except Exception as e:
            logger.error("Failed to save: %s", e)
