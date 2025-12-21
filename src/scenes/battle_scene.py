from __future__ import annotations
import pygame as pg
import math
import re
from pathlib import Path

from src.scenes.scene import Scene
from src.interface.components import Button
from src.utils import GameSettings
from src.utils.font_factory import FontFactory
from src.core.services import scene_manager, sound_manager, input_manager, resource_manager
from src.sprites import Sprite, Animation, AnimatedTimeBasedSprite
from src.utils import Logger
from src.data.bag import _infer_element, SPRITE_ELEMENT_MAP, SPRITE_NAME_MAP
from src.core.wild_encounter import WildBattleState
from typing import override

PLAYER_ATTACK_MULT = 0.025
PLAYER_DEFENSE_MULT = 0.015
ENEMY_ATTACK_MULT = 0.025
ENEMY_DEFENSE_MULT = 0.015

ASSETS_IMAGE_DIR = Path("assets") / "images"
_GIF_CACHE: dict[str, tuple[list[pg.Surface], list[int]]] = {}


def _infer_sprite_from_path(path: str) -> int:
    digits = "".join(ch for ch in str(path) if ch.isdigit())
    try:
        return int(digits) if digits else 1
    except Exception:
        return 1

def _load_gif_frames(path: str, scale_to: tuple[int, int]) -> tuple[list[pg.Surface], list[int]]:
    """
    Load animation frames. If `path` is a directory under assets/images, load and sort all images inside,
    reading per-frame delays from filenames like frame_000_delay-0.05s.gif. Otherwise, fall back to a single frame.
    """
    cache_key = f"{path}|{scale_to[0]}x{scale_to[1]}"
    if cache_key in _GIF_CACHE:
        return _GIF_CACHE[cache_key]
    base = ASSETS_IMAGE_DIR / path
    frames: list[pg.Surface] = []
    durations: list[int] = []
    if base.is_dir():
        files = sorted(base.iterdir())
        # Cap total frames to 30 to keep battle entry responsive
        if len(files) > 30:
            step = max(1, len(files) // 30)
            files = files[::step][:30]
        for fp in files:
            if not fp.is_file():
                continue
            if fp.suffix.lower() not in {".png", ".gif", ".jpg", ".jpeg"}:
                continue
            rel_path = str(Path(path) / fp.name).replace("\\", "/")
            img = resource_manager.get_image(rel_path)
            surf = pg.transform.smoothscale(img, scale_to)
            frames.append(surf)
            dur_ms = 100
            m = re.search(r"delay-([0-9]*\.?[0-9]+)s", fp.stem)
            if m:
                try:
                    dur_ms = max(10, int(float(m.group(1)) * 1000))
                except Exception:
                    dur_ms = 100
            durations.append(dur_ms)
    if not frames:
        img = resource_manager.get_image(path)
        surf = pg.transform.smoothscale(img, scale_to)
        frames = [surf]
        durations = [100]
    _GIF_CACHE[cache_key] = (frames, durations)
    return _GIF_CACHE[cache_key]

class BattleScene(Scene):
    def __init__(self) -> None:
        super().__init__()
        self.active = False
        self.current_enemy = None
        self.player_monster = None
        self.enemy_monster = None
        self.wild_state = WildBattleState()
        self.enemy_hp = 0
        self.player_hp = 0
        self.player_hp_display = 0.0
        self.enemy_hp_display = 0.0
        self.message = "Press Attack to begin!"
        center_x = GameSettings.SCREEN_WIDTH // 2
        button_y = GameSettings.SCREEN_HEIGHT - 150
        button_size = (200, 80)
        step = button_size[0] + 80  # equal spacing between centers
        # Default layout assumes wild (symmetric) at startup; updated per encounter
        attack_center = center_x - step // 2 +700
        catch_center = attack_center - step
        switch_center = center_x + step // 2
        run_center = switch_center + step -700
        attack_x = attack_center - button_size[0] // 2
        catch_x = catch_center - button_size[0] // 2
        run_x = run_center - button_size[0] // 2
        self.attack_button = Button(
            "UI/raw/UI_Flat_Button02a_1.png", "UI/raw/UI_Flat_Button02a_2.png",
            attack_x, button_y, *button_size,
            self._handle_attack
        )
        switch_center = (attack_center + run_center) // 2
        switch_left = switch_center - button_size[0] // 2
        self.switch_button = Button(
            "UI/raw/UI_Flat_Button02a_3.png", "UI/raw/UI_Flat_Button02a_4.png",
            switch_left, button_y, *button_size,
            self._handle_switch_request
        )
        self.run_button = Button(
            "UI/raw/UI_Flat_Button02a_3.png", "UI/raw/UI_Flat_Button02a_4.png",
            run_x, button_y, *button_size,
            self._handle_run
        )
        self.catch_button = Button(
            "UI/raw/UI_Flat_Button02a_1.png", "UI/raw/UI_Flat_Button02a_2.png",
            catch_x, button_y, *button_size,
            self._handle_catch
        )
        self.item_button = Button(
            "UI/raw/UI_Flat_Button02a_1.png", "UI/raw/UI_Flat_Button02a_2.png",
            run_x, button_y, *button_size,
            self._open_item_menu
        )
        self._layout_buttons(wild=True)
        self._font = FontFactory.get(36)
        self._small_font = FontFactory.get(28)
        self._entry_font = FontFactory.get(24)
        self._defeat_font = FontFactory.get(72)
        self.hp_bar_base = Sprite("UI/raw/UI_Flat_Bar06a.png", (280, 24))
        self.hp_bar_fill = Sprite("UI/raw/UI_Flat_BarFill01a.png", (280, 24))
        self.player_banner = Sprite("UI/raw/UI_Flat_Banner04a.png", (320, 60))
        self.enemy_banner = Sprite("UI/raw/UI_Flat_Banner03a.png", (320, 60))
        self.background = Sprite("backgrounds/background3.png", (GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT))
        self.player_idle: Animation | None = None
        self.player_attack: Animation | None = None
        self.enemy_idle: Animation = Animation("sprites/sprite3_idle.png", ["idle"], 4, (240, 240))
        self.enemy_attack: Animation = Animation("sprites/sprite3_attack.png", ["idle"], 4, (240, 240))
        self.player_base_rect = pg.Rect(0, 0, 220, 220)
        self.player_base_rect.center = (GameSettings.SCREEN_WIDTH // 4, GameSettings.SCREEN_HEIGHT * 2 // 3 -30)
        self.enemy_base_rect = self.enemy_idle.rect.copy()
        self.enemy_base_rect.center = (GameSettings.SCREEN_WIDTH * 3 // 4, GameSettings.SCREEN_HEIGHT // 3)
        for anim in (self.enemy_idle, self.enemy_attack):
            anim.rect = self.enemy_base_rect.copy()
        self.player_anim: Animation | None = None
        self.enemy_anim: Animation = self.enemy_idle
        self._player_draw_rect = self.player_base_rect.copy()
        self._enemy_draw_rect = self.enemy_base_rect.copy()
        self._player_base_orig = self.player_base_rect.copy()
        self._enemy_base_orig = self.enemy_base_rect.copy()
        self._bob_timer = 0.0
        self.attack_anim_timer = 0.0
        self.attack_target: str | None = None
        self.current_enemy_name = "Enemy"
        self.attack_frame_index = -1
        self.attack_assets = [f"attack/attack{i}.png" for i in range(1, 8)]
        self.player_attack_effects = self._load_attack_effect_frames(1)
        self.enemy_attack_effects = self._load_attack_effect_frames(3)
        self.attack_start: tuple[int, int] | None = None
        self.attack_end: tuple[int, int] | None = None
        self.catch_anim_timer = 0.0
        self.catch_start: tuple[int, int] | None = None
        self.catch_end: tuple[int, int] | None = None
        self.catch_effect = Sprite("ingame_ui/ball.png", (96, 96))
        # PvP defaults
        self.pvp_host = False
        self.pvp_peer_id: int | None = None
        self.pvp_authoritative = False
        self.pvp_last_send = 0.0
        self.pvp_guest_flip = False
        self.switch_mode = False
        self.switch_forced = False
        self.switch_options: list[dict[str, object]] = []
        self._switch_rect_cache: list[tuple[dict[str, object], pg.Rect]] = []
        panel_width = 560
        panel_height = 520
        self.switch_panel_rect = pg.Rect(
            GameSettings.SCREEN_WIDTH // 2 - panel_width // 2,
            80,
            panel_width,
            panel_height
        )
        self._overlay_surface = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
        self.switch_scroll_offset = 0.0
        self.switch_max_scroll = 0.0
        self._switch_content_rect = pg.Rect(
            self.switch_panel_rect.x + 20,
            self.switch_panel_rect.y + 100,
            self.switch_panel_rect.width - 40,
            self.switch_panel_rect.height - 160
        )
        self._switch_icon_cache: dict[tuple[str, tuple[int, int]], pg.Surface] = {}
        self.switch_block_click = False
        self.bag_ref = None
        self.wild_state = WildBattleState()
        self.allowed_indices: list[int] | None = None
        self.pending_enemy_turn = False
        self.enemy_turn_delay = 0.0
        self.player_attack_buff: float = 0.0
        self.player_defense_mult: float = 1.0
        self.fainted_count: int = 0
        # Item use state
        self.item_mode = False
        self.item_options: list[dict[str, object]] = []
        self._item_rect_cache: list[tuple[dict[str, object], pg.Rect]] = []
        self.item_scroll_offset = 0.0
        self.item_block_click = False
        self._skip_defeat_overlay = False
        # Reward overlay after trainer victory
        self.reward_overlay_visible = False
        self.reward_granted = False
        self.reward_data: dict[str, object] | None = None
        # Defeat overlay
        self.defeat_overlay_active = False
        self.defeat_timer = 0.0
        self.defeat_duration = 2.5
        self.defeat_sound_played = False
        try:
            self.defeat_image = Sprite(
                "youdie.png",
                (int(GameSettings.SCREEN_WIDTH * 0.7), int(GameSettings.SCREEN_HEIGHT * 0.4)),
            )
        except Exception:
            self.defeat_image = None
        # Glock flash effect
        self.glock_flash = None
        self.glock_flash_timer = 0.0
        self.glock_end_timer = 0.0
        try:
            flash_img = resource_manager.get_image("ingame_ui/glock_17_no_suppressor.png")
            frame_w = flash_img.get_width() // 7 if flash_img.get_width() >= 7 else flash_img.get_width()
            frame_h = flash_img.get_height()
            rect = pg.Rect(0, 0, frame_w, frame_h)
            surf = pg.Surface((frame_w, frame_h), pg.SRCALPHA)
            surf.blit(flash_img, (0, 0), rect)
            # 1.5x scale
            self.glock_flash = pg.transform.smoothscale(surf, (int(frame_w * 1.5), int(frame_h * 1.5)))
        except Exception:
            self.glock_flash = None

    def start_trainer_battle(self, enemy) -> bool:
        self.wild_state.reset()
        self.active = True
        self.current_enemy = enemy
        self._layout_buttons(wild=False)
        game_scene = scene_manager.get_scene("game")
        if game_scene is None or getattr(game_scene, "game_manager", None) is None:
            Logger.warning("Game scene not ready for battle.")
            self.active = False
            return False
        self._set_background_for_map(game_scene.game_manager.current_map_key)
        bag = game_scene.game_manager.bag
        self.bag_ref = bag
        self.allowed_indices = None  # allow switching to any
        self.fainted_count = 0
        if not bag.monsters:
            Logger.warning("No pokemon available in bag.")
            self.active = False
            return False
        self._normalize_bag_names()
        active_index = getattr(bag, "_active_index", 0)
        if active_index not in (self.allowed_indices or []) or bag.monsters[active_index]["hp"] <= 0:
            next_index = self._find_next_healthy_monster()
            if next_index is None:
                Logger.warning("Chosen Pokemon has 0 HP; cannot battle.")
                self.active = False
                self.current_enemy = None
                return False
            active_index = next_index
        self.switch_mode = False
        self.switch_forced = False
        self.switch_options.clear()
        self._switch_rect_cache.clear()
        self.switch_scroll_offset = 0.0
        self._set_active_monster(active_index)
        boss_cfg = getattr(self.current_enemy, "boss_monster", None)
        boss_hp_override: int | None = None
        custom_enemy_sprite = False
        if boss_cfg:
            best = self._player_best_stats()
            mult = float(boss_cfg.get("multiplier", 1.5))
            boss_name = boss_cfg.get("name", getattr(self.current_enemy, "name", "Enemy"))
            setattr(self.current_enemy, "name", boss_name)
            self.current_enemy_name = boss_name
            best_level = max(1, best["level"])
            self.current_enemy.level = int(best_level)
            atk_base = best["attack"] if best["attack"] > 0 else best_level * ENEMY_ATTACK_MULT
            def_base = best["defense"] if best["defense"] > 0 else best_level * ENEMY_DEFENSE_MULT
            # Aim for ~5-hit KO: attack around player_defense + player_hp/5, also scaled by multiplier
            player_hp_target = max(
                float(self.player_monster.get("hp", 0)),
                float(self.player_monster.get("max_hp", 0)),
                1.0,
            )
            desired_damage = player_hp_target / 5.0
            attack_for_5hit = def_base + desired_damage
            scaled_attack = atk_base * mult
            self.current_enemy.attack = max(1.0, attack_for_5hit, scaled_attack)
            self.current_enemy.defense = max(0.05, def_base)
            # Cap boss HP and reduce overall by one third to keep battles quick
            raw_hp = max(best["max_hp"], best["hp"], 120)
            reduced_hp = int(raw_hp * (2 / 3))
            boss_hp_override = max(1, min(reduced_hp, 800))
            boss_element = boss_cfg.get("element")
            if boss_element:
                setattr(self.current_enemy, "element", boss_element)
            battle_sprite_path = boss_cfg.get("battle_sprite_path") or getattr(self.current_enemy, "battle_sprite_path", None)
            if battle_sprite_path:
                try:
                    frames, durations = _load_gif_frames(battle_sprite_path, (240, 240))
                    anim_idle = AnimatedTimeBasedSprite(frames=frames, frame_durations_ms=durations)
                    anim_idle.rect = self.enemy_base_rect.copy()
                    anim_idle.position = pg.Vector2(anim_idle.rect.topleft)
                    self.enemy_idle = anim_idle
                    # Separate instance for attack so states don't share accumulators
                    anim_attack = AnimatedTimeBasedSprite(frames=frames.copy(), frame_durations_ms=durations.copy())
                    anim_attack.rect = self.enemy_base_rect.copy()
                    anim_attack.position = pg.Vector2(anim_attack.rect.topleft)
                    self.enemy_attack = anim_attack
                    custom_enemy_sprite = True
                except Exception as exc:
                    Logger.warning(f"Failed to load boss sprite {battle_sprite_path}: {exc}")
        enemy_idx = getattr(self.current_enemy, "sprite_index", 3)
        try:
            enemy_idx_int = int(enemy_idx)
        except (ValueError, TypeError):
            enemy_idx_int = 3
        if not custom_enemy_sprite:
            self.enemy_idle = Animation(f"sprites/sprite{enemy_idx_int}_idle.png", ["idle"], 4, (240, 240))
            self.enemy_attack = Animation(f"sprites/sprite{enemy_idx_int}_attack.png", ["idle"], 4, (240, 240))
        self.enemy_idle.rect = self.enemy_base_rect.copy()
        self.enemy_attack.rect = self.enemy_base_rect.copy()
        self.enemy_anim = self.enemy_idle
        enemy_element = getattr(self.current_enemy, "element", None)
        if boss_cfg and boss_cfg.get("element"):
            enemy_element = boss_cfg.get("element")
        # Try to infer enemy element/name from sprite index if not provided
        if not enemy_element:
            enemy_element = SPRITE_ELEMENT_MAP.get(enemy_idx_int)
        if boss_cfg:
            enemy_name = getattr(enemy, "name", "Enemy")
        else:
            enemy_name = SPRITE_NAME_MAP.get(enemy_idx_int, getattr(enemy, "name", "Enemy"))
            # propagate friendly name for UI
            setattr(enemy, "name", enemy_name)
            self.current_enemy_name = enemy_name
        self.enemy_attack_effects = self._attack_effect_frames_for_element(enemy_element, enemy_idx_int)
        self.player_hp = self.player_monster["hp"]
        if boss_hp_override is not None:
            self.enemy_hp = boss_hp_override
        else:
            self.enemy_hp = 80 + (enemy.max_tiles or 2) * 20
        self.player_hp_display = 0.0
        self.enemy_hp_display = 0.0
        self.message = "Battle started!"
        self.player_attack_buff = 0.0
        self.player_defense_mult = 1.0
        self.pvp_host = False
        self.pvp_peer_id: int | None = None
        self.pvp_authoritative = False
        self.pvp_last_send = 0.0
        self.pvp_guest_flip = False
        # reset bases
        self._set_guest_flip(False)
        return True

    def _set_background_for_map(self, map_key: str) -> None:
        path = "backgrounds/background3.png"
        if map_key == "map.tmx":
            path = "backgrounds/background1.png"
        elif map_key == "map2.tmx":
            path = "backgrounds/background3.png"
        elif map_key in ("map3.tmx", "farewellmap.tmx"):
            path = "backgrounds/background6.png"
        self.background = Sprite(path, (GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT))

    def start_wild_battle(self, wild_data: dict[str, object]) -> bool:
        started = self.wild_state.start_wild_battle(self, wild_data)
        if started:
            self.allowed_indices = None  # allow switching to any
            self.fainted_count = 0
            self._normalize_bag_names()
            self._layout_buttons(wild=True)
            self.player_hp_display = 0.0
            self.enemy_hp_display = 0.0
            self.player_attack_buff = 0.0
            self.player_defense_mult = 1.0
            game_scene = scene_manager.get_scene("game")
            if game_scene and getattr(game_scene, "game_manager", None):
                self._set_background_for_map(game_scene.game_manager.current_map_key)
        return started

    def set_pvp(self, peer_id: int, host: bool, authoritative: bool = False, local_index: int = 0) -> None:
        self.pvp_peer_id = peer_id
        self.pvp_host = host
        self.pvp_authoritative = authoritative
        self._set_guest_flip(False)

    def _pvp_snapshot(self) -> dict:
        return {
            "player_hp": self.player_hp,
            "enemy_hp": self.enemy_hp,
            "player_name": self.player_monster["name"] if self.player_monster else "",
            "enemy_name": self.current_enemy_name,
            "enemy_idx": getattr(self.current_enemy, "sprite_index", 1) if self.current_enemy else 1,
            "player_idx": self.player_monster.get("sprite_index", 1) if self.player_monster else 1,
        }

    def apply_pvp_state(self, state: dict, my_index: int = 0) -> None:
        """Apply authoritative state; my_index: 0 or 1 within pids."""
        teams = state.get("teams", [])
        active = state.get("active", [0, 0])
        if len(teams) < 2 or len(active) < 2:
            return
        try:
            my_team = teams[my_index]
            opp_team = teams[1 - my_index]
            my_active = active[my_index]
            opp_active = active[1 - my_index]
        except Exception:
            return
        self._set_guest_flip(False)
        # Clamp indices
        if my_active < 0 or my_active >= len(my_team):
            my_active = 0
        if opp_active < 0 or opp_active >= len(opp_team):
            opp_active = 0
        my_mon = dict(my_team[my_active])
        opp_mon = dict(opp_team[opp_active])
        self.player_monster = my_mon
        self.enemy_monster = opp_mon
        self.enemy_hp = opp_mon.get("hp", self.enemy_hp)
        self.player_hp = my_mon.get("hp", self.player_hp)
        self.player_hp_display = float(self.player_hp)
        self.enemy_hp_display = float(self.enemy_hp)
        self.current_enemy_name = opp_mon.get("name", "Enemy")
        # Keep bag active index in sync with server
        if self.bag_ref is not None:
            self.bag_ref._active_index = my_active
            self.bag_ref._monsters_data = my_team
        # Close any lingering switch UI if server already switched
        self.switch_mode = False
        self.switch_options.clear()
        self._switch_rect_cache.clear()
        # Update sprites based on sprite index or path digits
        p_idx = my_mon.get("sprite_index") or _infer_sprite_from_path(my_mon.get("sprite_path", ""))
        e_idx = opp_mon.get("sprite_index") or _infer_sprite_from_path(opp_mon.get("sprite_path", ""))
        try:
            p_idx = int(p_idx)
            self.player_idle = Animation(f"sprites/sprite{p_idx}_idle.png", ["idle"], 4, (240, 240))
            self.player_idle.rect = self.player_base_rect.copy()
            self.player_anim = self.player_idle
        except Exception:
            pass
        try:
            e_idx = int(e_idx)
            self.enemy_idle = Animation(f"sprites/sprite{e_idx}_idle.png", ["idle"], 4, (240, 240))
            self.enemy_idle.rect = self.enemy_base_rect.copy()
            self.enemy_anim = self.enemy_idle
        except Exception:
            pass
        # Sync bag health if available
        if self.bag_ref is not None:
            self.bag_ref._monsters_data = my_team
            try:
                self.bag_ref._active_index = my_active
            except Exception:
                pass
        if state.get("winner") is not None:
            # winner is pid index 0/1? treat my_index==winner -> victory
            winner_idx = state.get("winner")
            if isinstance(winner_idx, int):
                self._end_battle(victory=(winner_idx == my_index))

    def _set_guest_flip(self, flip: bool) -> None:
        self.pvp_guest_flip = flip
        if flip:
            self.player_base_rect = self._enemy_base_orig.copy()
            self.enemy_base_rect = self._player_base_orig.copy()
        else:
            self.player_base_rect = self._player_base_orig.copy()
            self.enemy_base_rect = self._enemy_base_orig.copy()
        # update draw rects and anim rects to new bases
        self._player_draw_rect = self.player_base_rect.copy()
        self._enemy_draw_rect = self.enemy_base_rect.copy()
        if self.player_idle:
            self.player_idle.rect = self.player_base_rect.copy()
        if self.player_attack:
            self.player_attack.rect = self.player_base_rect.copy()
        if self.enemy_idle:
            self.enemy_idle.rect = self.enemy_base_rect.copy()
        if self.enemy_attack:
            self.enemy_attack.rect = self.enemy_base_rect.copy()
        # Also flip attack origins
        self._player_draw_rect.center = self.player_base_rect.center
        self._enemy_draw_rect.center = self.enemy_base_rect.center

    @override
    def enter(self) -> None:
        if not self.active:
            scene_manager.change_scene("game")
        else:
            sound_manager.play_bgm("RBY 107 Battle! (Trainer).ogg")

    @override
    def update(self, dt: float) -> None:
        if not self.active:
            return
        if self.defeat_overlay_active:
            self.defeat_timer += dt
            if not self.defeat_sound_played:
                try:
                    sound_manager.play_sound("youdie.mp3", volume=1.0)
                except Exception:
                    pass
                self.defeat_sound_played = True
            if self.defeat_timer >= self.defeat_duration:
                self._finalize_defeat()
            return
        # Pull authoritative battle states even when GameScene isn't active
        if self.pvp_peer_id is not None:
            try:
                from src.core.services import scene_manager
                game_scene = scene_manager.get_scene("game")
                online_manager = getattr(game_scene, "online_manager", None)
                my_id = getattr(online_manager, "player_id", -1) if online_manager else -1
                if online_manager and my_id >= 0:
                    states = online_manager.poll_battle_states()
                    for st in states:
                        pids = st.get("pids", [])
                        state = st.get("state", {})
                        if my_id in pids and state:
                            my_idx = pids.index(my_id)
                            self.apply_pvp_state(state, my_index=my_idx)
            except Exception:
                pass
        # Common animation timers
        self._bob_timer += dt
        if self.player_anim:
            self.player_anim.update(dt)
        if self.enemy_anim:
            self.enemy_anim.update(dt)
        self._update_attack_anim(dt)
        self._update_hp_display(dt)
        # Skip local enemy AI when authoritative PvP is active
        if not (self.pvp_peer_id is not None and self.pvp_authoritative):
            self.wild_state.update(dt)
        if self.glock_flash_timer > 0:
            self.glock_flash_timer = max(0.0, self.glock_flash_timer - dt)
        if self.glock_end_timer > 0:
            self.glock_end_timer = max(0.0, self.glock_end_timer - dt)
            if self.glock_end_timer == 0:
                self._end_battle(victory=True)
        if self.pending_enemy_turn:
            self.enemy_turn_delay = max(0.0, self.enemy_turn_delay - dt)
            if self.enemy_turn_delay == 0.0:
                self.pending_enemy_turn = False
                if not (self.pvp_peer_id is not None and self.pvp_authoritative):
                    self._enemy_turn()
        buttons_ready = self._buttons_ready()
        if buttons_ready:
            self.attack_button.update(dt)
            self.switch_button.update(dt)
            self.run_button.update(dt)
            self.item_button.update(dt)
            if self.wild_state.is_wild and not self.wild_state.fled_done:
                self.catch_button.update(dt)
        if self.switch_mode:
            self._update_switch_menu(dt)
        elif self.item_mode:
            self._update_item_menu(dt)
        if self.wild_state.fled_done and input_manager.key_pressed(pg.K_SPACE):
            self._skip_defeat_overlay = True
            self._end_battle(victory=False)

    @override
    def draw(self, screen: pg.Surface) -> None:
        if not self.active:
            return
        if self.player_anim is None or self.enemy_anim is None:
            return
        self.background.draw(screen)
        bob_offset = int(4 * math.sin(self._bob_timer * 3))
        player_rect = self.player_base_rect.copy()
        enemy_rect = self.enemy_base_rect.copy()
        player_rect.centery += bob_offset
        enemy_rect.centery -= bob_offset
        if self.wild_state.fleeing:
            enemy_rect.x += int(self.wild_state.flee_offset)
        self._player_draw_rect = player_rect
        self._enemy_draw_rect = enemy_rect
        self.player_anim.rect = player_rect
        self.enemy_anim.rect = enemy_rect
        self.player_anim.draw(screen)
        if not self.wild_state.fled_done:
            self.enemy_anim.draw(screen)
        if self.attack_target == "enemy":
            self._draw_attack_effect(screen, player_rect, enemy_rect)
        elif self.attack_target == "player":
            self._draw_attack_effect(screen, enemy_rect, player_rect)
        if self.wild_state.fleeing:
            enemy_rect.x += int(self.wild_state.flee_offset)
        if not (self.pvp_peer_id is not None and self.pvp_authoritative):
            self.wild_state.draw_effects(self, screen)
        self._draw_status(screen)
        # Glock flash at enemy position when triggered
        if self.glock_flash_timer > 0 and self.glock_flash:
            target_rect = self._enemy_draw_rect if self.attack_target != "player" else self._player_draw_rect
            rect = self.glock_flash.get_rect(center=target_rect.center)
            screen.blit(self.glock_flash, rect)
        if self._buttons_ready():
            self.attack_button.draw(screen)
            self.switch_button.draw(screen)
            self.run_button.draw(screen)
            self.item_button.draw(screen)
            if self.wild_state.is_wild:
                self.catch_button.draw(screen)
            self._draw_button_text(screen, self.attack_button, "Attack")
            self._draw_button_text(screen, self.switch_button, "Switch")
            self._draw_button_text(screen, self.item_button, "Items")
            self._draw_button_text(screen, self.run_button, "Run")
            if self.wild_state.is_wild:
                self._draw_button_text(screen, self.catch_button, "Catch")
        msg = self._small_font.render(self.message, True, (0, 0, 0))
        screen.blit(msg, (GameSettings.SCREEN_WIDTH // 2 - msg.get_width() // 2, GameSettings.SCREEN_HEIGHT - 40))
        if self.switch_mode:
            self._draw_switch_overlay(screen)
        if self.item_mode:
            self._draw_item_overlay(screen)
        if self.defeat_overlay_active:
            alpha = min(255, int(255 * (self.defeat_timer / max(0.001, self.defeat_duration))))
            self._overlay_surface.fill((0, 0, 0, alpha))
            screen.blit(self._overlay_surface, (0, 0))
            center = (GameSettings.SCREEN_WIDTH // 2, GameSettings.SCREEN_HEIGHT // 2)
            if self.defeat_image:
                img = self.defeat_image.image.copy()
                img.set_alpha(alpha)
                rect = img.get_rect(center=center)
                screen.blit(img, rect)
            else:
                txt = self._defeat_font.render("YOU DIED", True, (220, 40, 40))
                txt.set_alpha(alpha)
                rect = txt.get_rect(center=center)
                screen.blit(txt, rect)
    def _draw_status(self, screen: pg.Surface) -> None:
        if not self.player_monster:
            return
        left_banner = self.player_banner.image
        right_banner = self.enemy_banner.image
        left_pos = (60, 40)
        right_pos = (GameSettings.SCREEN_WIDTH - right_banner.get_width() - 60, 40)
        screen.blit(left_banner, left_pos)
        screen.blit(right_banner, right_pos)
        player_text = self._font.render(self.player_monster["name"], True, (0, 0, 0))
        enemy_text = self._font.render(self.wild_state.enemy_name(self), True, (0, 0, 0)) if self.enemy_monster is None else self._font.render(self.enemy_monster.get("name", "Enemy"), True, (0, 0, 0))
        player_text_rect = player_text.get_rect(center=(left_pos[0] + left_banner.get_width() // 2, left_pos[1] + left_banner.get_height() // 2))
        enemy_text_rect = enemy_text.get_rect(center=(right_pos[0] + right_banner.get_width() // 2, right_pos[1] + right_banner.get_height() // 2))
        screen.blit(player_text, player_text_rect)
        screen.blit(enemy_text, enemy_text_rect)
        self._draw_hp_bar(screen, 80, 110, self.player_hp_display, self.player_monster["max_hp"])
        enemy_max = self.wild_state.enemy_max_hp() if self.enemy_monster is None else self.enemy_monster.get("max_hp", 120)
        self._draw_hp_bar(screen, GameSettings.SCREEN_WIDTH - 360, 110, self.enemy_hp_display, enemy_max)

    def _draw_hp_bar(self, screen: pg.Surface, x: int, y: int, value: int, max_value: int) -> None:
        base_img = self.hp_bar_base.image
        fill_img = self.hp_bar_fill.image
        width = base_img.get_width()
        height = base_img.get_height()
        screen.blit(base_img, (x, y))
        # Fit fill inside shaded center of the flat bar
        # Constrain fill to the lighter inner bar region
        pad_x = 10
        pad_y = 6
        inner_w = max(0, width - pad_x * 2)
        inner_h = max(0, height - pad_y * 2)
        ratio = max(0.0, min(1.0, value / max_value)) if max_value else 0.0
        fill_width = max(0, int(inner_w * ratio))
        if fill_width > 0 and inner_h > 0:
            scaled_fill = pg.transform.smoothscale(fill_img, (fill_width, inner_h))
            screen.blit(scaled_fill, (x + pad_x, y + pad_y))

    def _update_hp_display(self, dt: float) -> None:
        def _approach(current: float, target: float, step: float) -> float:
            if current < target:
                return min(target, current + step)
            if current > target:
                return max(target, current - step)
            return current
        player_max = float(self.player_monster["max_hp"]) if self.player_monster else 1.0
        enemy_max = float(self.wild_state.enemy_max_hp())
        # Use dt-scaled steps so the fill bar grows smoothly from 0 up to current HP
        player_step = max(0.0, player_max * dt * 0.25)
        enemy_step = max(0.0, enemy_max * dt * 0.25)
        self.player_hp_display = _approach(self.player_hp_display, float(self.player_hp), player_step)
        self.enemy_hp_display = _approach(self.enemy_hp_display, float(self.enemy_hp), enemy_step)
        # trigger a state send when host and HP moved
        if self.pvp_host and self.pvp_peer_id is not None:
            self.pvp_last_send = 0.0  # force near-immediate snapshot in update()

    def _buttons_ready(self) -> bool:
        return (
            not self.wild_state.fleeing
            and not self.wild_state.fled_done
            and not self.item_mode
            and not self.pending_enemy_turn
            and not self.defeat_overlay_active
        )

    def _draw_button_text(self, screen: pg.Surface, button: Button, text: str) -> None:
        label = self._font.render(text, True, (20, 20, 30))
        label_rect = label.get_rect(center=button.hitbox.center)
        screen.blit(label, label_rect)

    def _handle_attack(self) -> None:
        if not self.active or self.player_monster is None:
            return
        if not self._buttons_ready():
            return
        if self.item_mode:
            return
        if self.switch_mode:
            if self.switch_forced:
                self.message = "Select a new Pokemon before attacking!"
            else:
                self.message = "Finish choosing a Pokemon first."
            return
        if self.pvp_peer_id is not None and self.pvp_authoritative:
            try:
                from src.core.services import scene_manager
                game_scene = scene_manager.get_scene("game")
                online_manager = getattr(game_scene, "online_manager", None)
                if online_manager:
                    online_manager.send_battle_input(self.pvp_peer_id, {"type": "MOVE", "move": "ATTACK"})
                    self.message = "Waiting for opponent..."
                    return
            except Exception:
                pass
        if self.wild_state.is_wild:
            enemy_mon = dict(self.wild_state.monster or {})
            defender_name = enemy_mon.get("name") or self.wild_state.enemy_name(self)
        else:
            enemy_mon = {
                "name": self.current_enemy_name,
                "element": getattr(self.current_enemy, "element", None),
                "sprite_index": getattr(self.current_enemy, "sprite_index", None),
            }
            defender_name = enemy_mon.get("name", self.current_enemy_name)
        player_level = self.player_monster.get("level", 1)
        attack_value = self.player_monster.get("attack", player_level * PLAYER_ATTACK_MULT) + self.player_attack_buff
        enemy_level = self.wild_state.enemy_level(self)
        enemy_defense = self.wild_state.enemy_defense(self, ENEMY_DEFENSE_MULT)
        attacker_name = self.player_monster.get("name", "") if self.player_monster else ""
        base_damage = self._compute_damage(attack_value, enemy_defense, attacker_name, defender_name)
        modifier, eff_msg = self._elemental_modifier(self.player_monster, enemy_mon)
        enemy_damage = max(1, int(math.ceil(base_damage * modifier)))
        self.enemy_hp = max(0, self.enemy_hp - enemy_damage)
        msg = f"You dealt {enemy_damage} damage."
        if eff_msg:
            msg = f"{msg} {eff_msg}"
        self.message = msg
        self._start_attack_anim(target="enemy")
        self._sync_player_hp()
        if self.enemy_hp <= 0:
            if self.wild_state.is_wild:
                self.message = "Wild Pokemon is weak! Try catching it."
            else:
                self._end_battle(victory=True)
            return
        # schedule enemy turn to let player see effectiveness message
        self.pending_enemy_turn = True
        self.enemy_turn_delay = 1.2

    def _handle_switch_request(self) -> None:
        if not self.active or self.bag_ref is None:
            return
        if not self._buttons_ready():
            return
        if self.item_mode:
            return
        if self.switch_mode:
            return
        if not self._has_replacement_monster():
            self.message = "No healthy Pokemon available to switch."
            return
        self.message = "Choose a Pokemon to switch in."
        self._open_switch_menu(forced=False)

    def _enemy_turn(self) -> None:
        if not self._buttons_ready():
            return
        if self.wild_state.fleeing or self.wild_state.fled_done:
            return
        self.pending_enemy_turn = False
        attack_value = self.wild_state.enemy_attack(self, ENEMY_ATTACK_MULT)
        player_level = self.player_monster.get("level", 1)
        player_defense = self.player_monster.get("defense", player_level * PLAYER_DEFENSE_MULT) * self.player_defense_mult
        attacker_name = self.current_enemy_name if self.current_enemy_name else ""
        enemy_idx = getattr(self.current_enemy, "sprite_index", None)
        enemy_species = SPRITE_NAME_MAP.get(int(enemy_idx)) if enemy_idx is not None else attacker_name
        defender_name = self.player_monster.get("name", "") if self.player_monster else ""
        base_damage = self._compute_damage(attack_value, player_defense, enemy_species or attacker_name, defender_name)
        if self.wild_state.is_wild:
            enemy_mon = dict(self.wild_state.monster or {})
        else:
            enemy_mon = {
                "name": self.current_enemy_name,
                "element": getattr(self.current_enemy, "element", None),
                "sprite_index": getattr(self.current_enemy, "sprite_index", None),
            }
        modifier, eff_msg = self._elemental_modifier(enemy_mon, self.player_monster)
        damage = max(1, int(math.ceil(base_damage * modifier)))
        self.player_hp = max(0, self.player_hp - damage)
        target_name = self.player_monster.get("name", "you") if self.player_monster else "you"
        msg = f"{self.current_enemy_name} dealt {damage} damage to {target_name}."
        if eff_msg:
            msg = f"{msg} {eff_msg}"
        self.message = msg
        self._start_attack_anim(target="player")
        self._sync_player_hp()
        if self.player_hp <= 0:
            if self._has_replacement_monster():
                self.message = f"{self.player_monster['name']} fainted! Choose another Pokemon."
                self.fainted_count += 1
                if self.fainted_count >= 3:
                    self._end_battle(victory=False)
                    return
                self._open_switch_menu(forced=True)
                return
            self._end_battle(victory=False)

    def _handle_run(self) -> None:
        if not self.active:
            return
        if not self._buttons_ready():
            return
        if self.item_mode:
            return
        if self.switch_mode:
            if self.switch_forced:
                self.message = "Select a Pokemon to continue the battle!"
            else:
                self.message = "Finish switching or press Esc to cancel."
            return
        if self.pvp_peer_id is not None and self.pvp_authoritative:
            try:
                from src.core.services import scene_manager
                game_scene = scene_manager.get_scene("game")
                online_manager = getattr(game_scene, "online_manager", None)
                if online_manager:
                    online_manager.send_battle_input(self.pvp_peer_id, {"type": "RUN"})
                    self.message = "You ran away..."
                    return
            except Exception:
                pass
        self.message = "You ran away..."
        self._skip_defeat_overlay = True
        self._end_battle(victory=False)

    def _end_battle(self, victory: bool) -> None:
        if victory and self.current_enemy:
            self.current_enemy.defeated = True
            reward_data = self._build_reward_data()
            try:
                game_scene = scene_manager.get_scene("game")
                if game_scene and hasattr(game_scene, "queue_reward"):
                    game_scene.queue_reward(reward_data)
                    setattr(game_scene, "just_battled", True)
                if game_scene and hasattr(game_scene, "game_manager"):
                    game_scene.game_manager.pathfinder.clear_cache()
            except Exception:
                pass
            self.active = False
            self.switch_mode = False
            self.item_mode = False
            self.switch_forced = False
            self.switch_options.clear()
            self._switch_rect_cache.clear()
            self._item_rect_cache.clear()
            self.attack_target = None
            self.current_enemy = None
            self.wild_state.reset()
            scene_manager.change_scene("game")
            return
        if victory:
            if self.wild_state.is_wild:
                try:
                    game_scene = scene_manager.get_scene("game")
                    if game_scene and hasattr(game_scene, "on_wild_victory"):
                        game_scene.on_wild_victory()
                except Exception:
                    pass
            self._finalize_victory()
            return
        if self.defeat_overlay_active:
            return
        if self._skip_defeat_overlay:
            self._skip_defeat_overlay = False
            self._cleanup_battle_state()
            scene_manager.change_scene("game")
            return
        # Start defeat overlay sequence
        self.defeat_overlay_active = True
        self.defeat_timer = 0.0
        self.defeat_sound_played = False
        self.pending_enemy_turn = False
        self.switch_mode = False
        self.item_mode = False
        self.switch_forced = False
        self.switch_options.clear()
        self._switch_rect_cache.clear()
        self._item_rect_cache.clear()
        self.attack_target = None

    def _finalize_victory(self) -> None:
        self._cleanup_battle_state()
        scene_manager.change_scene("game")

    def _finalize_defeat(self) -> None:
        self.defeat_overlay_active = False
        self.defeat_timer = 0.0
        self.defeat_sound_played = False
        try:
            scene_manager.get_scene("game").__setattr__("just_battled", True)
        except Exception:
            pass
        self._cleanup_battle_state()
        scene_manager.change_scene("game")

    def _cleanup_battle_state(self) -> None:
        self.active = False
        self.switch_mode = False
        self.item_mode = False
        self.switch_forced = False
        self.switch_options.clear()
        self._switch_rect_cache.clear()
        self._item_rect_cache.clear()
        self.attack_target = None
        self.current_enemy = None
        self.wild_state.reset()
        self._skip_defeat_overlay = False
        self.defeat_overlay_active = False
        self.defeat_timer = 0.0
        self.defeat_sound_played = False

    def _class_stage(self, name: str) -> int:
        """Return evolutionary stage index (0 base, 1 mid, 2 final) for known chains."""
        chains = [
            ["Orchynx", "Metalynx", "Mega Metalynx"],
            ["Raptorch", "Archilles", "Mega Archilles"],
            ["Eletux", "Electruxo", "Mega Electruxo"],
        ]
        for chain in chains:
            if name in chain:
                return min(2, chain.index(name))
        return 0

    def _class_multiplier(self, name: str) -> float:
        return [1.0, 1.25, 1.5][self._class_stage(name)] if name else 1.0

    def _compute_damage(self, attack_value: float, defense_value: float, attacker_name: str = "", defender_name: str = "") -> int:
        """
        Compute damage with class-based multiplier and stage advantage.
        - Attack scaled by attacker class (base/mid/final).
        - If attacker is lower stage than defender, damage is reduced; if higher, slightly boosted.
        """
        att_stage = self._class_stage(attacker_name) if attacker_name else 0
        def_stage = self._class_stage(defender_name) if defender_name else 0
        class_mult = [1.0, 1.25, 1.5][att_stage]
        scaled_atk = attack_value * class_mult
        base = scaled_atk * 1.2 - defense_value * 0.5
        floor = scaled_atk * 0.2  # ensure some scaling even if defense is high
        dmg = max(base, floor, 1.0)
        stage_diff = att_stage - def_stage
        if stage_diff < 0:
            dmg *= 0.85 ** abs(stage_diff)
        elif stage_diff > 0:
            dmg *= 1.1 ** stage_diff
        return max(1, int(math.ceil(dmg)))

    def _build_reward_data(self) -> dict[str, object]:
        enemy_name = getattr(self.current_enemy, "name", "Trainer") if self.current_enemy else "Trainer"
        level = int(getattr(self.current_enemy, "level", 12) or 12)
        coins = max(100, 50 + level * 20)
        items: list[dict[str, object]] = [
            {"name": "Heal Potion", "sprite_path": "ingame_ui/potion.png", "count": 1},
            {"name": "Strength Potion", "sprite_path": "ingame_ui/strpotion.png", "count": 1},
        ]
        return {"enemy_name": enemy_name, "coins": coins, "items": items}

    def _start_attack_anim(self, target: str) -> None:
        self.attack_anim_timer = 0.5
        self.attack_target = target
        if target == "enemy":
            if self.player_attack:
                self.player_anim = self.player_attack
                self.player_attack.accumulator = 0.0
            self.enemy_anim = self.enemy_idle
            attacker_rect = self._player_draw_rect
            target_rect = self._enemy_draw_rect
        else:
            if self.enemy_attack:
                self.enemy_anim = self.enemy_attack
                self.enemy_attack.accumulator = 0.0
            self.player_anim = self.player_idle
            attacker_rect = self._enemy_draw_rect
            target_rect = self._player_draw_rect
        self.attack_start = (target_rect.centerx, target_rect.centery - 40)
        self.attack_end = (attacker_rect.centerx, attacker_rect.centery - 40)

    def _update_attack_anim(self, dt: float) -> None:
        if self.attack_anim_timer > 0:
            self.attack_anim_timer = max(0.0, self.attack_anim_timer - dt)
            if self.attack_anim_timer == 0:
                self.attack_target = None
                self.player_anim = self.player_idle
                self.enemy_anim = self.enemy_idle
                self.attack_frame_index = -1
                self.attack_start = None
                self.attack_end = None
    def _draw_attack_effect(self, screen: pg.Surface, attacker_rect: pg.Rect, target_rect: pg.Rect) -> None:
        if self.attack_anim_timer <= 0 or self.attack_target is None:
            return
        # Play frames in reverse order and travel from target back to attacker
        progress = 1 - (self.attack_anim_timer / 0.5)
        frames = self.player_attack_effects if self.attack_target == "enemy" else self.enemy_attack_effects
        frame_count = len(frames)
        index = max(0, min(frame_count - 1, int(progress * frame_count)))
        # reverse order
        frame = frames[-(index + 1)]
        effect_rect = frame.image.get_rect()
        start_pos = self.attack_start or (attacker_rect.centerx, attacker_rect.centery - 40)
        end_pos = self.attack_end or (target_rect.centerx, target_rect.centery - 40)
        # Move from target toward attacker (reversed direction)
        pos_x = end_pos[0] + (start_pos[0] - end_pos[0]) * progress
        pos_y = end_pos[1] + (start_pos[1] - end_pos[1]) * progress
        effect_rect.center = (int(pos_x), int(pos_y))
        # Flip horizontally so sprite faces the travel direction (target -> attacker)
        dx = start_pos[0] - end_pos[0]
        flipped_img = frame.image
        if dx < 0:
            flipped_img = pg.transform.flip(frame.image, True, False)
        screen.blit(flipped_img, effect_rect)

    def _draw_catch_effect(self, screen: pg.Surface) -> None:
        if self.catch_anim_timer <= 0 or not (self.catch_start and self.catch_end):
            return
        progress = 1.0 - (self.catch_anim_timer / 0.6)
        pos_x = self.catch_start[0] + (self.catch_end[0] - self.catch_start[0]) * progress
        pos_y = self.catch_start[1] + (self.catch_end[1] - self.catch_start[1]) * progress
        rect = self.catch_effect.image.get_rect(center=(int(pos_x), int(pos_y)))
        screen.blit(self.catch_effect.image, rect)

    def _sync_player_hp(self) -> None:
        if self.player_monster is not None:
            self.player_monster["hp"] = max(0, self.player_hp)

    def _calculate_damage(self, attack_value: float, defense_value: float, defender_max_hp: float) -> int:
        defense_value = max(1.0, defense_value)
        ratio = max(0.2, attack_value / defense_value)
        base = max(1.0, defender_max_hp / 8.0)
        return max(1, int(base * ratio))

    def _monster_element(self, monster: dict | None) -> str | None:
        if not monster:
            return None
        element = monster.get("element")
        if element:
            return str(element).lower()
        # Try inference by name/sprite path/index
        if "sprite_index" not in monster and "sprite_path" not in monster:
            # attempt to add sprite_index from digits in sprite_path if missing
            path = str(monster.get("sprite_path", ""))
            digits = "".join(ch for ch in path if ch.isdigit())
            if digits:
                try:
                    monster["sprite_index"] = int(digits)
                except ValueError:
                    pass
        if "element" not in monster or monster.get("element") is None:
            idx = monster.get("sprite_index")
            if idx is not None and isinstance(idx, int):
                inferred_idx = SPRITE_ELEMENT_MAP.get(idx)
                if inferred_idx:
                    monster["element"] = inferred_idx
        inferred = _infer_element(monster) if monster else None
        if inferred:
            monster["element"] = inferred
        return inferred

    def _elemental_modifier(self, attacker: dict | None, defender: dict | None) -> tuple[float, str | None]:
        atk_el = self._monster_element(attacker)
        def_el = self._monster_element(defender)
        if not atk_el or not def_el:
            return 1.0, None
        if atk_el == def_el:
            return 1.0, "good attack"
        bonus_pairs = {
            ("water", "fire"),
            ("fire", "grass"),
            ("grass", "water"),
        }
        penalty_pairs = {
            ("fire", "water"),
            ("water", "grass"),
            ("grass", "fire"),
        }
        if (atk_el, def_el) in bonus_pairs:
            return 1.15, "your attack is very effective"
        if (atk_el, def_el) in penalty_pairs:
            return 0.85, "your attack is not very effective"
        return 1.0, None

    def _attack_effect_frames_for_element(self, element: str | None, fallback_idx: int) -> list[Sprite]:
        # Use single-sprite effects per element
        if element:
            el = element.lower()
            if el == "water":
                return [Sprite("attack/attack3.png", (150, 150))]
            if el == "fire":
                return [Sprite("attack/attack5.png", (150, 150))]
            if el == "grass":
                spr = Sprite("attack/attack7.png", (220, 220))
                # brighten the sprite
                surf = spr.image.copy()
                surf.fill((70, 70, 70), special_flags=pg.BLEND_RGB_ADD)
                spr.image = surf
                return [spr]
        return self._load_attack_effect_frames(fallback_idx)

    def _layout_buttons(self, wild: bool) -> None:
        button_size = self.attack_button.hitbox.size
        center_x = GameSettings.SCREEN_WIDTH // 2
        button_y = self.attack_button.hitbox.y
        step = button_size[0] + 80
        if wild:
            # catch, attack, switch, items, run (left to right)
            catch_center = center_x - 2 * step
            attack_center = center_x - step
            switch_center = center_x
            item_center = center_x + step
            run_center = center_x + 2 * step
        else:
            # attack, switch, items, run (catch unused)
            # align midpoint of switch & items to screen center
            mid = center_x
            switch_center = mid - step // 2
            item_center = mid + step // 2
            attack_center = switch_center - step
            catch_center = item_center + step  # placeholder
            run_center = item_center + step
        positions = {
            "attack": attack_center - button_size[0] // 2,
            "catch": catch_center - button_size[0] // 2,
            "switch": switch_center - button_size[0] // 2,
            "item": item_center - button_size[0] // 2,
            "run": run_center - button_size[0] // 2,
        }
        self.attack_button.hitbox.topleft = (positions["attack"], button_y)
        self.catch_button.hitbox.topleft = (positions["catch"], button_y)
        self.switch_button.hitbox.topleft = (positions["switch"], button_y)
        self.item_button.hitbox.topleft = (positions["item"], button_y)
        self.run_button.hitbox.topleft = (positions["run"], button_y)

    def _load_attack_effect_frames(self, idx: int) -> list[Sprite]:
        assets = getattr(self, "attack_assets", [f"attack/attack{i}.png" for i in range(1, 8)])
        if not assets:
            return []
        start = (idx - 1) % len(assets)
        ordered = assets[start:] + assets[:start]
        return [Sprite(path, (150, 150)) for path in ordered]

    def _open_switch_menu(self, forced: bool) -> None:
        if self.bag_ref is None:
            return
        self.switch_mode = True
        self.switch_forced = forced
        self.switch_scroll_offset = 0.0
        self.switch_block_click = True
        self.switch_options.clear()
        self._switch_rect_cache.clear()
        indices = range(len(self.bag_ref.monsters))
        for idx in indices:
            monster = self.bag_ref.monsters[idx]
            option = {
                "index": idx,
                "monster": monster,
                "enabled": monster.get("hp", 0) > 0 and idx != self.bag_ref.active_index
            }
            self.switch_options.append(option)

    def _update_switch_menu(self, dt: float) -> None:
        if not self.switch_mode:
            return
        self._refresh_switch_options()
        scroll_delta = 0.0
        if input_manager.mouse_wheel != 0:
            scroll_delta -= input_manager.mouse_wheel * dt * 400
        if input_manager.key_down(pg.K_UP):
            scroll_delta -= 150 * dt
        if input_manager.key_down(pg.K_DOWN):
            scroll_delta += 150 * dt
        if scroll_delta != 0.0:
            self.switch_scroll_offset += scroll_delta
        entries = self._compute_switch_layout()
        if self.switch_block_click:
            if not input_manager.mouse_pressed(1):
                self.switch_block_click = False
        elif input_manager.mouse_pressed(1):
            mx, my = input_manager.mouse_pos
            for option, rect in entries:
                if option["enabled"] and rect.collidepoint(mx, my):
                    self._perform_switch(option["index"])
                    return
        if not self.switch_forced and (input_manager.mouse_pressed(3) or input_manager.key_pressed(pg.K_ESCAPE)):
            self.switch_mode = False
            self.switch_options.clear()
            self._switch_rect_cache.clear()
            self.switch_scroll_offset = 0.0

    def _draw_switch_overlay(self, screen: pg.Surface) -> None:
        self._overlay_surface.fill((0, 0, 0, 150))
        screen.blit(self._overlay_surface, (0, 0))
        panel = self.switch_panel_rect
        pg.draw.rect(screen, (242, 246, 255), panel, border_radius=18)
        pg.draw.rect(screen, (70, 94, 150), panel, width=3, border_radius=18)
        title = "Choose a Pokemon!" if self.switch_forced else "Switch Pokemon"
        title_surf = self._font.render(title, True, (24, 30, 52))
        screen.blit(title_surf, (panel.centerx - title_surf.get_width() // 2, panel.y + 18))
        subtitle = "Select a partner to send out." if not self.switch_forced else "Your Pokemon fainted! Pick another."
        subtitle_surf = self._small_font.render(subtitle, True, (60, 70, 100))
        screen.blit(subtitle_surf, (panel.centerx - subtitle_surf.get_width() // 2, panel.y + 60))
        entries = self._switch_rect_cache or self._compute_switch_layout()
        content_rect = self._switch_content_rect
        list_surface = pg.Surface(content_rect.size, pg.SRCALPHA)
        mouse_pos = input_manager.mouse_pos
        if not entries:
            empty_text = self._small_font.render("No healthy Pokemon available.", True, (80, 82, 90))
            screen.blit(empty_text, (panel.centerx - empty_text.get_width() // 2, panel.centery))
        else:
            for option, rect in entries:
                local_rect = rect.copy()
                local_rect.x -= content_rect.x
                local_rect.y -= content_rect.y
                if local_rect.bottom < 0 or local_rect.top > content_rect.height:
                    continue
                hovered = rect.collidepoint(mouse_pos)
                self._draw_switch_card(list_surface, local_rect, option, hovered)
        screen.blit(list_surface, content_rect.topleft)
        if not self.switch_forced:
            hint = self._small_font.render("Right-click or press Esc to cancel.", True, (70, 76, 110))
            screen.blit(hint, (panel.centerx - hint.get_width() // 2, panel.bottom - 36))

    # ----- Item use overlay -----
    def _open_item_menu(self) -> None:
        if not self.active or self.bag_ref is None:
            return
        if not self._buttons_ready():
            return
        if self.switch_mode:
            return
        self.item_mode = True
        self.item_scroll_offset = 0.0
        self.item_block_click = True
        self.item_options.clear()
        self._item_rect_cache.clear()
        allowed = {"Heal Potion", "Strength Potion", "Defense Potion", "Glock"}
        for item in self.bag_ref.items:
            name = str(item.get("name", ""))
            if name not in allowed:
                continue
            if item.get("count", 0) <= 0:
                continue
            self.item_options.append(item)
        if not self.item_options:
            self.item_mode = False
            self.message = "No usable items."

    def _update_item_menu(self, dt: float) -> None:
        if not self.item_mode:
            return
        scroll_delta = 0.0
        if input_manager.mouse_wheel != 0:
            scroll_delta -= input_manager.mouse_wheel * dt * 400
        if input_manager.key_down(pg.K_UP):
            scroll_delta -= 150 * dt
        if input_manager.key_down(pg.K_DOWN):
            scroll_delta += 150 * dt
        self.item_scroll_offset = max(0.0, self.item_scroll_offset + scroll_delta)
        entries = self._item_rect_cache or self._compute_item_layout()
        if self.item_block_click:
            if not input_manager.mouse_pressed(1):
                self.item_block_click = False
        elif input_manager.mouse_pressed(1):
            mx, my = input_manager.mouse_pos
            for option, rect in entries:
                if rect.collidepoint(mx, my):
                    self._perform_item_use(option)
                    return
        if input_manager.mouse_pressed(3) or input_manager.key_pressed(pg.K_ESCAPE):
            self.item_mode = False
            self._item_rect_cache.clear()

    def _compute_item_layout(self) -> list[tuple[dict[str, object], pg.Rect]]:
        panel = self.switch_panel_rect
        content_rect = getattr(self, "_switch_content_rect", pg.Rect(
            panel.x + 20,
            panel.y + 100,
            panel.width - 40,
            panel.height - 160
        ))
        self._switch_content_rect = content_rect
        entries: list[tuple[dict[str, object], pg.Rect]] = []
        y = content_rect.y - self.item_scroll_offset
        card_h = 90
        for item in self.item_options:
            rect = pg.Rect(content_rect.x, y, content_rect.width, card_h)
            entries.append((item, rect))
            y += card_h + 8
        self._item_rect_cache = entries
        return entries

    def _draw_item_overlay(self, screen: pg.Surface) -> None:
        self._overlay_surface.fill((0, 0, 0, 150))
        screen.blit(self._overlay_surface, (0, 0))
        panel = self.switch_panel_rect
        pg.draw.rect(screen, (240, 245, 255), panel, border_radius=18)
        pg.draw.rect(screen, (70, 94, 150), panel, width=3, border_radius=18)
        title_surf = self._font.render("Use Item", True, (24, 30, 52))
        screen.blit(title_surf, (panel.centerx - title_surf.get_width() // 2, panel.y + 18))
        subtitle_surf = self._small_font.render("Click an item to use it.", True, (60, 70, 100))
        screen.blit(subtitle_surf, (panel.centerx - subtitle_surf.get_width() // 2, panel.y + 60))

        entries = self._item_rect_cache or self._compute_item_layout()
        content_rect = self._switch_content_rect
        list_surface = pg.Surface(content_rect.size, pg.SRCALPHA)
        mouse_pos = input_manager.mouse_pos
        if not entries:
            empty_text = self._small_font.render("No usable items.", True, (80, 82, 90))
            screen.blit(empty_text, (panel.centerx - empty_text.get_width() // 2, panel.centery))
        else:
            for item, rect in entries:
                local_rect = rect.copy()
                local_rect.x -= content_rect.x
                local_rect.y -= content_rect.y
                if local_rect.bottom < 0 or local_rect.top > content_rect.height:
                    continue
                hovered = rect.collidepoint(mouse_pos)
                self._draw_item_card(list_surface, local_rect, item, hovered)
        screen.blit(list_surface, content_rect.topleft)
        hint = self._small_font.render("Right-click or press Esc to cancel.", True, (70, 76, 110))
        screen.blit(hint, (panel.centerx - hint.get_width() // 2, panel.bottom - 36))

    def _draw_reward_overlay(self, screen: pg.Surface) -> None:
        self._overlay_surface.fill((0, 0, 0, 170))
        screen.blit(self._overlay_surface, (0, 0))
        panel_w, panel_h = 520, 320
        panel = pg.Rect(
            GameSettings.SCREEN_WIDTH // 2 - panel_w // 2,
            GameSettings.SCREEN_HEIGHT // 2 - panel_h // 2,
            panel_w,
            panel_h
        )
        pg.draw.rect(screen, (240, 245, 255), panel, border_radius=18)
        pg.draw.rect(screen, (70, 94, 150), panel, width=3, border_radius=18)
        enemy_name = ""
        coins = 0
        items = []
        if self.reward_data:
            enemy_name = str(self.reward_data.get("enemy_name", "Trainer"))
            coins = int(self.reward_data.get("coins", 0) or 0)
            items = list(self.reward_data.get("items", []))
        title = self._font.render("Victory!", True, (24, 30, 52))
        screen.blit(title, (panel.centerx - title.get_width() // 2, panel.y + 16))
        sub_txt = f"Defeated {enemy_name}" if enemy_name else "Defeated trainer"
        subtitle = self._small_font.render(sub_txt, True, (60, 70, 100))
        screen.blit(subtitle, (panel.centerx - subtitle.get_width() // 2, panel.y + 56))
        y = panel.y + 110
        coin_text = self._entry_font.render(f"Coins: +{coins}", True, (20, 40, 70))
        screen.blit(coin_text, (panel.x + 40, y))
        y += 44
        if items:
            screen.blit(self._entry_font.render("Items:", True, (20, 40, 70)), (panel.x + 40, y))
            y += 32
            for it in items:
                name = str(it.get("name", "Item"))
                count = int(it.get("count", 1) or 1)
                line = self._small_font.render(f"- {name} x{count}", True, (40, 60, 90))
                screen.blit(line, (panel.x + 60, y))
                y += 26
        hint = self._small_font.render("Press SPACE/ENTER or click to continue", True, (80, 90, 120))
        screen.blit(hint, (panel.centerx - hint.get_width() // 2, panel.bottom - 46))

    def _draw_item_card(self, surface: pg.Surface, rect: pg.Rect, item: dict[str, object], hovered: bool) -> None:
        base_color = (35, 45, 70)
        border_color = (90, 120, 190)
        if hovered:
            base_color = (48, 62, 95)
            border_color = (120, 180, 240)
        pg.draw.rect(surface, base_color, rect, border_radius=10)
        pg.draw.rect(surface, border_color, rect, width=2, border_radius=10)
        name = str(item.get("name", "Item"))
        icon = self._get_switch_icon(item.get("sprite_path", ""), (72, 72) if "glock" in name.lower() else (48, 48))
        icon_rect = icon.get_rect()
        icon_rect.midleft = (rect.x + 40, rect.centery)
        surface.blit(icon, icon_rect)
        text_x = icon_rect.right + 18
        count = int(item.get("count", 0))
        name_text = self._entry_font.render(f"{name} (x{count})", True, (255, 255, 255))
        surface.blit(name_text, (text_x, rect.y + 14))
        desc = ""
        if name.lower().startswith("heal"):
            desc = "Full heal"
        elif name.lower().startswith("strength"):
            desc = "+2 Attack"
        elif name.lower().startswith("defense"):
            desc = "+30% Defense"
        elif name.lower().startswith("glock"):
            desc = "End battle"
        desc_text = self._entry_font.render(desc, True, (200, 220, 200))
        surface.blit(desc_text, (text_x, rect.y + 50))

    def _perform_item_use(self, item: dict[str, object]) -> None:
        if self.bag_ref is None:
            return
        name = str(item.get("name", ""))
        sprite_path = str(item.get("sprite_path", "ingame_ui/potion.png"))
        self.item_mode = False
        self._item_rect_cache.clear()
        # Consume the item
        self.bag_ref.add_item(name, sprite_path, -1)
        msg = f"Used {name}!"
        if name.lower().startswith("heal"):
            self.player_hp = self.player_monster["max_hp"]
            self._sync_player_hp()
            msg = "HP fully restored!"
            self.pending_enemy_turn = True
            self.enemy_turn_delay = 0.4
        elif name.lower().startswith("strength"):
            self.player_attack_buff += 2.0
            msg = "Attack increased!"
            self.pending_enemy_turn = True
            self.enemy_turn_delay = 0.4
        elif name.lower().startswith("defense"):
            self.player_defense_mult *= 1.3
            msg = "Defense increased!"
            self.pending_enemy_turn = True
            self.enemy_turn_delay = 0.4
        elif name.lower().startswith("glock"):
            msg = "Bang!"
            self._use_glock_special()
        else:
            self.pending_enemy_turn = True
            self.enemy_turn_delay = 0.4
        self.message = msg

    def _use_glock_special(self) -> None:
        self.pending_enemy_turn = False
        self.enemy_turn_delay = 0.0
        # Play gun SFX
        try:
            sound_manager.play_sound("RBY 198 GUN.mp3", volume=1.0)
        except Exception:
            pass
        self.glock_flash_timer = 0.3
        self.glock_end_timer = 0.3
        if self.current_enemy:
            self.current_enemy.defeated = True
        # Auto-catch wild target if applicable
        if self.wild_state.is_wild and self.bag_ref is not None:
            self._catch_glock_monster()

    def _compute_switch_layout(self) -> list[tuple[dict[str, object], pg.Rect]]:
        panel = self.switch_panel_rect
        content_rect = pg.Rect(
            panel.x + 20,
            panel.y + 100,
            panel.width - 40,
            panel.height - 160
        )
        self._switch_content_rect = content_rect
        row_height = 70
        card_height = int(row_height * 1.25)
        spacing = 12
        total_rows = len(self.switch_options)
        total_height = max(0, total_rows * (card_height + spacing) - spacing)
        visible_height = content_rect.height
        self.switch_max_scroll = max(0.0, total_height - visible_height)
        self.switch_scroll_offset = max(0.0, min(self.switch_scroll_offset, self.switch_max_scroll))
        y = content_rect.y - self.switch_scroll_offset
        entries: list[tuple[dict[str, object], pg.Rect]] = []
        for option in self.switch_options:
            rect = pg.Rect(content_rect.x, y, content_rect.width, card_height)
            entries.append((option, rect))
            y += card_height + spacing
        self._switch_rect_cache = entries
        return entries

    def _draw_switch_card(self, surface: pg.Surface, rect: pg.Rect, option: dict[str, object], hovered: bool) -> None:
        monster = option["monster"]
        idx = option["index"]
        enabled = option["enabled"]
        is_active = self.bag_ref and idx == self.bag_ref.active_index
        base_color = (30, 38, 65)
        border_color = (70, 100, 150)
        if is_active:
            base_color = (45, 60, 100)
            border_color = (140, 200, 255)
        elif hovered and enabled:
            base_color = (58, 82, 138)
        if not enabled:
            base_color = (48, 48, 48)
            border_color = (90, 90, 90)
        pg.draw.rect(surface, base_color, rect, border_radius=10)
        pg.draw.rect(surface, border_color, rect, width=2, border_radius=10)
        icon = self._get_switch_icon(monster.get("sprite_path", ""), (48, 48))
        icon_rect = icon.get_rect()
        icon_rect.midleft = (rect.x + 40, rect.centery)
        surface.blit(icon, icon_rect)
        text_x = icon_rect.right + 18
        name = monster.get("name", "???")
        level = monster.get("level", 1)
        hp_value = monster.get("hp", 0)
        hp_max = monster.get("max_hp", max(1, hp_value))
        name_text = self._entry_font.render(name, True, (255, 255, 255))
        level_text = self._entry_font.render(f"Lv. {level}", True, (200, 220, 200))
        surface.blit(name_text, (text_x, rect.y + 10))
        surface.blit(level_text, (text_x, rect.y + 50))
        bar_width = rect.width - (text_x - rect.x) - 30
        hp_rect = pg.Rect(text_x, rect.bottom - 18, bar_width, 10)
        pg.draw.rect(surface, (55, 60, 80), hp_rect, border_radius=5)
        ratio = hp_value / hp_max if hp_max else 0
        fill_rect = hp_rect.copy()
        fill_rect.width = max(4, int(hp_rect.width * max(0.0, min(1.0, ratio))))
        pg.draw.rect(surface, (115, 220, 150), fill_rect, border_radius=5)
        hp_text = self._entry_font.render(f"{hp_value}/{hp_max} HP", True, (225, 255, 230))
        surface.blit(hp_text, (hp_rect.x, hp_rect.y - 37))

    def _refresh_switch_options(self) -> None:
        if self.bag_ref is None:
            return
        for option in self.switch_options:
            idx = option["index"]
            if 0 <= idx < len(self.bag_ref.monsters) and (self.allowed_indices is None or idx in self.allowed_indices):
                monster = self.bag_ref.monsters[idx]
                option["monster"] = monster
                option["enabled"] = monster.get("hp", 0) > 0 and idx != self.bag_ref.active_index

    def _perform_switch(self, new_index: int) -> None:
        if self.bag_ref is None:
            return
        if not (0 <= new_index < len(self.bag_ref.monsters)):
            return
        if self.allowed_indices is not None and new_index not in self.allowed_indices:
            return
        if new_index == self.bag_ref.active_index:
            return
        if self.pvp_peer_id is not None:
            # Apply locally for instant feedback, also inform server
            self._set_active_monster(new_index)
            self.switch_mode = False
            self.switch_forced = False
            self.switch_options.clear()
            self._switch_rect_cache.clear()
            self.switch_scroll_offset = 0.0
            if self.player_monster:
                self.message = f"Go {self.player_monster['name']}!"
            self.player_hp_display = float(self.player_hp)
            self.pending_enemy_turn = False
            self.enemy_turn_delay = 0.0
            from src.core.services import scene_manager
            game_scene = scene_manager.get_scene("game")
            online_manager = getattr(game_scene, "online_manager", None)
            if online_manager:
                online_manager.send_battle_input(self.pvp_peer_id, {"type": "SWITCH", "to": int(new_index)})
            return
        self._set_active_monster(new_index)
        self.switch_mode = False
        self.switch_forced = False
        self.switch_options.clear()
        self._switch_rect_cache.clear()
        self.switch_scroll_offset = 0.0
        if self.player_monster:
            self.message = f"Go {self.player_monster['name']}!"
        self.player_hp_display = float(self.player_hp)
        self.pending_enemy_turn = False
        self.enemy_turn_delay = 0.0

    def _has_replacement_monster(self) -> bool:
        if self.bag_ref is None:
            return False
        candidates = range(len(self.bag_ref.monsters))
        for idx in candidates:
            monster = self.bag_ref.monsters[idx]
            if monster.get("hp", 0) > 0 and idx != self.bag_ref.active_index:
                return True
        return False

    def _find_next_healthy_monster(self) -> int | None:
        if self.bag_ref is None:
            return None
        candidates = range(len(self.bag_ref.monsters))
        for idx in candidates:
            monster = self.bag_ref.monsters[idx]
            if monster.get("hp", 0) > 0:
                return idx
        return None

    def _set_active_monster(self, index: int) -> None:
        if self.bag_ref is None:
            return
        if not (0 <= index < len(self.bag_ref.monsters)):
            return
        # allow switching to any monster
        monster = self.bag_ref.monsters[index]
        self.bag_ref.set_active_monster(index)
        self.player_monster = monster
        max_hp = monster.get("max_hp", max(1, monster.get("hp", 1)))
        monster["max_hp"] = max_hp
        current_hp = max(0, min(monster.get("hp", max_hp), max_hp))
        monster["hp"] = current_hp
        self.player_hp = current_hp
        sprite_idx = self._extract_sprite_index(monster.get("sprite_path", ""))
        idle_path = f"sprites/sprite{sprite_idx}_idle.png"
        attack_path = f"sprites/sprite{sprite_idx}_attack.png"
        try:
            self.player_idle = Animation(idle_path, ["idle"], 4, (240, 240))
            self.player_attack = Animation(attack_path, ["idle"], 4, (240, 240))
        except Exception as exc:
            Logger.warning(f"Failed to load sprite {sprite_idx}: {exc}")
            self.player_idle = Animation("sprites/sprite1_idle.png", ["idle"], 4, (240, 240))
            self.player_attack = Animation("sprites/sprite1_attack.png", ["idle"], 4, (240, 240))
        self.player_idle.rect = self.player_base_rect.copy()
        self.player_attack.rect = self.player_base_rect.copy()
        self.player_anim = self.player_idle
        element = self._monster_element(monster)
        self.player_attack_effects = self._attack_effect_frames_for_element(element, sprite_idx)
        # send immediate state if host (legacy sync) when not using authoritative server
        if self.pvp_host and self.pvp_peer_id is not None and not self.pvp_authoritative:
            try:
                from src.core.services import scene_manager
                game_scene = scene_manager.get_scene("game")
                online_manager = getattr(game_scene, "online_manager", None)
                if online_manager:
                    online_manager.send_battle_state(self.pvp_peer_id, self._pvp_snapshot())
            except Exception:
                pass
        self.attack_target = None

    def _normalize_bag_names(self) -> None:
        """Ensure monsters in bag use canonical names based on sprite index."""
        if self.bag_ref is None:
            return
        for mon in self.bag_ref.monsters:
            idx = self._extract_sprite_index(mon.get("sprite_path", ""))
            if idx in SPRITE_NAME_MAP:
                mon["name"] = SPRITE_NAME_MAP[idx]

    def _catch_glock_monster(self) -> None:
        """Auto-add the wild monster to bag when glock is used."""
        if not (self.wild_state.is_wild and self.wild_state.monster and self.bag_ref):
            return
        monster = self.wild_state.build_caught_monster()
        if not monster:
            return
        self.bag_ref.add_monster(monster)
        # Allow gunshot to play before the victory jingle by delaying the overlay sound
        self._announce_wild_catch(monster, jingle_delay=0.6)

    def _announce_wild_catch(self, monster: dict[str, object], jingle_delay: float = 0.0) -> None:
        try:
            game_scene = scene_manager.get_scene("game")
            if game_scene and hasattr(game_scene, "show_catch_overlay"):
                game_scene.show_catch_overlay(monster, delay=jingle_delay)
        except Exception:
            pass

    def _extract_sprite_index(self, sprite_path: str) -> int:
        digits = "".join(ch for ch in sprite_path if ch.isdigit())
        if not digits:
            return 1
        try:
            return max(1, int(digits))
        except ValueError:
            return 1

    def _player_best_stats(self) -> dict[str, float]:
        """Return max hp/attack/defense/level across player's party."""
        best = {"hp": 0.0, "max_hp": 0.0, "attack": 0.0, "defense": 0.0, "level": 1.0}
        if not self.bag_ref:
            return best
        for mon in self.bag_ref.monsters:
            best["hp"] = max(best["hp"], float(mon.get("hp", 0)))
            best["max_hp"] = max(best["max_hp"], float(mon.get("max_hp", mon.get("hp", 0))))
            best["attack"] = max(best["attack"], float(mon.get("attack", 0)))
            best["defense"] = max(best["defense"], float(mon.get("defense", 0)))
            best["level"] = max(best["level"], float(mon.get("level", 1)))
        return best

    def _get_switch_icon(self, path: str, size: tuple[int, int]) -> pg.Surface:
        key = (path, size)
        cached = self._switch_icon_cache.get(key)
        if cached:
            return cached
        try:
            image = resource_manager.get_image(path)
        except Exception:
            image = None
        if image is None:
            surf = pg.Surface(size, pg.SRCALPHA)
            pg.draw.rect(surf, (255, 255, 255), surf.get_rect(), border_radius=8)
        else:
            # Special-case glock sprite sheet: take the first frame
            if "glock_17_no_suppressor" in path and image.get_width() > image.get_height():
                frame_w = image.get_width() // 7
                frame_h = image.get_height()
                frame = pg.Surface((frame_w, frame_h), pg.SRCALPHA)
                frame.blit(image, (0, 0), pg.Rect(0, 0, frame_w, frame_h))
                image = frame
            surf = pg.transform.smoothscale(image, size)
        self._switch_icon_cache[key] = surf
        return surf

    def _handle_catch(self) -> None:
        if self.wild_state.fleeing or self.wild_state.fled_done:
            self.message = "The wild Pokemon already ran away!"
            return
        if self.switch_mode:
            return
        if self.item_mode:
            return
        if not self._buttons_ready():
            return
        msg, success, enemy_turn, fled = self.wild_state.try_catch(self)
        if msg:
            self.message = msg
        if success:
            return
        if fled:
            return
        if enemy_turn:
            self._enemy_turn()
