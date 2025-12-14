from __future__ import annotations
import pygame as pg
from src.utils import Logger, PositionCamera, GameSettings, Position
from src.utils.font_factory import FontFactory

from src.sprites import Sprite
from src.core.services import input_manager
from typing import override
from .component import UIComponent
from .button import Button

class GameOverlay(UIComponent):
    overlay_sprite: Sprite
    close_button: Button
    is_appear: bool

    def __init__(
        self,
        x: int, y: int, width: int, height: int,
        title: str | None = None
    ):
        self.overlay_sprite = Sprite('UI/raw/UI_Flat_Frame03a.png', (width, height))
        self.hitbox = pg.Rect(x, y, width, height)
        self.is_appear = False
        self._backdrop = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
        self._backdrop.fill((0, 0, 0, 160))
        self.close_button = Button(
            "UI/button_x.png", "UI/button_x_hover.png",
            x + width - 50, y, 50, 50,
            lambda: self.change_appear(False)
        )
        self.components: list[UIComponent] = []
        self._title = title or ""
        self._font = FontFactory.get(32)

    def set_components(self, components: list[UIComponent]) -> None:
        self.components = components

    def add_component(self, component: UIComponent) -> None:
        self.components.append(component)

    @override
    def update(self, dt: float) -> None:
        if not self.is_appear:
            return
        self.close_button.update(dt)
        for component in self.components:
            component.update(dt)
    
    @override
    def draw(self, screen: pg.Surface) -> None:
        if not self.is_appear:
            return
        screen.blit(self._backdrop, (0, 0))
        _ = screen.blit(self.overlay_sprite.image, self.hitbox)
        if self._title:
            text_surface = self._font.render(self._title, True, (0, 0, 0))
            text_rect = text_surface.get_rect(center=(self.hitbox.centerx, self.hitbox.y + 30))
            screen.blit(text_surface, text_rect)
        for component in self.components:
            component.draw(screen)
        self.close_button.draw(screen)

    def change_appear(self, new_appear: bool) -> None:
        self.is_appear = new_appear
