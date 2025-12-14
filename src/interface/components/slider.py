from __future__ import annotations
import pygame as pg
from typing import Callable
from src.core.services import input_manager, resource_manager
from src.utils.font_factory import FontFactory
from .component import UIComponent

class Slider(UIComponent):
    def __init__(
        self,
        x: int,
        y: int,
        width: int,
        min_value: float,
        max_value: float,
        initial_value: float,
        label: str,
        on_change: Callable[[float], None] | None = None
    ) -> None:
        base_track = resource_manager.get_image("UI/raw/UI_Flat_Bar01a.png")
        handle_img = resource_manager.get_image("UI/raw/UI_Flat_Handle03a.png")
        track_height = base_track.get_height()
        scaled_track = pg.transform.smoothscale(base_track, (width, track_height))
        self.track_image = scaled_track
        self.handle_image = pg.transform.smoothscale(handle_img, (16, 16))
        self.track_rect = pg.Rect(x, y, scaled_track.get_width(), scaled_track.get_height())
        self.handle_rect = self.handle_image.get_rect(center=(x, y + track_height // 2))
        self.min_value = min_value
        self.max_value = max_value
        self.value = self._clamp(initial_value)
        self.label = label
        self.on_change = on_change
        self._font = FontFactory.get(28)
        self._dragging = False
        self._update_handle_from_value()

    def _clamp(self, value: float) -> float:
        return max(self.min_value, min(self.max_value, value))

    def set_value(self, value: float, fire_callback: bool = False) -> None:
        """Set slider value programmatically and move handle. Optionally fire callback."""
        self.value = self._clamp(value)
        self._update_handle_from_value()
        if fire_callback and self.on_change:
            self.on_change(self.value)

    def _update_handle_from_value(self) -> None:
        ratio = 0 if self.max_value == self.min_value else (self.value - self.min_value) / (self.max_value - self.min_value)
        self.handle_rect.centerx = int(self.track_rect.left + ratio * self.track_rect.width)

    def _update_value_from_mouse(self, mouse_x: int) -> None:
        ratio = (mouse_x - self.track_rect.left) / self.track_rect.width
        ratio = max(0.0, min(1.0, ratio))
        new_value = self.min_value + ratio * (self.max_value - self.min_value)
        if abs(new_value - self.value) > 0.01:
            self.value = new_value
            if self.on_change:
                self.on_change(self.value)
        self._update_handle_from_value()

    def update(self, dt: float) -> None:
        mouse_pos = input_manager.mouse_pos
        if input_manager.mouse_pressed(1) and (self.handle_rect.collidepoint(mouse_pos) or self.track_rect.inflate(0, 18).collidepoint(mouse_pos)):
            self._dragging = True
            self._update_value_from_mouse(mouse_pos[0])
        elif not input_manager.mouse_down(1):
            self._dragging = False

        if self._dragging and input_manager.mouse_down(1):
            self._update_value_from_mouse(mouse_pos[0])

    def draw(self, screen: pg.Surface) -> None:
        screen.blit(self.track_image, self.track_rect.topleft)
        screen.blit(self.handle_image, self.handle_rect.topleft)
        label_surface = self._font.render(f"{self.label}: {int(self.value)}", True, (0, 0, 0))
        label_pos = label_surface.get_rect(midleft=(self.track_rect.left, self.track_rect.top - 20))
        screen.blit(label_surface, label_pos)
