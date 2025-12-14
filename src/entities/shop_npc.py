from __future__ import annotations
import pygame as pg
from typing import override

from src.entities.entity import Entity
from src.utils import Direction, GameSettings
from src.sprites import Animation


class ShopNPC(Entity):
    """Simple non-interactive shop NPC with a fixed facing and sprite."""

    def __init__(self, x: float, y: float, game_manager, facing: Direction = Direction.DOWN) -> None:
        super().__init__(x, y, game_manager)
        self._set_sprite()
        self._set_direction(facing)

    def _set_sprite(self) -> None:
        # Use the requested character sprite
        self.animation = Animation(
            "character/ow119.png",
            ["down", "left", "right", "up"],
            4,
            (GameSettings.TILE_SIZE, GameSettings.TILE_SIZE)
        )
        self.animation.update_pos(self.position)

    def _set_direction(self, facing: Direction) -> None:
        self.direction = facing
        if facing == Direction.RIGHT:
            self.animation.switch("right")
        elif facing == Direction.LEFT:
            self.animation.switch("left")
        elif facing == Direction.UP:
            self.animation.switch("up")
        else:
            self.animation.switch("down")

    @override
    def update(self, dt: float) -> None:
        # NPC is static; just keep animation in sync
        self.animation.update_pos(self.position)
        self.animation.update(dt)

    @classmethod
    def from_dict(cls, data: dict[str, object], game_manager) -> "ShopNPC":
        x = float(data["x"]) * GameSettings.TILE_SIZE
        y = float(data["y"]) * GameSettings.TILE_SIZE
        facing = data.get("facing", "DOWN")
        try:
            facing_dir = Direction[facing] if isinstance(facing, str) else facing
        except Exception:
            facing_dir = Direction.DOWN
        return cls(x, y, game_manager, facing=facing_dir)

    @override
    def to_dict(self) -> dict[str, object]:
        base = super().to_dict()
        base["facing"] = self.direction.name
        base["type"] = "shopnpc"
        return base
