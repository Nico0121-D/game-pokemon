'''
[TODO HACKATHON 5]
Try to mimic the menu_scene.py or game_scene.py to create this new scene
'''
import pygame as pg

from src.utils import GameSettings
from src.sprites import BackgroundSprite
from src.scenes.scene import Scene
from src.interface.components import Button, Checkbox, Slider
from src.core.services import scene_manager, sound_manager, input_manager
from typing import override

class SettingScene(Scene):
    background: BackgroundSprite
    back_button: Button

    def __init__(self):
        super().__init__()
        self.background = BackgroundSprite("backgrounds/background2.png")

        px, py = GameSettings.SCREEN_WIDTH // 2, GameSettings.SCREEN_HEIGHT * 3 // 4
        self.back_button = Button(
            "UI/button_back.png", "UI/button_back_hover.png",
            px + 50, py, 100, 100,
            lambda: scene_manager.change_scene("menu")
        )

        checkbox_x = GameSettings.SCREEN_WIDTH // 2 - 200
        self.hitbox_checkbox = Checkbox(
            checkbox_x, 200, 32, "Show Hitboxes", GameSettings.DRAW_HITBOXES, self._toggle_hitboxes
        )
        self.mute_checkbox = Checkbox(
            checkbox_x, 260, 32, "Mute Audio", GameSettings.MUTED, self._toggle_mute
        )

        slider_width = 400
        slider_x = GameSettings.SCREEN_WIDTH // 2 - slider_width // 2
        self.volume_slider = Slider(
            slider_x, 340, slider_width, 0, 100, GameSettings.AUDIO_VOLUME * 100, "Volume",
            self._on_volume_change
        )
        self._audio_muted = GameSettings.MUTED

    def _toggle_hitboxes(self, value: bool) -> None:
        GameSettings.DRAW_HITBOXES = value

    def _toggle_mute(self, value: bool) -> None:
        self._audio_muted = value
        sound_manager.set_muted(value)

    def _on_volume_change(self, slider_value: float) -> None:
        volume = max(0.0, min(1.0, slider_value / 100.0))
        sound_manager.set_master_volume(volume)

    @override
    def enter(self) -> None:
        sound_manager.play_bgm("RBY 101 Opening (Part 1).ogg")
        self.volume_slider.set_value(GameSettings.AUDIO_VOLUME * 100, fire_callback=False)

    @override
    def exit(self) -> None:
        pass

    @override
    def update(self, dt: float) -> None:
        if input_manager.key_pressed(pg.K_SPACE):
            scene_manager.change_scene("game")
            return
        self.mute_checkbox.checked = GameSettings.MUTED
        self.back_button.update(dt)
        self.hitbox_checkbox.update(dt)
        self.mute_checkbox.update(dt)
        self.volume_slider.update(dt)

    @override
    def draw(self, screen: pg.Surface) -> None:
        self.background.draw(screen)
        self.back_button.draw(screen)
        self.hitbox_checkbox.draw(screen)
        self.mute_checkbox.draw(screen)
        self.volume_slider.draw(screen)
