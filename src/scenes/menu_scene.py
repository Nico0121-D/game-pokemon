import pygame as pg

from src.utils import GameSettings
from src.sprites import BackgroundSprite, Sprite
from src.scenes.scene import Scene
from src.interface.components import Button
from src.core.services import scene_manager, sound_manager, input_manager
from typing import override

class MenuScene(Scene):
    # Background Image
    background: BackgroundSprite
    # Buttons
    play_button: Button
    setting_button: Button

    def __init__(self):
        super().__init__()
        self.background = BackgroundSprite("backgrounds/background1.png")
        self.logo = Sprite("logo.png", (240, 240))
        try:
            self.logo.image = self._boost_contrast(self.logo.image, factor=5.25)
        except Exception:
            pass
        self.logo.rect = self.logo.image.get_rect()

        px, py = GameSettings.SCREEN_WIDTH // 2, GameSettings.SCREEN_HEIGHT * 3 // 4
        self.logo.rect.center = (px, GameSettings.SCREEN_HEIGHT // 2 - 60)
        self.play_button = Button(
            "UI/button_play.png", "UI/button_play_hover.png",
            px + 50, py, 100, 100,
            lambda: scene_manager.change_scene("game")
        )
        self.setting_button = Button(
            "UI/button_setting.png", "UI/button_setting_hover.png",
            px - 100, py, 100, 100,
            lambda: scene_manager.change_scene("settings")
        )
        
    @override
    def enter(self) -> None:
        sound_manager.play_bgm("menumusic.mp3")
        pass

    @override
    def exit(self) -> None:
        pass

    @override
    def update(self, dt: float) -> None:
        if input_manager.key_pressed(pg.K_SPACE):
            scene_manager.change_scene("game")
            return
        self.play_button.update(dt)
        self.setting_button.update(dt)

    @override
    def draw(self, screen: pg.Surface) -> None:
        self.background.draw(screen)
        self.logo.draw(screen)
        self.play_button.draw(screen)
        self.setting_button.draw(screen)

    def _boost_contrast(self, surf: pg.Surface, factor: float = 1.2) -> pg.Surface:
        """Return a copy of a surface with its contrast boosted."""
        new_surf = surf.copy()
        try:
            arr = pg.surfarray.pixels3d(new_surf)
            arr[...] = ((arr.astype("float32") - 128.0) * factor + 128.0).clip(0, 255).astype("uint8")
        except Exception:
            return surf
        return new_surf
