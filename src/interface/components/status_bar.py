from __future__ import annotations
import pygame as pg
from typing import Callable

from src.sprites import Sprite
from src.utils.font_factory import FontFactory
from .component import UIComponent


class StatusBar(UIComponent):
    def __init__(
        self,
        x: int,
        y: int,
        width: int,
        height: int,
        icon_path: str,
        bar_path: str,
        fill_color: tuple[int, int, int],
        value_getter: Callable[[], float],
        max_getter: Callable[[], float],
        label: str
    ) -> None:
        self.value_getter = value_getter
        self.max_getter = max_getter
        self.fill_color = fill_color
        self.label = label
        self._value = 0.0
        self._max = 1.0
        self._ratio = 0.0
        self._font = FontFactory.get(24)

        self.icon = Sprite(icon_path, (height, height))
        self.icon.rect.topleft = (x, y)

        bar_x = x + height + 10
        self.background = Sprite(bar_path, (width, height))
        self.background.rect.topleft = (bar_x, y)
        self.bar_rect = pg.Rect(bar_x + 8, y + 8, width - 16, height - 16)
        self.fill_surface = pg.Surface((self.bar_rect.width, self.bar_rect.height), pg.SRCALPHA)

    def update(self, dt: float) -> None:
        max_value = max(1e-3, self.max_getter())
        current_value = max(0.0, min(max_value, self.value_getter()))
        self._value = current_value
        self._max = max_value
        self._ratio = current_value / max_value if max_value else 0.0

    def draw(self, screen: pg.Surface) -> None:
        screen.blit(self.icon.image, self.icon.rect)
        screen.blit(self.background.image, self.background.rect)

        self.fill_surface.fill((0, 0, 0, 0))
        fill_width = int(self.bar_rect.width * self._ratio)
        if fill_width > 0:
            fill_rect = pg.Rect(0, 0, fill_width, self.bar_rect.height)
            pg.draw.rect(self.fill_surface, self.fill_color, fill_rect, border_radius=6)
        screen.blit(self.fill_surface, self.bar_rect.topleft)

        label_surface = self._font.render(f"{self.label}: {int(self._value)}/{int(self._max)}", True, (255, 255, 255))
        label_pos = label_surface.get_rect(midleft=(self.bar_rect.left, self.bar_rect.bottom + 12))
        screen.blit(label_surface, label_pos)
