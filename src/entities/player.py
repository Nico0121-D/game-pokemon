from __future__ import annotations
import pygame as pg
from .entity import Entity
from src.core.services import input_manager
from src.utils import Position, PositionCamera,Direction, GameSettings, Logger
from src.core import GameManager
from src.core.services import scene_manager
import math
from typing import Optional, override
from src.utils.loader import load_sound

class Player(Entity):
    # Consistent movement: ~3.6 tiles per second (dt-scaled)
    speed: float = 3.6 * GameSettings.TILE_SIZE
    game_manager: GameManager

    def __init__(self, x: float, y: float, game_manager: GameManager) -> None:
        super().__init__(x, y, game_manager)
        self._teleporting: bool = False
        self._teleport_timer: float = 0.0
        self._teleport_duration: float = 0.8
        self._teleport_pending_map: Optional[str] = None
        self._teleport_switch_done: bool = False
        # Footstep sounds
        self._step_timer: float = 0.0
        self._step_interval: float = 0.28 * 1.5
        self._step_sounds: dict[str, Optional[pg.mixer.Sound]] = {}
        for key, fname in {
            "grass": "on grass.mp3",
            "brick": "on brick.mp3",
            "snow": "on snow.mp3",
            "metal": "on metal.mp3",
        }.items():
            try:
                self._step_sounds[key] = load_sound(fname)
            except Exception:
                self._step_sounds[key] = None

    @override
    def update(self, dt: float) -> None:
        if self._teleporting:
            self._teleport_timer += dt
            if (not self._teleport_switch_done 
                and self._teleport_timer >= self._teleport_duration / 2
                and self._teleport_pending_map):
                self.game_manager.switch_map(self._teleport_pending_map)
                self._teleport_switch_done = True
            if self._teleport_timer >= self._teleport_duration:
                self._teleporting = False
                self._teleport_timer = 0.0
                self._teleport_pending_map = None
                self._teleport_switch_done = False
            super().update(dt)
            return

        prev_position = Position(self.position.x, self.position.y)
        dis = Position(self.position.x, self.position.y)
        is_moving=False # Initialize the flag
        
        # dt-scaled displacement for consistent speed across maps/frame rates
        dischange=self.speed * dt
        if (( input_manager.key_down(pg.K_UP) or input_manager.key_down(pg.K_w) ) ^ (input_manager.key_down(pg.K_DOWN) or input_manager.key_down(pg.K_s))) and ((input_manager.key_down(pg.K_RIGHT) or input_manager.key_down(pg.K_d)) ^ (input_manager.key_down(pg.K_LEFT) or input_manager.key_down(pg.K_a))):
            dischange=dischange/math.sqrt(2)
            
        if input_manager.key_down(pg.K_LEFT) or input_manager.key_down(pg.K_a):
            is_moving=True
            dis.x -= dischange
            self.direction = Direction.LEFT
            self.animation.switch("left")

        if input_manager.key_down(pg.K_RIGHT) or input_manager.key_down(pg.K_d):
            is_moving=True
            dis.x += dischange
            self.direction = Direction.RIGHT
            self.animation.switch("right")

        
        # ---- CHANGED: horizontal collision (map snap vs enemy block) ----
        _rect_x = pg.Rect(dis.x, self.position.y, GameSettings.TILE_SIZE, GameSettings.TILE_SIZE)
        if self.game_manager.current_map.check_collision(_rect_x):
            # Map collision: keep your old snap-to-grid behavior
            dis.x = self._snap_to_grid(dis.x)
        elif self.game_manager.check_collision(_rect_x):
            # Enemy trainer (or any non-map entity): block without snapping
            dis.x = self.position.x

        if input_manager.key_down(pg.K_UP) or input_manager.key_down(pg.K_w):
            is_moving=True
            dis.y -= dischange
            self.direction = Direction.UP
            self.animation.switch("up")
        if input_manager.key_down(pg.K_DOWN) or input_manager.key_down(pg.K_s):
            is_moving=True
            dis.y += dischange
            self.direction = Direction.DOWN
            self.animation.switch("down")

        
        # ---- CHANGED: vertical collision (map snap vs enemy block) ----
        _rect_y = pg.Rect(self.position.x, dis.y, GameSettings.TILE_SIZE, GameSettings.TILE_SIZE)
        if self.game_manager.current_map.check_collision(_rect_y):
            # Map collision: keep your old snap-to-grid behavior
            dis.y = self._snap_to_grid(dis.y)
        elif self.game_manager.check_collision(_rect_y):
            # Enemy trainer (or any non-map entity): block without snapping
            dis.y = self.position.y
        
        self.position = dis
        
        # FINAL CHECK: Only reset accumulator if no movement occurred
        if not is_moving:
            self.animation.accumulator=0
        '''
        [TODO HACKATHON 2]
        Calculate the distance change, and then normalize the distance
        
        [TODO HACKATHON 4]
        Check if there is collision, if so try to make the movement smooth
        Hint #1 : use entity.py _snap_to_grid function or create a similar function
        Hint #2 : Beware of glitchy teleportation, you must do
                    1. Update X
                    2. If collide, snap to grid
                    3. Update Y
                    4. If collide, snap to grid
                  instead of update both x, y, then snap to grid
        
        if input_manager.key_down(pg.K_LEFT) or input_manager.key_down(pg.K_a):
            dis.x -= ...
        if input_manager.key_down(pg.K_RIGHT) or input_manager.key_down(pg.K_d):
            dis.x += ...
        if input_manager.key_down(pg.K_UP) or input_manager.key_down(pg.K_w):
            dis.y -= ...
        if input_manager.key_down(pg.K_DOWN) or input_manager.key_down(pg.K_s):
            dis.y += ...
        
        self.position = ...
        '''
       
        # Footstep timer
        self._step_timer = max(0.0, self._step_timer - dt)

        # Check teleportation using the player's center so we only trigger once fully on the tile
        center_pos = Position(
            self.position.x + GameSettings.TILE_SIZE / 2,
            self.position.y + GameSettings.TILE_SIZE / 2,
        )
        tp = self.game_manager.current_map.check_teleport(center_pos)
        if tp:
            dest_map_name = tp.destination
            dest_map      = self.game_manager.maps[dest_map_name]
            new_spawn: Position | None = None

            if tp.arrival:
                new_spawn = tp.arrival.copy()
            else:
                return_tp = None
                for teleport in dest_map.teleporters:
                    if teleport.destination == self.game_manager.current_map_key:
                        return_tp = teleport
                        break

                if return_tp:
                    new_pos = return_tp.pos.copy()

                    move_dx = self.position.x - prev_position.x
                    move_dy = self.position.y - prev_position.y
                    abs_dx = abs(move_dx)
                    abs_dy = abs(move_dy)
                    approach_dir: Direction
                    if abs_dx < 1e-3 and abs_dy < 1e-3:
                        approach_dir = self.direction
                    elif abs_dx > abs_dy:
                        approach_dir = Direction.RIGHT if move_dx > 0 else Direction.LEFT
                    else:
                        approach_dir = Direction.DOWN if move_dy > 0 else Direction.UP

                    if approach_dir == Direction.DOWN:
                        new_pos.y += GameSettings.TILE_SIZE        
                        new_pos.x += GameSettings.TILE_SIZE/2
                    elif approach_dir == Direction.UP:
                        new_pos.y -= GameSettings.TILE_SIZE         
                        new_pos.x += GameSettings.TILE_SIZE/2
                    elif approach_dir == Direction.LEFT:
                        new_pos.y -= GameSettings.TILE_SIZE    
                        new_pos.x += GameSettings.TILE_SIZE
                    elif approach_dir == Direction.RIGHT:
                        new_pos.y -= GameSettings.TILE_SIZE    
                        new_pos.x += GameSettings.TILE_SIZE

                    new_spawn = new_pos

            if new_spawn:
                dest_map.spawn = new_spawn

            if not self._teleporting:
                self._teleporting = True
                self._teleport_timer = 0.0
                self._teleport_pending_map = dest_map_name
                self._teleport_switch_done = False

            return super().update(dt)

        # Footstep sound when moving
        if is_moving and (self.position.x != prev_position.x or self.position.y != prev_position.y):
            if self._step_timer <= 0.0:
                self._play_footstep()
                self._step_timer = self._step_interval
        else:
            # stop footstep immediately when not moving
            self._stop_footstep()

        super().update(dt)

    @override
    def draw(self, screen: pg.Surface, camera: PositionCamera) -> None:
        super().draw(screen, camera)
        if self._teleporting:
            self._draw_teleport_effect(screen, camera)
        
    @override
    def to_dict(self) -> dict[str, object]:
        return super().to_dict()
    
    @property
    @override
    def camera(self) -> PositionCamera:
        return PositionCamera(int(self.position.x) - GameSettings.SCREEN_WIDTH // 2, int(self.position.y) - GameSettings.SCREEN_HEIGHT // 2)
            
    @classmethod
    @override
    def from_dict(cls, data: dict[str, object], game_manager: GameManager) -> Player:
        return cls(data["x"] * GameSettings.TILE_SIZE, data["y"] * GameSettings.TILE_SIZE, game_manager)

    def _play_footstep(self) -> None:
        key = self._footstep_key()
        snd = self._step_sounds.get(key) or self._step_sounds.get("grass")
        if snd is None:
            return
        if GameSettings.MUTED:
            return
        # stop any existing loop then play a single step
        self._stop_footstep()
        snd.set_volume(GameSettings.AUDIO_VOLUME)
        snd.play()

    def _footstep_key(self) -> str:
        mk = self.game_manager.current_map_key
        if mk == "map2.tmx":
            return "snow"
        if mk in ("shop1.tmx", "shop2.tmx", "shop3.tmx", "gym.tmx", "gym2.tmx", "gym3.tmx", "dungeon.tmx", "farewellmap.tmx", "health center 1st floor.tmx"):
            return "brick"
        if "evo center" in mk:
            return "metal"
        return "grass"

    def _stop_footstep(self) -> None:
        for snd in self._step_sounds.values():
            try:
                if snd:
                    snd.stop()
            except Exception:
                pass

    def _draw_teleport_effect(self, screen: pg.Surface, camera: PositionCamera) -> None:
        progress = min(1.0, self._teleport_timer / self._teleport_duration)
        radius = int(GameSettings.TILE_SIZE * (0.4 + progress))
        size = radius * 2 + 12
        effect_surface = pg.Surface((size, size), pg.SRCALPHA)
        alpha = int(200 * (1.0 - abs(0.5 - progress) * 2))
        pg.draw.circle(effect_surface, (180, 220, 255, max(30, alpha)), (size // 2, size // 2), max(10, radius))
        rect = camera.transform_rect(self.animation.rect).copy()
        effect_rect = effect_surface.get_rect(center=rect.center)
        screen.blit(effect_surface, effect_rect)
