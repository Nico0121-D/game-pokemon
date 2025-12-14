from __future__ import annotations
import pygame as pg
from typing import Callable
from src.core.services import input_manager, resource_manager
from src.utils.font_factory import FontFactory
from .component import UIComponent

class Checkbox(UIComponent):
    def __init__(
        self,
        x: int,
        y: int,
        size: int,
        label: str,
        checked: bool = False,
        on_change: Callable[[bool], None] | None = None
    ) -> None:
        self.rect = pg.Rect(x, y, size, size)
        self.label = label
        self.checked = checked
        self.on_change = on_change
        self._font = FontFactory.get(28)
        self._hovered = False
        self._img_on = resource_manager.get_image("UI/raw/UI_Flat_ToggleOn01a.png")
        self._img_off = resource_manager.get_image("UI/raw/UI_Flat_ToggleOff01a.png")
        self._img_on = pg.transform.smoothscale(self._img_on, (size, size))
        self._img_off = pg.transform.smoothscale(self._img_off, (size, size))

    def update(self, dt: float) -> None:
        self._hovered = self.rect.collidepoint(input_manager.mouse_pos)
        if self._hovered and input_manager.mouse_pressed(1):
            self.checked = not self.checked
            if self.on_change:
                self.on_change(self.checked)

    def draw(self, screen: pg.Surface) -> None:
        image = self._img_on if self.checked else self._img_off
        screen.blit(image, self.rect.topleft)

        label_surface = self._font.render(self.label, True, (0, 0, 0))
        label_pos = label_surface.get_rect(midleft=(self.rect.right + 12, self.rect.centery))
        screen.blit(label_surface, label_pos)
