from __future__ import annotations
import pygame as pg

from src.utils import GameSettings
from src.utils.font_factory import FontFactory
from src.core.services import resource_manager


class EvolutionOverlay:
    """Simple congrats overlay after evolution."""

    def __init__(self) -> None:
        self.visible = False
        self.name: str = ""
        self._font = FontFactory.get(28)
        self._small = FontFactory.get(18)
        self._backdrop = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
        self._backdrop.fill((0, 0, 0, 180))
        self.frame = self._safe_image("UI/raw/UI_Flat_Frame03a.png", (int(480 * 1.5), int(200 * 1.5)))
        self._icon_cache: dict[tuple[str, tuple[int, int]], pg.Surface] = {}
        self._last_sprite: str = ""

    def show(self, name: str, sprite_path: str | None = None) -> None:
        self.visible = True
        self.name = name
        self._last_sprite = sprite_path or ""

    def hide(self) -> None:
        self.visible = False
        self.name = ""
        self._last_sprite = ""

    def draw(self, screen: pg.Surface) -> None:
        if not self.visible:
            return
        screen.blit(self._backdrop, (0, 0))
        rect = self.frame.get_rect(center=(GameSettings.SCREEN_WIDTH // 2, GameSettings.SCREEN_HEIGHT // 2))
        screen.blit(self.frame, rect)
        msg = f"Congrats! You obtained {self.name}"
        txt = self._font.render(msg, True, (0, 0, 0))
        screen.blit(txt, txt.get_rect(midtop=(rect.centerx, rect.y + 20)))
        if self._last_sprite:
            icon = self._get_idle_frame(self._last_sprite, (120, 120))
            if icon:
                icon_rect = icon.get_rect(center=(rect.centerx, rect.centery + 40))
                screen.blit(icon, icon_rect)

    def _safe_image(self, path: str, size: tuple[int, int]) -> pg.Surface:
        try:
            return pg.transform.smoothscale(resource_manager.get_image(path), size)
        except Exception:
            surf = pg.Surface(size, pg.SRCALPHA)
            surf.fill((220, 220, 240))
            return surf

    def _get_idle_frame(self, menu_path: str, size: tuple[int, int]) -> pg.Surface | None:
        digits = "".join(ch for ch in menu_path if ch.isdigit())
        path = menu_path
        if digits:
            try:
                idx = int(digits)
                path = f"sprites/sprite{idx}_idle.png"
            except ValueError:
                pass
        key = (path, size)
        if key in self._icon_cache:
            return self._icon_cache[key]
        try:
            sheet = resource_manager.get_image(path)
            frame_w = sheet.get_width() // 4
            frame_h = sheet.get_height()
            frame = sheet.subsurface(pg.Rect(0, 0, frame_w, frame_h)).copy()
            surf = pg.transform.smoothscale(frame, size)
            self._icon_cache[key] = surf
            return surf
        except Exception:
            return None
