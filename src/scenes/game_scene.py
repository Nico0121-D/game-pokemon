import pygame as pg
import threading
import time
import math
import random
from collections import deque, defaultdict
from pytmx import TiledTileLayer
from src.core.wild_encounter import WildEncounterManager

from src.scenes.scene import Scene
from src.core import GameManager, OnlineManager
from src.utils import Logger, PositionCamera, GameSettings, Position, Direction
from src.utils.font_factory import FontFactory
from src.core.services import sound_manager, resource_manager
from src.sprites import Sprite, Animation
from src.interface.components import GameOverlay, Button, Slider, BackpackPanel, Checkbox
from src.core.services import scene_manager, sound_manager, input_manager, resource_manager
from src.interface.tai_xiu_overlay import TaiXiuOverlay
from src.interface.slot_machine_overlay import SlotMachineOverlay
from src.interface.shop_overlay import ShopOverlay
from src.interface.heal_overlay import HealOverlay
from src.interface.mini_map import MiniMap
from src.interface.navigation_overlay import NavigationOverlay
from src.interface.evolution_overlay import EvolutionOverlay
from src.scenes.chat_overlay import ChatOverlay
from src.core.navigation import NavNode
from src.core.services import scene_manager


from typing import override


class RailwaySystem:
    """Simple minecart ride system for map3 railway layer."""

    def __init__(self, game_manager: GameManager):
        self.game_manager = game_manager
        self.active = False
        self.track_tiles: set[tuple[int, int]] = set()
        self.graph: dict[tuple[int, int], list[tuple[int, int]]] = {}
        self.cached_map_key: str | None = None
        self.path: list[tuple[float, float]] = []
        self.segment_idx: int = 0
        self.cart_pos = pg.Vector2()
        self.cart_dir = pg.Vector2(1, 0)
        self.cart_speed = GameSettings.TILE_SIZE * 5.0  # pixels per second
        self.prompt: str | None = None
        self.stops: list[tuple[int, int, str]] = [
            (11, 43, "Shop"),
            (38, 28, "Gym"),
            (54, 43, "Castle"),
        ]
        self._rest_stop_idx = 1  # default park at Gym stop
        self._pending_dest_idx: int | None = None
        self._cart_frames = self._load_cart_frames()
        self._font = FontFactory.get(20)
        self._initialized = False

    def _load_cart_frames(self) -> tuple[pg.Surface, pg.Surface]:
        """Return (vertical_frame from minecart1, horizontal_frame from minecart2)."""
        # Separate target scales: vertical cart near tile size, horizontal cart larger
        vert_w = int(GameSettings.TILE_SIZE * 1.0)
        vert_h = int(GameSettings.TILE_SIZE * 1.0)
        # Shrink horizontal cart (minecart2) to ~1.7x tile (about 1/1.5 of previous 2.6x)
        horiz_w = int(GameSettings.TILE_SIZE * 1.7)
        horiz_h = int(GameSettings.TILE_SIZE * 1.7)
        try:
            vert_img = resource_manager.get_image("minecart1.png")
            horiz_img = resource_manager.get_image("minecart2.png")
            vert = pg.transform.smoothscale(vert_img, (vert_w, vert_h))
            horiz = pg.transform.smoothscale(horiz_img, (horiz_w, horiz_h))
            return vert, horiz
        except Exception:
            # Fallback: simple rectangles
            surf = pg.Surface((horiz_w, horiz_h), pg.SRCALPHA)
            surf.fill((120, 120, 120, 230))
            return surf, surf

    def _ensure_tracks(self) -> None:
        """Build track graph from the railway layer on map3."""
        map_key = "map3.tmx"
        if self.cached_map_key == map_key and self.track_tiles:
            return
        m = self.game_manager.maps.get(map_key)
        if m is None or not getattr(m, "tmxdata", None):
            return
        tracks: set[tuple[int, int]] = set()
        for layer in m.tmxdata.visible_layers:
            if isinstance(layer, TiledTileLayer) and layer.name and layer.name.lower() == "railway":
                for x, y, gid in layer:
                    if gid != 0:
                        tracks.add((x, y))
        self.track_tiles = tracks
        graph: defaultdict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
        for x, y in tracks:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (x + dx, y + dy)
                if n in tracks:
                    graph[(x, y)].append(n)
        self.graph = graph
        self.cached_map_key = map_key
        # Park cart at default stop when idle
        if not self.active and 0 <= self._rest_stop_idx < len(self.stops):
            rest_tile = self._stop_track_tile(self._rest_stop_idx)
            self.cart_pos = pg.Vector2(self._tile_center(rest_tile))
            self.cart_dir = pg.Vector2(1, 0)  # default horizontal pose
            self._pending_dest_idx = self._rest_stop_idx
        self._initialized = True

    def _closest_track(self, tile: tuple[int, int], max_dist: int = 12) -> tuple[int, int] | None:
        if not self.track_tiles:
            return None
        best = None
        best_d = float("inf")
        tx, ty = tile
        for x, y in self.track_tiles:
            d = abs(x - tx) + abs(y - ty)
            if d < best_d:
                best_d = d
                best = (x, y)
        if best is not None and best_d <= max_dist:
            return best
        return None

    def _cart_rect(self) -> pg.Rect:
        """Rough cart bounds for collision/prompt checks."""
        size = int(GameSettings.TILE_SIZE * 1.2)
        rect = pg.Rect(0, 0, size, size)
        rect.center = (int(self.cart_pos.x), int(self.cart_pos.y))
        return rect

    def _path_between(self, start: tuple[int, int], goal: tuple[int, int], forbid: set[tuple[int, int]] | None = None) -> list[tuple[int, int]]:
        """BFS on track graph, optionally avoiding forbidden tiles."""
        if start not in self.graph or goal not in self.graph:
            return []
        q: deque[tuple[int, int]] = deque([start])
        prev: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        blocked = forbid or set()
        while q:
            cur = q.popleft()
            if cur == goal:
                break
            for n in self.graph.get(cur, []):
                if n in blocked:
                    continue
                if n not in prev:
                    prev[n] = cur
                    q.append(n)
        if goal not in prev:
            return []
        path: list[tuple[int, int]] = []
        cur = goal
        while cur is not None:
            path.append(cur)
            cur = prev[cur]
        path.reverse()
        return path

    def _tile_center(self, tile: tuple[int, int]) -> tuple[float, float]:
        t = GameSettings.TILE_SIZE
        return (tile[0] * t + t / 2, tile[1] * t + t / 2)

    def _current_stop_index(self, tile: tuple[int, int]) -> int | None:
        for i, (sx, sy, _) in enumerate(self.stops):
            if tile == (sx, sy):
                return i
        return None

    def _nearest_stop_index(self, tile: tuple[int, int], max_dist: int = 2) -> int | None:
        best = None
        best_d = max_dist + 1
        for i, (sx, sy, _) in enumerate(self.stops):
            d = abs(tile[0] - sx) + abs(tile[1] - sy)
            if d < best_d:
                best_d = d
                best = i
        return best

    def _cart_stop_index(self, max_dist: int = 4) -> int | None:
        """Return nearest stop index to the cart (tolerates slight offsets)."""
        cart_tile = (
            int(self.cart_pos.x // GameSettings.TILE_SIZE),
            int(self.cart_pos.y // GameSettings.TILE_SIZE),
        )
        return self._nearest_stop_index(cart_tile, max_dist=max_dist)

    def _stop_track_tile(self, stop_idx: int) -> tuple[int, int]:
        """Return the closest railway tile for a given stop index."""
        if not (0 <= stop_idx < len(self.stops)):
            return (0, 0)
        sx, sy, _ = self.stops[stop_idx]
        snapped = self._closest_track((sx, sy)) or (sx, sy)
        return snapped

    def try_start(self, player) -> bool:
        """Start a ride if the player is standing on a stop on map3."""
        if self.active or self.game_manager.current_map_key != "map3.tmx":
            return False
        self._ensure_tracks()
        if not self.track_tiles:
            return False
        # Use player center for more reliable stop detection
        cx = player.position.x + GameSettings.TILE_SIZE / 2
        cy = player.position.y + GameSettings.TILE_SIZE / 2
        tile_x = int(cx // GameSettings.TILE_SIZE)
        tile_y = int(cy // GameSettings.TILE_SIZE)
        stop_idx = self._current_stop_index((tile_x, tile_y))
        if stop_idx is None:
            stop_idx = self._nearest_stop_index((tile_x, tile_y), max_dist=4)
            if stop_idx is None:
                return False
        cart_stop_idx = self._cart_stop_index(max_dist=4)
        if cart_stop_idx is None or cart_stop_idx != stop_idx:
            # Only allow starting when the cart is parked at this stop
            return False
        # Require player to actually be colliding with the parked cart
        cart_rect = self._cart_rect()
        player_rect = getattr(getattr(player, "animation", None), "rect", None)
        if player_rect is None:
            player_rect = pg.Rect(player.position.x, player.position.y, GameSettings.TILE_SIZE, GameSettings.TILE_SIZE)
        expand = max(8, GameSettings.TILE_SIZE // 2)
        if not cart_rect.inflate(expand, expand).colliderect(player_rect):
            return False
        dest_idx = (stop_idx + 1) % len(self.stops)
        start_tile = (tile_x, tile_y)
        dest_tile = (self.stops[dest_idx][0], self.stops[dest_idx][1])
        # Snap to nearest track tiles if stop tiles are off-track
        start_tile = self._closest_track(start_tile) or start_tile
        dest_tile = self._closest_track(dest_tile) or dest_tile
        if start_tile not in self.track_tiles:
            return False
        if dest_tile not in self.track_tiles:
            # Allow riding back to a stop even if its tile is off-track by snapping to nearest track again
            dest_tile = self._closest_track(dest_tile)
            if dest_tile is None or dest_tile not in self.track_tiles:
                return False
        raw_path = self._path_between(start_tile, dest_tile, forbid=None)
        if len(raw_path) < 2:
            return False
        centers = [self._tile_center(t) for t in raw_path]
        self.path = centers
        self.segment_idx = 0
        self.cart_pos = pg.Vector2(centers[0])
        self.cart_dir = pg.Vector2(centers[1][0] - centers[0][0], centers[1][1] - centers[0][1])
        if self.cart_dir.length_squared() > 0:
            self.cart_dir = self.cart_dir.normalize()
        self.active = True
        self._pending_dest_idx = dest_idx
        # Place player in the cart
        self._snap_player_to_cart(player)
        return True

    def _snap_player_to_cart(self, player) -> None:
        offset = pg.Vector2(-GameSettings.TILE_SIZE / 2, -GameSettings.TILE_SIZE / 2)
        player.position.x = self.cart_pos.x + offset.x
        player.position.y = self.cart_pos.y + offset.y
        player.animation.update_pos(player.position)
        # Align player facing with cart direction for immersion
        if abs(self.cart_dir.x) >= abs(self.cart_dir.y):
            player.direction = Direction.RIGHT if self.cart_dir.x >= 0 else Direction.LEFT
            player.animation.switch("right" if self.cart_dir.x >= 0 else "left")
        else:
            player.direction = Direction.DOWN if self.cart_dir.y >= 0 else Direction.UP
            player.animation.switch("down" if self.cart_dir.y >= 0 else "up")
        try:
            player._stop_footstep()
        except Exception:
            pass

    def update(self, dt: float, player) -> None:
        self._ensure_tracks()
        if not self.active:
            self._update_prompt(player)
            # Snap cart to parked stop center if not already aligned
            if self._pending_dest_idx is not None and 0 <= self._pending_dest_idx < len(self.stops):
                track_tile = self._stop_track_tile(self._pending_dest_idx)
                desired = pg.Vector2(self._tile_center(track_tile))
                if (self.cart_pos - desired).length_squared() > 1:
                    self.cart_pos = desired
                    self.cart_dir = pg.Vector2(1, 0)
            return
        if self.segment_idx >= len(self.path) - 1:
            self.active = False
            if self._pending_dest_idx is not None and 0 <= self._pending_dest_idx < len(self.stops):
                track_tile = self._stop_track_tile(self._pending_dest_idx)
                self.cart_pos = pg.Vector2(self._tile_center(track_tile))
                self.cart_dir = pg.Vector2(1, 0)
            self._update_prompt(player)
            return
        start = pg.Vector2(self.path[self.segment_idx])
        end = pg.Vector2(self.path[self.segment_idx + 1])
        direction = end - start
        dist = direction.length()
        if dist > 0:
            direction = direction.normalize()
        step = self.cart_speed * dt
        remaining = (end - self.cart_pos).length()
        if step >= remaining:
            self.cart_pos = end
            self.segment_idx += 1
        else:
            self.cart_pos += direction * step
        self.cart_dir = direction if direction.length_squared() > 0 else self.cart_dir
        self._snap_player_to_cart(player)
        self._update_prompt(player)

    def _update_prompt(self, player) -> None:
        """Show prompt when near a stop."""
        if self.active or self.game_manager.current_map_key != "map3.tmx":
            self.prompt = None
            return
        tile_x = int(player.position.x // GameSettings.TILE_SIZE)
        tile_y = int(player.position.y // GameSettings.TILE_SIZE)
        idx = self._current_stop_index((tile_x, tile_y))
        if idx is None:
            idx = self._nearest_stop_index((tile_x, tile_y), max_dist=4)
            if idx is None:
                self.prompt = None
                return
        cart_stop_idx = self._cart_stop_index(max_dist=4)
        if cart_stop_idx is None or cart_stop_idx != idx:
            self.prompt = None
            return
        cart_rect = self._cart_rect()
        player_rect = getattr(getattr(player, "animation", None), "rect", None)
        if player_rect is None:
            player_rect = pg.Rect(player.position.x, player.position.y, GameSettings.TILE_SIZE, GameSettings.TILE_SIZE)
        expand = max(8, GameSettings.TILE_SIZE // 2)
        if not cart_rect.inflate(expand, expand).colliderect(player_rect):
            self.prompt = None
            return
        dest_idx = (idx + 1) % len(self.stops)
        self.prompt = f"Press R to ride to {self.stops[dest_idx][2]}"

    def draw_cart(self, screen: pg.Surface, camera: PositionCamera, player, show_player: bool, force_horizontal: bool = False) -> None:
        """Draw the cart; optionally embed the player's top half when riding."""
        if not self._initialized:
            self._ensure_tracks()
        frame_v, frame_h = self._cart_frames  # first vertical, second horizontal
        cart_frame = frame_h if force_horizontal or abs(self.cart_dir.x) > abs(self.cart_dir.y) else frame_v
        cart_rect = cart_frame.get_rect()
        cart_rect.center = camera.transform_position(Position(self.cart_pos.x, self.cart_pos.y))
        # Nudge upward so wheels sit on the rail despite size
        cart_rect.centery -= int(GameSettings.TILE_SIZE * 0.2)
        screen.blit(cart_frame, cart_rect)

        if not show_player:
            return
        # Draw player inside cart; for vertical cart show top 60%, for horizontal show full height
        try:
            frames = player.animation.animations[player.animation.cur_row]
            idx = int((player.animation.accumulator / player.animation.loop) * player.animation.n_keyframes) % player.animation.n_keyframes
            frame = frames[idx]
            show_h = int(frame.get_height() * 0.6)
            top = frame.subsurface(pg.Rect(0, 0, frame.get_width(), show_h))
            top_rect = top.get_rect(center=cart_rect.center)
            # Raise player for vertical; slightly lower for horizontal
            if cart_frame is frame_v:
                top_rect.centery -= cart_rect.height // 3
            else:
                top_rect.centery -= cart_rect.height // 4
            screen.blit(top, top_rect)
        except Exception:
            pass

    def draw_prompt(self, screen: pg.Surface) -> None:
        if not self.prompt:
            return
        surf = self._font.render(self.prompt, True, (255, 255, 255))
        bg = pg.Surface((surf.get_width() + 10, surf.get_height() + 6), pg.SRCALPHA)
        bg.fill((0, 0, 0, 160))
        bg.blit(surf, (5, 3))
        screen.blit(bg, (16, 16))

class GameScene(Scene):
    game_manager: GameManager
    online_manager: OnlineManager | None
    sprite_online: Sprite
    setting_button: Button
    backpack_button: Button
    setting_overlay: GameOverlay
    backpack_overlay: GameOverlay

    def __init__(self):
        super().__init__()
        # Game Manager
        manager = GameManager.load("saves/game0.json")
        if manager is None:
            Logger.error("Failed to load game manager")
            exit(1)
        self.game_manager = manager
        
        # Online Manager
        if GameSettings.IS_ONLINE:
            self.online_manager = OnlineManager()
            self.chat_overlay = ChatOverlay(
                send_callback=self.online_manager.send_chat,
                get_messages=self.online_manager.get_recent_chat
            )
        else:
            self.online_manager = None
            self.chat_overlay = None
        self.sprite_online = Sprite("ingame_ui/options1.png", (GameSettings.TILE_SIZE, GameSettings.TILE_SIZE))
        self._online_anims: dict[int, Animation] = {}
        self._online_last: dict[int, tuple[float, float]] = {}
        self._online_last_move: dict[int, float] = {}
        self._chat_bubbles: dict[int, tuple[str, float]] = {}
        self._chat_last_id = 0
        self._bubble_font = pg.font.SysFont("consolas", 18)
        # Reward overlay fonts
        self._reward_title_font = FontFactory.get(32)
        self._reward_entry_font = FontFactory.get(24)
        self._reward_small_font = FontFactory.get(20)
        self._animated_props: list = []
        self._animated_props_map: str | None = None
        self.audio_muted = GameSettings.MUTED
        self.save_path = "saves/game0.json"
        px, py = GameSettings.SCREEN_WIDTH // 2, GameSettings.SCREEN_HEIGHT * 3 // 4
        overlay_width, overlay_height = 420, 320
        overlay_x = GameSettings.SCREEN_WIDTH // 2 - overlay_width // 2
        overlay_y = GameSettings.SCREEN_HEIGHT // 2 - overlay_height // 2
        self.setting_overlay = GameOverlay(
            overlay_x, overlay_y, overlay_width, overlay_height, title="Settings"
        )
        slider_width = overlay_width - 140
        slider_x = overlay_x + 70
        slider_y = overlay_y + 120
        self.setting_slider = Slider(
            slider_x, slider_y, slider_width, 0, 100, GameSettings.AUDIO_VOLUME * 100, "Volume",
            lambda value: sound_manager.set_master_volume(max(0.0, min(1.0, value / 100.0)))
        )
        self.mute_checkbox = Checkbox(
            slider_x, overlay_y + 150, 28, "Mute Audio", GameSettings.MUTED, self._toggle_overlay_mute
        )
        button_y = overlay_y + overlay_height - 110
        button_size = 90
        spacing = 20
        center_x = overlay_x + overlay_width // 2
        self.save_button = Button(
            "UI/button_save.png", "UI/button_save_hover.png",
            center_x - spacing - button_size, button_y, button_size, button_size,
            self._save_game
        )
        self.load_button = Button(
            "UI/button_load.png", "UI/button_load_hover.png",
            center_x + spacing, button_y, button_size, button_size,
            self._load_game
        )
        self.setting_overlay.set_components([
            self.mute_checkbox,
            self.setting_slider,
            self.save_button,
            self.load_button
        ])

        backpack_width, backpack_height = 560, 380
        backpack_x = GameSettings.SCREEN_WIDTH // 2 - backpack_width // 2
        backpack_y = GameSettings.SCREEN_HEIGHT // 2 - backpack_height // 2
        self.backpack_overlay = GameOverlay(
            backpack_x, backpack_y, backpack_width, backpack_height, title="Backpack"
        )
        panel_rect = pg.Rect(
            backpack_x + 20,
            backpack_y + 60,
            backpack_width - 40,
            backpack_height - 80
        )
        self.backpack_panel = BackpackPanel(
            self.game_manager.bag,
            panel_rect,
            on_monster_select=self._select_monster
        )
        self.backpack_overlay.set_components([self.backpack_panel])
        spawn = self.game_manager.current_map.spawn
        self.setting_button = Button(
            "UI/button_setting.png", "UI/button_setting_hover.png",
            px + 550, py-500, 50, 50,
            self._open_setting_overlay
        )
        self.backpack_button = Button(
            "UI/button_backpack.png", "UI/button_backpack_hover.png",
            px + 500, py-500, 50, 50,
            self._open_backpack_overlay
        )
        self.wild_manager = WildEncounterManager()
        self.just_battled = False
        self.shop_overlay = ShopOverlay(self.game_manager.bag)
        self.heal_overlay = HealOverlay(self.game_manager.bag)
        self.tai_xiu_overlay = TaiXiuOverlay(self.game_manager.bag)
        self.slot_overlay = SlotMachineOverlay(self.game_manager.bag)
        self.mini_map = MiniMap()
        self.nav_overlay = NavigationOverlay(lambda: self.game_manager.nav_places)
        self.nav_path: list[NavNode] = []
        self._nav_arrow = pg.image.load("assets/images/UI/raw/UI_Flat_IconArrow01a.png").convert_alpha()
        # Snow effect (used on map2)
        self._snow_particles: list[dict[str, float]] = []
        try:
            from src.core.services import resource_manager as _rm
            self._snow_image = _rm.get_image("particals/png_particle_snow.png")
        except Exception:
            self._snow_image = None
        self._snow_target_count = 260
        # Navigation auto-walk
        self.nav_walk_active = False
        self.nav_walk_index = 0
        self._chat_blocking_input = False
        # PvP helper
        self._pending_battle_target = None
        self._pvp_hint: tuple[str, float] | None = None
        self._battle_prompt: dict | None = None  # {"from": id, "party": [...]}
        self._last_battle_request_time = 0.0
        self._battle_prompt_btns: dict[str, pg.Rect] = {}
        # Reward overlay after trainer battles
        self.reward_overlay_visible = False
        self.reward_data: dict[str, object] | None = None
        self.reward_granted = False
        self._reward_bgm_paused = False
        self._reward_overlay_delay: float = 0.0
        self._reward_jingle = None
        # Catch overlay (reuse evolution overlay style)
        self.catch_overlay = EvolutionOverlay()
        self.caught_mon: dict | None = None
        self._reward_bgm_paused = False
        self._catch_jingle_delay: float = 0.0
        # Railway (map3) system
        self.railway = RailwaySystem(self.game_manager)
        self._catch_bgm_paused = False
        self._catch_jingle = None
        
    @override
    def enter(self) -> None:
        sound_manager.play_bgm("RBY 103 Pallet Town.ogg")
        if self.online_manager:
            self.online_manager.enter()
        
    @override
    def exit(self) -> None:
        pass
        
    @override
    def update(self, dt: float):
        # Handle pending reward overlay before other updates
        if self.reward_data and not self.reward_overlay_visible and self._reward_overlay_delay > 0:
            self._reward_overlay_delay = max(0.0, self._reward_overlay_delay - dt)
            if self._reward_overlay_delay == 0:
                try:
                    sound_manager.pause_all()
                    self._reward_bgm_paused = True
                    self._reward_jingle = sound_manager.play_sound(
                        "winning.MP3", volume=min(1.0, GameSettings.AUDIO_VOLUME)
                    )
                except Exception:
                    self._reward_bgm_paused = False
                self.reward_overlay_visible = True
        if self.reward_overlay_visible:
            confirm = (
                input_manager.key_pressed(pg.K_SPACE)
                or input_manager.key_pressed(pg.K_RETURN)
                or input_manager.mouse_pressed(1)
            )
            if confirm:
                if not self.reward_granted:
                    self._grant_reward()
                    self.reward_granted = True
                self.reward_overlay_visible = False
                self.reward_data = None
                self._reward_overlay_delay = 0.0
                if self._reward_jingle:
                    try:
                        self._reward_jingle.stop()
                    except Exception:
                        pass
                    self._reward_jingle = None
                if getattr(self, "_reward_bgm_paused", False):
                    try:
                        sound_manager.resume_all()
                    finally:
                        self._reward_bgm_paused = False
            return
        if self._catch_jingle_delay > 0.0 and not self._catch_jingle:
            self._catch_jingle_delay = max(0.0, self._catch_jingle_delay - dt)
            if self._catch_jingle_delay == 0.0:
                self._play_wild_victory_jingle()
        if self.catch_overlay.visible:
            confirm = (
                input_manager.key_pressed(pg.K_SPACE)
                or input_manager.key_pressed(pg.K_RETURN)
                or input_manager.mouse_pressed(1)
            )
            if confirm:
                self.catch_overlay.hide()
                self.caught_mon = None
                self._stop_wild_victory_jingle()
            return
        # Check if there is assigned next scene
        self.game_manager.try_switch_map()
        
        overlay_active = self.setting_overlay.is_appear or self.backpack_overlay.is_appear
        shop_active = self.shop_overlay.visible or self.tai_xiu_overlay.visible or self.slot_overlay.visible or self.heal_overlay.visible
        if self.heal_overlay.visible:
            # Suppress world hints while heal overlay is up
            self.shop_overlay.set_hint(None)
        self.mute_checkbox.checked = GameSettings.MUTED
        # Always tick map animations so animated tiles play even when overlays are up
        try:
            if self.game_manager.current_map:
                self.game_manager.current_map.update(dt)
        except Exception:
            pass

        # Chat toggle and processing first so input gating works this frame
        if self.chat_overlay:
            if input_manager.key_pressed(pg.K_t) and not self.chat_overlay.is_open:
                self.chat_overlay.open()
            self.chat_overlay.update(dt)
            self._chat_blocking_input = self.chat_overlay.is_open
        else:
            self._chat_blocking_input = False
        # Update railway prompt/ride
        if self.game_manager.player:
            self.railway.update(dt, self.game_manager.player)

        # Update player and other data
        chat_blocking_input = self._chat_blocking_input

        if not overlay_active and not shop_active:
            # Hot reload current map TMX (for editor changes) with F5
            if input_manager.key_pressed(pg.K_F5):
                if input_manager.key_down(pg.K_LSHIFT) or input_manager.key_down(pg.K_RSHIFT):
                    self.game_manager.reload_all_maps()
                else:
                    self.game_manager.reload_current_map()
            if self.game_manager.player:
                if not chat_blocking_input and input_manager.key_pressed(pg.K_b) and self.online_manager and not self._battle_prompt:
                    near_id = self._nearest_online_player(self.online_manager.get_list_players())
                    if near_id is not None:
                        now = time.time()
                        if now - self._last_battle_request_time > 1.0:
                            party = list(self.game_manager.bag.monsters)
                            sent = self.online_manager.send_battle_request(near_id, party)
                            # Send our team to the server for authoritative setup
                            self.online_manager.send_battle_team(near_id, party)
                            self._last_battle_request_time = now
                            if sent:
                                self._pvp_hint = (f"Battle request sent to player {near_id}", time.time() + 2.5)
                                Logger.info(f"PvP: sent request to {near_id}")
                            else:
                                self._pvp_hint = ("Failed to send battle request", time.time() + 2.5)
                                Logger.warning("PvP: send request failed")
                        else:
                            Logger.info("PvP: throttled request, wait a moment")
                    else:
                        self._pvp_hint = ("No online players to battle", time.time() + 2.5)
                        Logger.info("PvP: no online target")
                # Accept/decline prompt controls
                if self._battle_prompt:
                    clicked_yes = False
                    clicked_no = False
                    if input_manager.mouse_pressed(1):
                        mx, my = input_manager.mouse_pos
                        if self._battle_prompt_btns.get("yes", pg.Rect(0, 0, 0, 0)).collidepoint(mx, my):
                            clicked_yes = True
                        if self._battle_prompt_btns.get("no", pg.Rect(0, 0, 0, 0)).collidepoint(mx, my):
                            clicked_no = True
                    if input_manager.key_pressed(pg.K_y):
                        clicked_yes = True
                    if input_manager.key_pressed(pg.K_n):
                        clicked_no = True
                    if clicked_yes:
                        from_id = self._battle_prompt.get("from")
                        their_party = self._battle_prompt.get("party", [])
                        if self.online_manager:
                            party = list(self.game_manager.bag.monsters)
                            self.online_manager.send_battle_accept(from_id, party)
                            # provide team for server
                            self.online_manager.send_battle_team(from_id, party)
                            Logger.info(f"PvP: accepted request from {from_id}")
                        self._battle_prompt = None
                        self._battle_prompt_btns = {}
                    elif clicked_no:
                        self._pvp_hint = ("Declined battle", time.time() + 2.0)
                        Logger.info("PvP: declined request")
                        self._battle_prompt = None
                        self._battle_prompt_btns = {}
                if not chat_blocking_input:
                    # Railway ride overrides normal movement
                    if self.railway.active:
                        pass
                    else:
                        if self.game_manager.current_map_key == "map3.tmx" and input_manager.key_pressed(pg.K_r):
                            if self.railway.try_start(self.game_manager.player):
                                self.nav_walk_active = False
                        if self.nav_walk_active:
                            self._update_nav_walk(dt)
                        else:
                            self.game_manager.player.update(dt)
                        self.wild_manager.try_trigger(self)
                        # Shop interaction
                        self.shop_overlay.set_hint(None)
                        hint_set = False
                        player_rect = self.game_manager.player.animation.rect if self.game_manager.player else None
                        for npc in self.game_manager.current_shop_npcs:
                            if player_rect and npc.animation.rect.colliderect(player_rect):
                                self.shop_overlay.set_hint("Welcome to Bill Laden Shop")
                                if input_manager.key_pressed(pg.K_SPACE):
                                    self.shop_overlay.open()
                                hint_set = True
                                break
                        for npc in self.game_manager.current_heal_npcs:
                            if player_rect and npc.animation.rect.colliderect(player_rect):
                                if not self.heal_overlay.healing_mon:
                                    self.shop_overlay.set_hint("Press SPACE to heal Pokemon")
                                else:
                                    self.shop_overlay.set_hint(None)
                                if input_manager.key_pressed(pg.K_SPACE) and not self.heal_overlay.healing_mon:
                                    self.heal_overlay.open()
                                hint_set = True
                                break
                # Gamble/slot/evo interactions (guard with hint_set initialization)
                hint_set = 'hint_set' in locals() and hint_set
                if not hint_set:
                    for gnpc in self.game_manager.current_gamble_npcs:
                        if player_rect and gnpc.animation.rect.colliderect(player_rect):
                            self.shop_overlay.set_hint("Welcome to the Tai Xiu Table")
                            if input_manager.key_pressed(pg.K_SPACE):
                                self.tai_xiu_overlay.open()
                            hint_set = True
                            break
                if not hint_set and "evo center" in self.game_manager.current_map.path_name and player_rect:
                    tile_size = GameSettings.TILE_SIZE
                    evo_tiles = [(12, 22), (13, 22)]
                    for tx, ty in evo_tiles:
                        rect = pg.Rect(tx * tile_size, ty * tile_size, tile_size, tile_size)
                        if rect.colliderect(player_rect) or rect.collidepoint(player_rect.center):
                            self.shop_overlay.set_hint(None)
                            if input_manager.key_pressed(pg.K_SPACE):
                                scene_manager.change_scene("evolution")
                            hint_set = True
                            break
                if not hint_set and self.game_manager.current_map.path_name.endswith("shop1.tmx") and player_rect:
                    tile_size = GameSettings.TILE_SIZE
                    slot_tiles = [(22, 11), (22, 12), (22, 13)]
                    for tx, ty in slot_tiles:
                        rect = pg.Rect(tx * tile_size, ty * tile_size, tile_size, tile_size).inflate(4, 4)
                        if rect.colliderect(player_rect) or rect.collidepoint(player_rect.center):
                            self.shop_overlay.set_hint("Press SPACE to use the slot machine")
                            if input_manager.key_pressed(pg.K_SPACE):
                                self.slot_overlay.open()
                            hint_set = True
                            break
                if not hint_set and self.game_manager.current_map.path_name.endswith("shop2.tmx") and player_rect:
                    tile_size = GameSettings.TILE_SIZE
                    slot_tiles = [(2, 10), (2, 11), (2, 12)]
                    for tx, ty in slot_tiles:
                        rect = pg.Rect(tx * tile_size, ty * tile_size, tile_size, tile_size).inflate(4, 4)
                        if rect.colliderect(player_rect) or rect.collidepoint(player_rect.center):
                            self.shop_overlay.set_hint("Press SPACE to use the slot machine")
                            if input_manager.key_pressed(pg.K_SPACE):
                                self.slot_overlay.open()
                            hint_set = True
                            break
                if not hint_set and self.game_manager.current_map.path_name.endswith("shop3.tmx") and player_rect:
                    tile_size = GameSettings.TILE_SIZE
                    slot_tiles = [(27, 10), (27, 11), (27, 12)]
                    for tx, ty in slot_tiles:
                        rect = pg.Rect(tx * tile_size, ty * tile_size, tile_size, tile_size).inflate(4, 4)
                        if rect.colliderect(player_rect) or rect.collidepoint(player_rect.center):
                            self.shop_overlay.set_hint("Press SPACE to use the slot machine")
                            if input_manager.key_pressed(pg.K_SPACE):
                                self.slot_overlay.open()
                            hint_set = True
                            break
            for enemy in self.game_manager.current_enemy_trainers:
                if getattr(enemy, "defeated", False):
                    continue
                enemy.update(dt)
            for npc in self.game_manager.current_shop_npcs:
                npc.update(dt)
            for gnpc in self.game_manager.current_gamble_npcs:
                gnpc.update(dt)
            for hnpc in self.game_manager.current_heal_npcs:
                hnpc.update(dt)
        elif shop_active:
            self.shop_overlay.update(dt)
            self.tai_xiu_overlay.update(dt)
            self.slot_overlay.update(dt)
        self.heal_overlay.update(dt)
        self.setting_button.update(dt)
        self.backpack_button.update(dt)
        if not chat_blocking_input:
            if input_manager.key_pressed(pg.K_m):
                self.mini_map.toggle_fullscreen()
            if input_manager.key_pressed(pg.K_n):
                if self.nav_overlay.visible:
                    self.nav_overlay.close()
                else:
                    self.nav_overlay.open()
        if not shop_active and not chat_blocking_input:
            self.mini_map.handle_input(input_manager.mouse_pos, input_manager.mouse_pressed(1), input_manager.key_pressed(pg.K_ESCAPE))
        # Navigation overlay
        action, payload = self.nav_overlay.update(dt)
        if action == "navigate" and payload:
            dest_name, dest_map_key, dest_pos = payload
            player = self.game_manager.player
            if player:
                path = self.game_manager.pathfinder.find_path(
                    self.game_manager.current_map_key,
                    player.position,
                    dest_map_key,
                    dest_pos
                )
                self.nav_path = path or []
                self.nav_overlay.close()
                self.nav_walk_active = bool(self.nav_path)
                self.nav_walk_index = 0
        # Snow update only on map2
        if self.game_manager.current_map_key == "map2.tmx":
            self._update_snow(dt)
        else:
            self._snow_particles.clear()
        # Animated props for current map
        self._ensure_animated_props()
        for prop in self._animated_props:
            try:
                prop.update(dt)
            except Exception:
                pass

        # Update chat bubbles from chat log
        if self.online_manager:
            try:
                msgs = self.online_manager.get_recent_chat(200)
                max_id = self._chat_last_id
                now_ts = time.time()
                for m in msgs:
                    mid = int(m.get("id", 0))
                    if mid <= self._chat_last_id:
                        continue
                    sender = int(m.get("from", -1))
                    text = str(m.get("text", ""))
                    if text and sender >= 0:
                        self._chat_bubbles[sender] = (text, now_ts + 5.0)
                    if mid > max_id:
                        max_id = mid
                self._chat_last_id = max_id
            except Exception:
                pass

        # Update others
        self.game_manager.bag.update(dt)
        
        if self.game_manager.player is not None and self.online_manager is not None:
            _ = self.online_manager.update(
                self.game_manager.player.position.x, 
                self.game_manager.player.position.y,
                self.game_manager.current_map.path_name,
                self.game_manager.player.direction.name.lower()
            )
            self._update_online_anims(dt)
            self._handle_battle_events()
            # Let battle scene consume states if active
            battle_scene = scene_manager.get_scene("battle")
            if not battle_scene or not getattr(battle_scene, "active", False):
                self._handle_battle_states()
        
        self.setting_overlay.update(dt)
        self.backpack_overlay.update(dt)
        self.wild_manager.update(dt)

    @override
    def draw(self, screen: pg.Surface):        
        if self.game_manager.player:
            camera = self.game_manager.player.camera
            self.game_manager.current_map.draw(screen, camera)
            if self.game_manager.current_map_key == "map2.tmx":
                self._draw_snow(screen)
            for prop in self._animated_props:
                try:
                    prop.draw(screen, camera)
                except Exception:
                    pass
            if self.railway.active:
                self.railway.draw_cart(screen, camera, self.game_manager.player, show_player=True)
            else:
                self.game_manager.player.draw(screen, camera)
                if self.game_manager.current_map_key == "map3.tmx":
                    # Show idle cart parked at the Gym stop (horizontal frame)
                    self.railway.draw_cart(screen, camera, self.game_manager.player, show_player=False, force_horizontal=True)
        else:
            camera = PositionCamera(0, 0)
            self.game_manager.current_map.draw(screen, camera)
        # Navigation path arrows (current map only)
        if self.nav_path:
            tile_size = GameSettings.TILE_SIZE
            # Player center for distance checks
            if self.game_manager.player and self.game_manager.player.animation:
                p_cx, p_cy = self.game_manager.player.animation.rect.center
            elif self.game_manager.player:
                p_cx = self.game_manager.player.position.x + tile_size / 2
                p_cy = self.game_manager.player.position.y + tile_size / 2
            else:
                p_cx = p_cy = 0
            goal = self.nav_path[-1]
            goal_px = goal.x * tile_size + tile_size / 2
            goal_py = goal.y * tile_size + tile_size / 2
            player_dist_to_goal = math.hypot(p_cx - goal_px, p_cy - goal_py)
            # Clear path when destination reached on same map
            if (
                goal.map_key == self.game_manager.current_map_key
                and player_dist_to_goal <= tile_size * 0.5
            ):
                self.nav_path = []
                self.nav_walk_active = False
                self.nav_walk_index = 0
            else:
                for i in range(len(self.nav_path) - 1):
                    a = self.nav_path[i]
                    b = self.nav_path[i + 1]
                    # Skip segments already passed
                    if i < self.nav_walk_index:
                        continue
                    if a.map_key != self.game_manager.current_map_key or b.map_key != self.game_manager.current_map_key:
                        continue
                    ax = a.x * tile_size + tile_size // 2
                    ay = a.y * tile_size + tile_size // 2
                    bx = b.x * tile_size + tile_size // 2
                    by = b.y * tile_size + tile_size // 2
                    dx, dy = bx - ax, by - ay
                    angle = 0
                    arrow_dir = None
                    if abs(dx) > abs(dy):
                        arrow_dir = "right" if dx > 0 else "left"
                        angle = 0 if dx > 0 else 180
                    else:
                        arrow_dir = "down" if dy > 0 else "up"
                        angle = -90 if dy > 0 else 90
                    rotated = pg.transform.rotate(self._nav_arrow, angle)
                    mid_x = (ax + bx) / 2
                    mid_y = (ay + by) / 2
                    r = rotated.get_rect(center=camera.transform_position(Position(mid_x, mid_y)))
                    screen.blit(rotated, r)
        for npc in self.game_manager.current_shop_npcs:
            npc.draw(screen, camera)
        for npc in self.game_manager.current_heal_npcs:
            npc.draw(screen, camera)
        for gnpc in self.game_manager.current_gamble_npcs:
            gnpc.draw(screen, camera)
        for enemy in self.game_manager.current_enemy_trainers:
            if getattr(enemy, "defeated", False):
                continue
            enemy.draw(screen, camera)
        # Show boss encounter hint when detected
        boss_msg = None
        for enemy in self.game_manager.current_enemy_trainers:
            if getattr(enemy, "defeated", False):
                continue
            if getattr(enemy, "detected", False) and getattr(enemy, "detection_message", None):
                boss_msg = enemy.detection_message
                break
        if boss_msg:
            hint = self._small_hint(boss_msg)
            pos_x = (GameSettings.SCREEN_WIDTH - hint.get_width()) // 2
            pos_y = GameSettings.SCREEN_HEIGHT - hint.get_height() - 32
            screen.blit(hint, (pos_x, pos_y))
        # Chat bubbles above players (local + online)
        self._draw_chat_bubbles(screen, camera)

        # Online players (draw with world entities, below minimap/overlays)
        if self.online_manager and self.game_manager.player:
            list_online = self.online_manager.get_list_players()
            for player in list_online:
                if player["map"] == self.game_manager.current_map.path_name:
                    cam = self.game_manager.player.camera
                    pos = cam.transform_position_as_position(Position(player["x"], player["y"]))
                    anim = self._get_online_anim(player.get("id"), player.get("dir", "down"))
                    anim.rect.topleft = (pos.x, pos.y)
                    anim.draw(screen)
            # Show battle hint when close
            near_id = self._nearest_online_player(list_online)
            if near_id is not None:
                msg = f"Press B to battle player {near_id}"
                hint = self._small_hint(msg)
                screen.blit(hint, (10, 10))
        if self._pvp_hint:
            text, expiry = self._pvp_hint
            if time.time() < expiry:
                hint = self._small_hint(text)
                screen.blit(hint, (10, 34))
            else:
                self._pvp_hint = None
        if self._battle_prompt:
            self._draw_battle_prompt(screen)

        self.game_manager.bag.draw(screen)

        # Mini-map should sit under overlays but above world entities
        self.mini_map.draw(screen, self.game_manager)
        
        self.setting_button.draw(screen)
        self.backpack_button.draw(screen)
        self.setting_overlay.draw(screen)
        self.backpack_overlay.draw(screen)
        self.nav_overlay.draw(screen)
        self.shop_overlay.draw(screen)
        self.heal_overlay.draw(screen)
        self.tai_xiu_overlay.draw(screen)
        self.slot_overlay.draw(screen)
        if not (self.tai_xiu_overlay.visible or self.slot_overlay.visible):
            self.shop_overlay.draw_hint_world(screen)
        if self.chat_overlay:
            self.chat_overlay.draw(screen)
        if self.reward_overlay_visible:
            self._draw_reward_overlay(screen)
        self.railway.draw_prompt(screen)
        if self.catch_overlay.visible:
            self.catch_overlay.draw(screen)

    def _open_setting_overlay(self) -> None:
        self.setting_slider.set_value(GameSettings.AUDIO_VOLUME * 100, fire_callback=False)
        self.backpack_overlay.change_appear(False)
        self.setting_overlay.change_appear(True)

    def _open_backpack_overlay(self) -> None:
        self.setting_overlay.change_appear(False)
        self.backpack_overlay.change_appear(True)

    def _get_online_anim(self, pid: int, dir_name: str) -> Animation:
        anim = self._online_anims.get(pid)
        if anim is None:
            anim = Animation("character/ow1.png", ["down", "left", "right", "up"], 4, (GameSettings.TILE_SIZE, GameSettings.TILE_SIZE))
            self._online_anims[pid] = anim
        dir_map = {
            "left": "left",
            "right": "right",
            "up": "up",
            "down": "down"
        }
        anim.switch(dir_map.get(dir_name, "down"))
        return anim

    def _update_online_anims(self, dt: float) -> None:
        """Advance other players' animations only while they are moving (idle after ~0.2s)."""
        if not self.online_manager:
            return
        players = self.online_manager.get_list_players()
        prev = self._online_last
        new_prev: dict[int, tuple[float, float]] = {}
        now = time.time()
        for p in players:
            pid = p.get("id")
            if pid is None:
                continue
            x = float(p.get("x", 0.0))
            y = float(p.get("y", 0.0))
            dir_name = str(p.get("dir", "down"))
            anim = self._get_online_anim(pid, dir_name)
            was = prev.get(pid)
            moving = False
            if was:
                dx = x - was[0]
                dy = y - was[1]
                moving = abs(dx) > 0.1 or abs(dy) > 0.1
            if moving:
                anim.update(dt)
                self._online_last_move[pid] = now
            else:
                last_mv = self._online_last_move.get(pid, 0)
                if now - last_mv > 0.2:
                    anim.accumulator = 0.0  # freeze on first frame for idle
            new_prev[pid] = (x, y)
        self._online_last = new_prev

    def _nearest_online_player(self, players: list[dict]) -> int | None:
        if not self.game_manager.player:
            return None
        px, py = self.game_manager.player.position.x, self.game_manager.player.position.y
        tile = GameSettings.TILE_SIZE
        best = None
        best_dist = float("inf")
        for p in players:
            if p.get("map") != self.game_manager.current_map.path_name:
                continue
            dx = p.get("x", 0) - px
            dy = p.get("y", 0) - py
            dist = abs(dx) + abs(dy)
            if dist < best_dist:
                best_dist = dist
                best = p.get("id")
        if best is None and players:
            # fallback: pick the first player overall
            best = players[0].get("id")
        return best

    def _small_hint(self, text: str) -> pg.Surface:
        font = pg.font.SysFont("consolas", 20)
        surf = font.render(text, True, (255, 255, 255))
        bg = pg.Surface((surf.get_width() + 10, surf.get_height() + 6), pg.SRCALPHA)
        bg.fill((0, 0, 0, 140))
        bg.blit(surf, (5, 3))
        return bg

    def _frames_from_sheet(self, sheet_path: str, tile_w: int, tile_h: int, columns: int, tile_ids: list[int], scale_to: tuple[int, int]) -> list[pg.Surface]:
        frames = []
        try:
            sheet = resource_manager.get_image(sheet_path)
            for tid in tile_ids:
                row = tid // columns
                col = tid % columns
                rect = pg.Rect(col * tile_w, row * tile_h, tile_w, tile_h)
                surf = pg.Surface((tile_w, tile_h), pg.SRCALPHA)
                surf.blit(sheet, (0, 0), rect)
                if scale_to:
                    surf = pg.transform.smoothscale(surf, scale_to)
                frames.append(surf)
        except Exception:
            return []
        return frames

    def _ensure_animated_props(self) -> None:
        """Build animated map props for maps that need them."""
        cur = getattr(self.game_manager, "current_map_key", None)
        if cur == self._animated_props_map:
            return
        from src.sprites import AnimatedTimeBasedSprite
        self._animated_props_map = cur
        self._animated_props = []
        if cur is None:
            return
        tile = GameSettings.TILE_SIZE
        if "evo center" in cur:
            # Light bulb animation from tileset sheet (8 frames, 16x16)
            frames = self._frames_from_sheet(
                "assets/maps/spriteSheet_lightBulbSmallAnimation_16x16.png",
                16,
                16,
                columns=8,
                tile_ids=list(range(8)),
                scale_to=(tile, tile),
            )
            if frames:
                for (tx, ty) in [(4, 5), (27, 6), (31, 6)]:
                    anim = AnimatedTimeBasedSprite(
                        frames=frames,
                        frame_durations_ms=[100] * len(frames),
                    )
                    anim.set_pos(tx * tile, ty * tile)
                    self._animated_props.append(anim)
        elif cur == "dungeon.tmx":
            # Liquid tile animation from dungeon water sheet (per TSX tile 47)
            liquid_ids = [32, 32, 33, 36, 38, 42, 39, 40, 41, 32, 33, 34, 35, 36]
            frames = self._frames_from_sheet(
                "assets/maps/spriteSheet_tiledLiquids_16x16.png",
                16,
                16,
                columns=16,
                tile_ids=liquid_ids,
                scale_to=(tile, tile),
            )
            if frames:
                for (tx, ty) in [(18, 24), (16, 24)]:
                    anim = AnimatedTimeBasedSprite(
                        frames=frames,
                        frame_durations_ms=[100] * len(frames),
                    )
                    anim.set_pos(tx * tile, ty * tile)
                    self._animated_props.append(anim)

    def _draw_battle_prompt(self, screen: pg.Surface) -> None:
        if not self._battle_prompt:
            return
        sw, sh = screen.get_size()
        w, h = 520, 140
        x = sw // 2 - w // 2
        y = sh // 2 - h // 2
        overlay = pg.Surface((w, h), pg.SRCALPHA)
        overlay.fill((0, 0, 0, 200))
        pg.draw.rect(overlay, (255, 255, 255), overlay.get_rect(), width=2, border_radius=12)
        fid = self._battle_prompt.get("from", "?")
        font = pg.font.SysFont("consolas", 24)
        t1 = font.render(f"Player {fid} challenged you!", True, (255, 255, 255))
        overlay.blit(t1, (20, 20))
        # Buttons
        btn_w, btn_h = 120, 40
        yes_rect = pg.Rect((w // 2 - btn_w - 20, h - btn_h - 20), (btn_w, btn_h))
        no_rect = pg.Rect((w // 2 + 20, h - btn_h - 20), (btn_w, btn_h))
        pg.draw.rect(overlay, (60, 150, 80), yes_rect, border_radius=10)
        pg.draw.rect(overlay, (180, 60, 60), no_rect, border_radius=10)
        ytxt = font.render("Yes", True, (255, 255, 255))
        ntxt = font.render("No", True, (255, 255, 255))
        overlay.blit(ytxt, ytxt.get_rect(center=yes_rect.center))
        overlay.blit(ntxt, ntxt.get_rect(center=no_rect.center))
        # Save button rects in screen space for click detection
        self._battle_prompt_btns["yes"] = pg.Rect(x + yes_rect.x, y + yes_rect.y, yes_rect.width, yes_rect.height)
        self._battle_prompt_btns["no"] = pg.Rect(x + no_rect.x, y + no_rect.y, no_rect.width, no_rect.height)
        screen.blit(overlay, (x, y))

    def _handle_battle_events(self) -> None:
        if not self.online_manager or not self.game_manager.player:
            return
        events = self.online_manager.poll_battle_events()
        for ev in events:
            etype = ev.get("type")
            if etype == "battle_request":
                from_id = ev.get("from")
                their_party = ev.get("party", [])
                self._battle_prompt = {"from": from_id, "party": their_party}
                self._pvp_hint = (f"Battle request from player {from_id}", time.time() + 2.5)
            elif etype == "battle_accept":
                from_id = ev.get("from")
                their_party = ev.get("party", [])
                self._pvp_hint = (f"Battle accepted by player {from_id}", time.time() + 2.5)

    def _handle_battle_states(self) -> None:
        if not self.online_manager:
            return
        states = self.online_manager.poll_battle_states()
        if not states:
            return
        my_id = getattr(self.online_manager, "player_id", -1)
        for st in states:
            state = st.get("state", {})
            pids = st.get("pids", [])
            if my_id < 0 or my_id not in pids or not state:
                continue
            my_index = pids.index(my_id)
            peer_id = pids[1 - my_index] if len(pids) == 2 else None
            battle_scene = scene_manager.get_scene("battle")
            if not battle_scene:
                continue
            # If battle not started yet, spin up a trainer battle shell
            if not getattr(battle_scene, "active", False):
                dummy_enemy = type("PvpEnemy", (), {})()
                dummy_enemy.sprite_index = 1
                dummy_enemy.max_tiles = 3
                dummy_enemy.name = f"Player {peer_id}" if peer_id is not None else "Player"
                dummy_enemy.element = None
                started = battle_scene.start_trainer_battle(dummy_enemy)
                if started:
                    battle_scene.set_pvp(peer_id=peer_id or 0, host=False, authoritative=True, local_index=my_index)
                    scene_manager.change_scene("battle")
            try:
                battle_scene.apply_pvp_state(state, my_index=my_index)
            except Exception as exc:
                Logger.warning(f"apply_pvp_state failed: {exc}")

    def _start_pvp_battle(self, other_id: int, opponent_party: list[dict]) -> None:
        battle_scene = scene_manager.get_scene("battle")
        if not battle_scene:
            return
        enemy_sprite_idx = 1
        enemy_name = f"Player {other_id}"
        enemy_hp = 100
        enemy_element = None
        if opponent_party:
            first = opponent_party[0]
            enemy_name = first.get("name", enemy_name)
            enemy_hp = first.get("hp", enemy_hp)
            enemy_element = first.get("element")
            sp = first.get("sprite_path", "")
            digits = "".join(ch for ch in sp if ch.isdigit())
            if digits:
                try:
                    enemy_sprite_idx = int(digits)
                except ValueError:
                    enemy_sprite_idx = 1
        enemy = type("PvpEnemy", (), {})()
        enemy.sprite_index = enemy_sprite_idx
        enemy.name = enemy_name
        enemy.max_tiles = 3
        enemy.element = enemy_element
        # Configure PvP roles
        is_host = False
        if self.online_manager:
            try:
                if self.online_manager.player_id is not None:
                    is_host = self.online_manager.player_id < other_id
            except Exception:
                is_host = False
        try:
            battle_scene.set_pvp(peer_id=other_id, host=is_host, authoritative=False, local_index=0)
        except Exception:
            pass
        started = battle_scene.start_trainer_battle(enemy)
        if started:
            battle_scene.enemy_hp = enemy_hp
            scene_manager.change_scene("battle")
        else:
            self._pvp_hint = ("Battle failed (no healthy mons?)", time.time() + 2.5)
            Logger.warning("PvP battle failed to start; check party health.")


    def _save_game(self) -> None:
        self.game_manager.save(self.save_path)

    def _load_game(self) -> None:
        manager = GameManager.load(self.save_path)
        if manager is None:
            Logger.warning("Failed to load saved game.")
            return
        self.game_manager = manager
        self.backpack_panel.set_bag(self.game_manager.bag)
        self.backpack_panel.selected_index = self.game_manager.bag.active_index

    def _toggle_overlay_mute(self, muted: bool) -> None:
        self.audio_muted = muted
        sound_manager.set_muted(muted)

    def _select_monster(self, index: int) -> None:
        self.game_manager.bag.set_active_monster(index)
        self.backpack_panel.selected_index = index

    def _play_wild_victory_jingle(self) -> None:
        if self._catch_jingle:
            return
        try:
            sound_manager.pause_all()
            self._catch_bgm_paused = True
            self._catch_jingle = sound_manager.play_sound(
                "winning.MP3", volume=min(1.0, GameSettings.AUDIO_VOLUME)
            )
        except Exception:
            self._catch_bgm_paused = False
            self._catch_jingle = None

    def _stop_wild_victory_jingle(self) -> None:
        if self._catch_jingle:
            try:
                self._catch_jingle.stop()
            except Exception:
                pass
            self._catch_jingle = None
        if self._catch_bgm_paused:
            try:
                sound_manager.resume_all()
            finally:
                self._catch_bgm_paused = False

    def on_wild_victory(self, delay: float = 0.0) -> None:
        """Play the victory jingle when winning a wild battle (catch or KO)."""
        if self._catch_jingle or self._catch_jingle_delay > 0:
            # Already scheduled/playing; extend delay if needed
            self._catch_jingle_delay = max(self._catch_jingle_delay, delay)
            return
        self._catch_jingle_delay = max(0.0, delay)
        if self._catch_jingle_delay == 0.0:
            self._play_wild_victory_jingle()

    def show_catch_overlay(self, monster: dict[str, object], delay: float = 0.0) -> None:
        """Display the congrats overlay for a caught wild pokemon."""
        self.caught_mon = monster
        name = str(monster.get("name", "Pokemon"))
        sprite_path = str(monster.get("sprite_path", ""))
        self._catch_jingle_delay = max(self._catch_jingle_delay, delay)
        if self._catch_jingle_delay == 0.0:
            self._play_wild_victory_jingle()
        self.catch_overlay.show(name, sprite_path)

    def queue_reward(self, data: dict[str, object]) -> None:
        """Queue a reward overlay to display back on the game scene."""
        self.reward_data = data
        self.reward_granted = False
        self.just_battled = True
        # Delay the overlay/jingle so prior SFX (e.g., gun) can finish
        self._reward_overlay_delay = 0.8

    def _grant_reward(self) -> None:
        if not self.reward_data:
            return
        bag = self.game_manager.bag
        coins = int(self.reward_data.get("coins", 0) or 0)
        if coins:
            bag.add_item("Coins", "ingame_ui/coin.png", coins)
        for item in self.reward_data.get("items", []):
            name = str(item.get("name", "Item"))
            sprite_path = str(item.get("sprite_path", "ingame_ui/potion.png"))
            count = int(item.get("count", 1) or 1)
            bag.add_item(name, sprite_path, count)

    # Snow helpers ---------------------------------------------------
    def _update_snow(self, dt: float) -> None:
        # spawn particles up to target
        while len(self._snow_particles) < self._snow_target_count:
            self._snow_particles.append({
                "x": random.uniform(0, GameSettings.SCREEN_WIDTH),
                "y": random.uniform(-GameSettings.SCREEN_HEIGHT, 0),
                "speed": random.uniform(70, 140),
                "size": random.uniform(2, 5),
                "alpha": random.randint(170, 240),
                "img": self._snow_image
            })
        # update positions
        for p in self._snow_particles:
            p["y"] += p["speed"] * dt
        # recycle particles off-screen
        for p in self._snow_particles:
            if p["y"] > GameSettings.SCREEN_HEIGHT:
                p["y"] = random.uniform(-80, -20)
                p["x"] = random.uniform(0, GameSettings.SCREEN_WIDTH)

    def _draw_snow(self, screen: pg.Surface) -> None:
        if not self._snow_particles:
            return
        for p in self._snow_particles:
            s = int(p["size"])
            img = p.get("img")
            if img:
                # scale particle sprite
                surf = pg.transform.smoothscale(img, (max(2, s*2), max(2, s*2)))
                surf.set_alpha(int(p["alpha"]))
            else:
                surf = pg.Surface((s, s), pg.SRCALPHA)
                surf.fill((255, 255, 255, int(p["alpha"])))
            screen.blit(surf, (p["x"], p["y"]))

    # Navigation auto-walk ------------------------------------------
    def _update_nav_walk(self, dt: float) -> None:
        if not self.nav_walk_active or not self.nav_path:
            self.nav_path = []
            return
        # Cancel if player manually moves (use key_pressed to avoid sticky key_down)
        if (
            input_manager.key_pressed(pg.K_UP) or input_manager.key_pressed(pg.K_w) or
            input_manager.key_pressed(pg.K_DOWN) or input_manager.key_pressed(pg.K_s) or
            input_manager.key_pressed(pg.K_LEFT) or input_manager.key_pressed(pg.K_a) or
            input_manager.key_pressed(pg.K_RIGHT) or input_manager.key_pressed(pg.K_d)
        ):
            self.nav_walk_active = False
            self.nav_path = []
            return
        player = self.game_manager.player
        if not player:
            self.nav_walk_active = False
            return
        # tick footstep timer even during auto-walk
        if hasattr(player, "_step_timer"):
            player._step_timer = max(0.0, player._step_timer - dt)
        # If next node is in another map, jump there and continue
        if self.nav_walk_index < len(self.nav_path):
            node = self.nav_path[self.nav_walk_index]
            if node.map_key != self.game_manager.current_map_key:
                # change map and place player at node position
                self.game_manager.current_map_key = node.map_key
                player.position.x = node.x * GameSettings.TILE_SIZE
                player.position.y = node.y * GameSettings.TILE_SIZE
                player.animation.update_pos(player.position)
                self.nav_walk_index += 1
                if self.nav_walk_index >= len(self.nav_path):
                    self.nav_walk_active = False
                    self.nav_path = []
                return

        if self.nav_walk_index >= len(self.nav_path):
            self.nav_walk_active = False
            self.nav_path = []
            return
        node = self.nav_path[self.nav_walk_index]
        tile = GameSettings.TILE_SIZE
        target_x = node.x * tile + tile / 2
        target_y = node.y * tile + tile / 2
        cur_x = player.position.x + tile / 2
        cur_y = player.position.y + tile / 2
        dx = target_x - cur_x
        dy = target_y - cur_y
        dist = math.hypot(dx, dy)
        if dist < 2.0:
            self.nav_walk_index += 1
            if self.nav_walk_index >= len(self.nav_path):
                self.nav_walk_active = False
                self.nav_path = []
            return

        # Move toward target using collision-aware steps (mirrors player movement)
        step = player.speed
        move_x = (dx / dist) * step
        move_y = (dy / dist) * step
        # adjust diagonal
        if abs(move_x) > 0 and abs(move_y) > 0:
            move_x /= math.sqrt(2)
            move_y /= math.sqrt(2)

        # Horizontal first
        new_x = player.position.x + move_x
        rect_x = pg.Rect(new_x, player.position.y, tile, tile).inflate(-4, -4)
        if not (self.game_manager.current_map.check_collision(rect_x) or self.game_manager.check_collision(rect_x)):
            player.position.x = new_x
        # Vertical
        new_y = player.position.y + move_y
        rect_y = pg.Rect(player.position.x, new_y, tile, tile).inflate(-4, -4)
        if not (self.game_manager.current_map.check_collision(rect_y) or self.game_manager.check_collision(rect_y)):
            player.position.y = new_y
        # Play footsteps during auto-walk
        if hasattr(player, "_step_timer") and hasattr(player, "_play_footstep"):
            if player._step_timer <= 0.0:
                player._play_footstep()
                player._step_timer = getattr(player, "_step_interval", 0.28)

        # Direction/animation
        if abs(move_x) >= abs(move_y):
            player.direction = Direction.RIGHT if move_x > 0 else Direction.LEFT
            player.animation.switch("right" if move_x > 0 else "left")
        else:
            player.direction = Direction.DOWN if move_y > 0 else Direction.UP
            player.animation.switch("down" if move_y > 0 else "up")
        # Keep animation aligned to player's topleft position (uses topleft in entity)
        player.animation.update_pos(player.position)
        player.animation.update(dt)
    def _draw_chat_bubble_for_pos(self, screen: pg.Surface, camera: PositionCamera, world_pos: Position, text: str, font: pg.font.Font):
        scr_pos = camera.transform_position_as_position(world_pos)
        txt_surf = font.render(text, True, (255, 255, 255))
        padding = 6
        bubble_w = txt_surf.get_width() + padding * 2
        bubble_h = txt_surf.get_height() + padding * 2
        # Position slightly above the player
        bx = scr_pos.x - bubble_w // 2
        by = scr_pos.y - GameSettings.TILE_SIZE - bubble_h
        bg = pg.Surface((bubble_w, bubble_h), pg.SRCALPHA)
        pg.draw.rect(bg, (0, 0, 0, 170), bg.get_rect(), border_radius=8)
        pg.draw.rect(bg, (255, 255, 255, 200), bg.get_rect(), width=2, border_radius=8)
        bg.blit(txt_surf, (padding, padding))
        screen.blit(bg, (bx, by))
        # Small triangle pointer
        tri_center = (scr_pos.x, by + bubble_h)
        points = [(tri_center[0] - 6, tri_center[1]), (tri_center[0] + 6, tri_center[1]), (tri_center[0], tri_center[1] + 10)]
        pg.draw.polygon(screen, (0, 0, 0, 170), points)
        pg.draw.polygon(screen, (255, 255, 255, 200), points, width=1)

    def _draw_chat_bubbles(self, screen: pg.Surface, camera: PositionCamera) -> None:
        if not self._chat_bubbles:
            return
        now = time.time()
        to_remove = [pid for pid, (_, t) in self._chat_bubbles.items() if t <= now]
        for pid in to_remove:
            self._chat_bubbles.pop(pid, None)
        if not self._chat_bubbles:
            return
        my_id = self.online_manager.player_id if self.online_manager else -1
        # Positions cache
        pos_cache = {}
        if self.online_manager:
            pos_cache = self.online_manager.get_last_positions()
        for pid, (text, _) in self._chat_bubbles.items():
            # choose world position
            if pid == my_id and self.game_manager.player:
                wpos = Position(
                    self.game_manager.player.position.x + GameSettings.TILE_SIZE / 2,
                    self.game_manager.player.position.y + GameSettings.TILE_SIZE / 2,
                )
                self._draw_chat_bubble_for_pos(screen, camera, wpos, text, self._bubble_font)
            else:
                pdata = pos_cache.get(pid)
                if pdata and pdata.get("map") == self.game_manager.current_map.path_name:
                    wpos = Position(float(pdata.get("x", 0)) + GameSettings.TILE_SIZE / 2,
                                    float(pdata.get("y", 0)) + GameSettings.TILE_SIZE / 2)
                    self._draw_chat_bubble_for_pos(screen, camera, wpos, text, self._bubble_font)

    def _draw_reward_overlay(self, screen: pg.Surface) -> None:
        overlay = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
        overlay.fill((0, 0, 0, 180))
        panel_w, panel_h = 540, 320
        panel = pg.Rect(
            GameSettings.SCREEN_WIDTH // 2 - panel_w // 2,
            GameSettings.SCREEN_HEIGHT // 2 - panel_h // 2,
            panel_w,
            panel_h
        )
        pg.draw.rect(overlay, (240, 245, 255), panel, border_radius=18)
        pg.draw.rect(overlay, (70, 94, 150), panel, width=3, border_radius=18)
        enemy_name = ""
        coins = 0
        items: list[dict[str, object]] = []
        if self.reward_data:
            enemy_name = str(self.reward_data.get("enemy_name", "Trainer"))
            coins = int(self.reward_data.get("coins", 0) or 0)
            items = list(self.reward_data.get("items", []))
        title = self._reward_title_font.render("Victory!", True, (24, 30, 52))
        overlay.blit(title, (panel.centerx - title.get_width() // 2, panel.y + 16))
        sub_txt = f"Defeated {enemy_name}" if enemy_name else "Defeated trainer"
        subtitle = self._reward_small_font.render(sub_txt, True, (60, 70, 100))
        overlay.blit(subtitle, (panel.centerx - subtitle.get_width() // 2, panel.y + 54))
        y = panel.y + 100
        coin_text = self._reward_entry_font.render(f"Coins: +{coins}", True, (20, 40, 70))
        overlay.blit(coin_text, (panel.x + 40, y))
        y += 52
        if items:
            overlay.blit(self._reward_entry_font.render("Items:", True, (20, 40, 70)), (panel.x + 40, y))
            y += 40
            for it in items:
                name = str(it.get("name", "Item"))
                count = int(it.get("count", 1) or 1)
                path = str(it.get("sprite_path", "ingame_ui/potion.png"))
                try:
                    icon = resource_manager.get_image(path)
                    icon = pg.transform.smoothscale(icon, (32, 32))
                except Exception:
                    icon = pg.Surface((32, 32), pg.SRCALPHA)
                    icon.fill((200, 200, 200))
                overlay.blit(icon, (panel.x + 50, y - 4))
                line = self._reward_small_font.render(f"{name} x{count}", True, (40, 60, 90))
                overlay.blit(line, (panel.x + 90, y))
                y += 36
        hint = self._reward_small_font.render("Press SPACE/ENTER or click to continue", True, (80, 90, 120))
        overlay.blit(hint, (panel.centerx - hint.get_width() // 2, panel.bottom - 42))
        screen.blit(overlay, (0, 0))
