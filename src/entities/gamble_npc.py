from __future__ import annotations
from typing import override
from src.entities.entity import Entity
from src.utils import Direction, GameSettings
from src.sprites import Animation


class GambleNPC(Entity):
    """NPC that triggers the poker/gamble overlay."""

    def __init__(self, x: float, y: float, game_manager, facing: Direction = Direction.DOWN) -> None:
        super().__init__(x, y, game_manager)
        self._set_sprite()
        self._set_direction(facing)

    def _set_sprite(self) -> None:
        self.animation = Animation(
            "character/ow119.png",
            ["down", "left", "right", "up"],
            4,
            (GameSettings.TILE_SIZE, GameSettings.TILE_SIZE)
        )
        self.animation.update_pos(self.position)

    def _set_direction(self, facing: Direction) -> None:
        self.direction = facing
        self.animation.switch(facing.name.lower())

    @override
    def update(self, dt: float) -> None:
        self.animation.update_pos(self.position)
        self.animation.update(dt)

    @classmethod
    def from_dict(cls, data: dict[str, object], game_manager) -> "GambleNPC":
        from src.utils import Direction
        x = float(data["x"]) * GameSettings.TILE_SIZE
        y = float(data["y"]) * GameSettings.TILE_SIZE
        facing_val = data.get("facing", "DOWN")
        try:
            facing = Direction[facing_val] if isinstance(facing_val, str) else facing_val
        except Exception:
            facing = Direction.DOWN
        return cls(x, y, game_manager, facing)

    @override
    def to_dict(self) -> dict[str, object]:
        base = super().to_dict()
        base["facing"] = self.direction.name
        base["type"] = "gamblenpc"
        return base
