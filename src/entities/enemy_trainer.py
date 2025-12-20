from __future__ import annotations
import pygame
from enum import Enum
from dataclasses import dataclass
from typing import override

from .entity import Entity
from src.sprites import Sprite, Animation
from src.core import GameManager
from src.core.services import input_manager, scene_manager
from src.utils import GameSettings, Direction, Position, PositionCamera
from src.data.bag import SPRITE_ELEMENT_MAP


class EnemyTrainerClassification(Enum):
    STATIONARY = "stationary"

@dataclass
class IdleMovement:
    def update(self, enemy: "EnemyTrainer", dt: float) -> None:
        return

class EnemyTrainer(Entity):
    classification: EnemyTrainerClassification
    max_tiles: int | None
    _movement: IdleMovement
    warning_sign: Sprite
    detected: bool
    los_direction: Direction
    defeated: bool

    @override
    def __init__(
        self,
        x: float,
        y: float,
        game_manager: GameManager,
        classification: EnemyTrainerClassification = EnemyTrainerClassification.STATIONARY,
        max_tiles: int | None = 2,
        facing: Direction | None = None,
        level: int = 10,
        attack: float | None = None,
        defense: float | None = None,
        sprite_path: str | None = None,
        keyframes: int | None = None,
        sprite_index: int | None = None,
        sheet_columns: int | None = None,
        battle_sprite_path: str | None = None,
        boss_monster: dict | None = None,
        detection_message: str | None = None,
    ) -> None:
        super().__init__(x, y, game_manager)
        # Optional custom sprite sheet (defaults to ow1)
        self.sprite_path = sprite_path
        self.keyframes = keyframes if keyframes is not None else None
        self.sheet_columns = sheet_columns if sheet_columns is not None else None
        self.battle_sprite_path = battle_sprite_path
        self.boss_monster = boss_monster
        if sprite_path is not None:
            frames = keyframes if keyframes is not None else 4
            columns = sheet_columns if sheet_columns is not None else frames
            self.animation = Animation(
                sprite_path,
                ["down", "left", "right", "up"],
                frames,
                (GameSettings.TILE_SIZE, GameSettings.TILE_SIZE),
                sheet_columns=columns
            )
        self.classification = classification
        self.max_tiles = max_tiles
        if classification == EnemyTrainerClassification.STATIONARY:
            self._movement = IdleMovement()
            if facing is None:
                raise ValueError("Idle EnemyTrainer requires a 'facing' Direction at instantiation")
            self._set_direction(facing)
        else:
            raise ValueError("Invalid classification")
        self.warning_sign = Sprite("exclamation.png", (GameSettings.TILE_SIZE // 2, GameSettings.TILE_SIZE // 2))
        self.warning_sign.update_pos(Position(x + GameSettings.TILE_SIZE // 4, y - GameSettings.TILE_SIZE // 2))
        self.detected = False
        self.defeated = False
        self.level = level
        self.attack = attack if attack is not None else 0.005 * self.level
        self.defense = defense if defense is not None else 0.003 * self.level
        self.name = f"Trainer Lv.{level}"
        # Element inference for battle modifiers/effects
        self.sprite_index = sprite_index if sprite_index is not None else getattr(self, "sprite_index", 3)
        self.element = SPRITE_ELEMENT_MAP.get(self.sprite_index)
        self.detection_message = detection_message

    @override
    def update(self, dt: float) -> None:
        if self.defeated:
            return
        self._movement.update(self, dt)
        self._has_los_to_player()
        if self.detected and input_manager.key_pressed(pygame.K_SPACE):
            battle_scene = scene_manager.get_scene("battle")
            if battle_scene and hasattr(battle_scene, "start_trainer_battle"):
                started = battle_scene.start_trainer_battle(self)  # type: ignore[attr-defined]
                if started:
                    scene_manager.change_scene("battle")
        self.animation.update_pos(self.position)

    @override
    def draw(self, screen: pygame.Surface, camera: PositionCamera) -> None:
        if self.defeated:
            return
        super().draw(screen, camera)
        if self.detected:
            self.warning_sign.draw(screen, camera)
        if GameSettings.DRAW_HITBOXES:
            los_rect = self._get_los_rect()
            if los_rect is not None:
                pygame.draw.rect(screen, (255, 255, 0), camera.transform_rect(los_rect), 1)

    def _set_direction(self, direction: Direction) -> None:
        self.direction = direction
        if direction == Direction.RIGHT:
            self.animation.switch("right")
        elif direction == Direction.LEFT:
            self.animation.switch("left")
        elif direction == Direction.DOWN:
            self.animation.switch("down")
        else:
            self.animation.switch("up")
        self.los_direction = self.direction

    def _get_los_rect(self) -> pygame.Rect | None:
        tile = GameSettings.TILE_SIZE
        distance = tile * (self.max_tiles or 2)
        if self.los_direction == Direction.UP:
            return pygame.Rect(self.position.x, self.position.y - distance, tile, distance)
        if self.los_direction == Direction.DOWN:
            return pygame.Rect(self.position.x, self.position.y + tile, tile, distance)
        if self.los_direction == Direction.LEFT:
            return pygame.Rect(self.position.x - distance, self.position.y, distance, tile)
        if self.los_direction == Direction.RIGHT:
            return pygame.Rect(self.position.x + tile, self.position.y, distance, tile)
        return None

    def _has_los_to_player(self) -> None:
        player = self.game_manager.player
        if player is None:
            self.detected = False
            return
        if self.defeated:
            self.detected = False
            return
        los_rect = self._get_los_rect()
        if los_rect is None:
            self.detected = False
            return
        player_rect = player.animation.rect
        self.detected = los_rect.colliderect(player_rect)
        if self.detected:
            warning_pos = Position(self.position.x + GameSettings.TILE_SIZE // 4, self.position.y - GameSettings.TILE_SIZE // 1.5)
            self.warning_sign.update_pos(warning_pos)

    @classmethod
    @override
    def from_dict(cls, data: dict, game_manager: GameManager) -> "EnemyTrainer":
        classification = EnemyTrainerClassification(data.get("classification", "stationary"))
        max_tiles = data.get("max_tiles")
        facing_val = data.get("facing")
        facing: Direction | None = None
        if facing_val is not None:
            if isinstance(facing_val, str):
                facing = Direction[facing_val]
            elif isinstance(facing_val, Direction):
                facing = facing_val
        if facing is None and classification == EnemyTrainerClassification.STATIONARY:
            facing = Direction.DOWN
        level = int(data.get("level", 12))
        attack = data.get("attack")
        defense = data.get("defense")
        sprite_path = data.get("sprite_path")
        keyframes = data.get("keyframes")
        sprite_index = data.get("sprite_index")
        sheet_columns = data.get("sheet_columns")
        battle_sprite_path = data.get("battle_sprite_path")
        boss_monster = data.get("boss_monster")
        detection_message = data.get("detection_message")
        return cls(
            data["x"] * GameSettings.TILE_SIZE,
            data["y"] * GameSettings.TILE_SIZE,
            game_manager,
            classification,
            max_tiles,
            facing,
            level,
            attack,
            defense,
            sprite_path,
            keyframes,
            sprite_index,
            sheet_columns,
            battle_sprite_path,
            boss_monster,
            detection_message,
        )

    @override
    def to_dict(self) -> dict[str, object]:
        base: dict[str, object] = super().to_dict()
        base["classification"] = self.classification.value
        base["facing"] = self.direction.name
        base["max_tiles"] = self.max_tiles
        base["level"] = self.level
        base["attack"] = self.attack
        base["defense"] = self.defense
        if getattr(self, "sprite_path", None):
            base["sprite_path"] = self.sprite_path
        if getattr(self, "keyframes", None):
            base["keyframes"] = self.keyframes
        if getattr(self, "sprite_index", None) is not None:
            base["sprite_index"] = self.sprite_index
        if getattr(self, "sheet_columns", None):
            base["sheet_columns"] = self.sheet_columns
        if getattr(self, "battle_sprite_path", None):
            base["battle_sprite_path"] = self.battle_sprite_path
        if getattr(self, "boss_monster", None):
            base["boss_monster"] = self.boss_monster
        if getattr(self, "detection_message", None):
            base["detection_message"] = self.detection_message
        return base
