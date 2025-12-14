from __future__ import annotations
import pygame as pg
from typing import List, Tuple

from src.core.services import input_manager
from src.utils import GameSettings
from src.utils.font_factory import FontFactory
from src.sprites import Sprite


class NavigationOverlay:
    """Simple navigation picker with list of places and a Go button."""

    def __init__(self, get_places_callable):
        self.visible = False
        self._font = FontFactory.get(26)
        self._small_font = FontFactory.get(20)
        self.frame_rect = pg.Rect(160, 120, GameSettings.SCREEN_WIDTH - 320, GameSettings.SCREEN_HEIGHT - 240)
        self.frame_sprite = Sprite("UI/raw/UI_Flat_Frame03a.png", (self.frame_rect.width, self.frame_rect.height))
        self.banner = Sprite("UI/raw/UI_Flat_Banner03a.png", (240, 48))
        self.button = Sprite("UI/raw/UI_Flat_Button01a_1.png", (160, 48))
        self.button_hover = Sprite("UI/raw/UI_Flat_Button01a_2.png", (160, 48))
        self.arrow_icon = Sprite("UI/raw/UI_Flat_IconArrow01a.png", (22, 22))
        self.get_places = get_places_callable
        self.selection = 0
        self.scroll = 0.0

    def open(self):
        self.visible = True
        self.selection = 0
        self.scroll = 0.0

    def close(self):
        self.visible = False

    def update(self, dt: float) -> Tuple[str | None, object | None]:
        """Returns (action, payload) where action can be 'navigate'."""
        if not self.visible:
            return (None, None)
        mouse_pos = input_manager.mouse_pos
        click = input_manager.mouse_pressed(1)
        places = self.get_places()
        if input_manager.key_pressed(pg.K_ESCAPE):
            self.close()
            return (None, None)
        if input_manager.key_pressed(pg.K_UP):
            self.selection = max(0, self.selection - 1)
        if input_manager.key_pressed(pg.K_DOWN):
            self.selection = min(len(places) - 1, self.selection + 1)
        if input_manager.mouse_wheel != 0:
            self.scroll = max(0.0, self.scroll - input_manager.mouse_wheel * dt * 400)

        list_start_y = self.frame_rect.y + 90
        line_h = 44
        max_scroll = max(0.0, max(0, len(places) * line_h - (self.frame_rect.height - 140)))
        self.scroll = min(self.scroll, max_scroll)

        for idx, place in enumerate(places):
            y = list_start_y + idx * line_h - self.scroll
            if y < list_start_y - line_h or y > self.frame_rect.bottom - 80:
                continue
            row_rect = pg.Rect(self.frame_rect.x + 40, y, self.frame_rect.width - 80, line_h - 6)
            if row_rect.collidepoint(mouse_pos):
                self.selection = idx
                if click:
                    return ("navigate", places[self.selection])

        go_rect = pg.Rect(self.frame_rect.centerx - 80, self.frame_rect.bottom - 70, 160, 48)
        hover = go_rect.collidepoint(mouse_pos)
        if click and hover and places:
            return ("navigate", places[self.selection])

        if (input_manager.key_pressed(pg.K_RETURN) or input_manager.key_pressed(pg.K_SPACE)) and places:
            return ("navigate", places[self.selection])

        return (None, None)

    def draw(self, screen: pg.Surface) -> None:
        if not self.visible:
            return
        # backdrop
        overlay = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
        overlay.fill((0, 0, 0, 160))
        screen.blit(overlay, (0, 0))

        screen.blit(self.frame_sprite.image, self.frame_rect)
        title_rect = self.banner.image.get_rect(center=(self.frame_rect.centerx, self.frame_rect.y + 36))
        screen.blit(self.banner.image, title_rect)
        title_surf = self._font.render("Navigation", True, (20, 20, 20))
        screen.blit(title_surf, title_surf.get_rect(center=title_rect.center))

        places = self.get_places()
        list_start_y = self.frame_rect.y + 90
        line_h = 44
        for idx, place in enumerate(places):
            y = list_start_y + idx * line_h - self.scroll
            if y < list_start_y - line_h or y > self.frame_rect.bottom - 80:
                continue
            row_rect = pg.Rect(self.frame_rect.x + 40, y, self.frame_rect.width - 80, line_h - 6)
            color = (240, 240, 240) if idx == self.selection else (210, 210, 210)
            pg.draw.rect(screen, (30, 30, 30, 140), row_rect, border_radius=6)
            arrow_rect = self.arrow_icon.image.get_rect(midleft=(row_rect.x + 16, row_rect.centery))
            screen.blit(self.arrow_icon.image, arrow_rect)
            name = place[0]
            text = self._small_font.render(name, True, color)
            screen.blit(text, text.get_rect(midleft=(arrow_rect.right + 8, row_rect.centery)))
            map_label = self._small_font.render(place[1], True, (160, 160, 160))
            screen.blit(map_label, map_label.get_rect(midright=(row_rect.right - 16, row_rect.centery)))

        go_rect = pg.Rect(self.frame_rect.centerx - 80, self.frame_rect.bottom - 70, 160, 48)
        hover = go_rect.collidepoint(input_manager.mouse_pos)
        btn = self.button_hover if hover else self.button
        screen.blit(btn.image, go_rect)
        btn_text = self._font.render("Go", True, (20, 20, 20))
        screen.blit(btn_text, btn_text.get_rect(center=go_rect.center))
