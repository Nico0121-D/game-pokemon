import json
import random
from pathlib import Path
import pygame as pg
from src.core.services import scene_manager, input_manager
from src.utils import GameSettings
from src.data.bag import SPRITE_ELEMENT_MAP, SPRITE_NAME_MAP


_spawn_list: list[dict[str, object]] = []
_spawn_index: int = 0
_spawn_loaded: bool = False


def _load_spawn_order() -> None:
    """Load optional ordered wild spawns from saves/pokemon_spawn_order.json."""
    global _spawn_list, _spawn_index, _spawn_loaded
    if _spawn_loaded:
        return
    candidates = [
        Path("saves/pokemon_spawn_order.json"),
        Path(__file__).resolve().parents[2] / "saves" / "pokemon_spawn_order.json",
    ]
    for path in candidates:
        if not path.exists():
            continue
        try:
            with path.open("r", encoding="utf-8") as fp:
                data = json.load(fp)
            if isinstance(data, list):
                _spawn_list = [d for d in data if isinstance(d, dict)]
                _spawn_index = 0
                _spawn_loaded = True
                return
        except Exception:
            _spawn_list = []
            _spawn_index = 0
            _spawn_loaded = True
            return
    _spawn_loaded = True


def _next_ordered_mon() -> dict[str, object] | None:
    """Return the next ordered monster payload if a list is loaded."""
    global _spawn_index
    _load_spawn_order()
    if not _spawn_list:
        return None
    entry = _spawn_list[_spawn_index % len(_spawn_list)]
    _spawn_index += 1
    return _normalize_entry(entry)


def generate_wild_monster() -> dict[str, object]:
    """Create a random wild monster payload."""
    ordered = _next_ordered_mon()
    if ordered:
        return ordered
    sprite_idx = random.randint(1, 6)
    level = random.randint(8, 16)
    max_hp = 80 + level * 4
    element = SPRITE_ELEMENT_MAP.get(sprite_idx)
    name = SPRITE_NAME_MAP.get(sprite_idx, f"Wild Mon {sprite_idx}")
    return {
        "name": name,
        "hp": max_hp,
        "max_hp": max_hp,
        "level": level,
        "sprite_path": f"sprites/sprite{sprite_idx}_idle.png",
        "sprite_index": sprite_idx,
        "attack": 0.005 * level,
        "defense": 0.003 * level,
        "element": element,
    }


def _normalize_entry(entry: dict[str, object]) -> dict[str, object]:
    """Normalize a spawn-order entry to the battle payload format."""
    level = int(entry.get("level", 10))
    max_hp = int(entry.get("max_hp", entry.get("hp", 80)))
    name = str(entry.get("name", "Wild Mon"))
    sprite_path = str(entry.get("sprite_path", "menu_sprites/menusprite1.png"))
    # Derive sprite index from either name or path (menuspriteX.png => X)
    sprite_idx = 1
    for source in (sprite_path, name):
        digits = "".join(ch for ch in str(source) if ch.isdigit())
        if digits:
            try:
                sprite_idx = int(digits)
                break
            except ValueError:
                continue
    element = entry.get("element") or SPRITE_ELEMENT_MAP.get(sprite_idx)
    attack = float(entry.get("attack", 0.005 * level))
    defense = float(entry.get("defense", 0.003 * level))
    return {
        "name": name,
        "hp": max_hp,
        "max_hp": max_hp,
        "level": level,
        "sprite_path": f"sprites/sprite{sprite_idx}_idle.png",
        "menu_sprite_path": sprite_path,
        "sprite_index": sprite_idx,
        "attack": attack,
        "defense": defense,
        "element": element,
    }


def get_ordered_spawn_list() -> list[dict[str, object]]:
    """Return the full normalized spawn list (may be empty)."""
    _load_spawn_order()
    if not _spawn_list:
        return []
    return [_normalize_entry(entry) for entry in _spawn_list]


class WildEncounterManager:
    def __init__(self, cooldown: float = 1.5) -> None:
        self.cooldown = cooldown
        self._timer = 0.0

    def update(self, dt: float) -> None:
        if self._timer > 0:
            self._timer = max(0.0, self._timer - dt)

    def try_trigger(self, game_scene) -> None:
        """If player is on a wild zone and cooldown ready, start a wild battle."""
        if self._timer > 0:
            return
        player = game_scene.game_manager.player
        if player is None:
            return
        rect = player.animation.rect
        if not game_scene.game_manager.current_map.check_wild_zone(rect):
            game_scene.just_battled = False
            if hasattr(game_scene, "shop_overlay"):
                game_scene.shop_overlay.set_hint(None)
            return
        # Show hint and require SPACE to engage
        if hasattr(game_scene, "shop_overlay"):
            game_scene.shop_overlay.set_hint("Hit SPACE to catch!")
        if game_scene.just_battled:
            return
        if not input_manager.key_pressed(pg.K_SPACE):
            return
        wild_data = generate_wild_monster()
        battle_scene = scene_manager.get_scene("battle")
        if battle_scene and hasattr(battle_scene, "start_wild_battle"):
            started = battle_scene.start_wild_battle(wild_data)  # type: ignore[attr-defined]
            if started:
                scene_manager.change_scene("battle")
                self._timer = self.cooldown
                game_scene.just_battled = True


from src.sprites import Sprite, Animation
from src.utils import Logger


class WildBattleState:
    """Wild battle-specific state and helpers, kept separate from trainer battles."""

    def __init__(self) -> None:
        self.is_wild: bool = False
        self.monster: dict[str, object] | None = None
        self.catch_anim_timer: float = 0.0
        self.catch_start: tuple[int, int] | None = None
        self.catch_end: tuple[int, int] | None = None
        self.catch_effect = Sprite("ingame_ui/ball.png", (48, 48))
        self.catch_attempted: bool = False
        self.fleeing: bool = False
        self.flee_offset: float = 0.0
        self.fled_done: bool = False

    def reset(self) -> None:
        self.is_wild = False
        self.monster = None
        self.catch_anim_timer = 0.0
        self.catch_start = None
        self.catch_end = None
        self.catch_attempted = False
        self.fleeing = False
        self.flee_offset = 0.0
        self.fled_done = False

    def start_wild_battle(self, scene, wild_data: dict[str, object]) -> bool:
        """Initialize a wild battle using the provided data."""
        self.reset()
        self.is_wild = True
        self.monster = wild_data
        scene.active = True
        scene.current_enemy = None
        game_scene = scene_manager.get_scene("game")
        if game_scene is None or getattr(game_scene, "game_manager", None) is None:
            Logger.warning("Game scene not ready for battle.")
            scene.active = False
            return False
        bag = game_scene.game_manager.bag
        scene.bag_ref = bag
        if not bag.monsters:
            Logger.warning("No pokemon available in bag.")
            scene.active = False
            return False
        active_index = getattr(bag, "active_index", 0)
        scene.allowed_indices = list(range(min(3, len(bag.monsters))))  # start with first 3
        if active_index not in (scene.allowed_indices or []) or active_index >= len(bag.monsters):
            active_index = 0
        if not (0 <= active_index < len(bag.monsters)) or bag.monsters[active_index]["hp"] <= 0:
            next_index = scene._find_next_healthy_monster()
            if next_index is None:
                Logger.warning("Chosen Pokemon has 0 HP; cannot battle.")
                scene.active = False
                scene.current_enemy = None
                return False
            active_index = next_index
        scene.switch_mode = False
        scene.switch_forced = False
        scene.switch_options.clear()
        scene._switch_rect_cache.clear()
        scene.switch_scroll_offset = 0.0
        scene._set_active_monster(active_index)
        enemy_idx = int(wild_data.get("sprite_index", 3))
        scene.enemy_idle = Animation(f"sprites/sprite{enemy_idx}_idle.png", ["idle"], 4, (240, 240))
        scene.enemy_attack = Animation(f"sprites/sprite{enemy_idx}_attack.png", ["idle"], 4, (240, 240))
        scene.enemy_idle.rect = scene.enemy_base_rect.copy()
        scene.enemy_attack.rect = scene.enemy_base_rect.copy()
        scene.enemy_anim = scene.enemy_idle
        element = wild_data.get("element")
        scene.enemy_attack_effects = scene._attack_effect_frames_for_element(element, enemy_idx)
        scene.player_hp = scene.player_monster["hp"]
        scene.enemy_hp = int(wild_data.get("hp", 100))
        scene.message = "A wild Pokemon appeared!"
        scene.current_enemy_name = wild_data.get("name", "Wild Pokemon")  # type: ignore[assignment]
        return True

    def enemy_level(self, scene) -> int:
        if self.is_wild and self.monster:
            return int(self.monster.get("level", 12))
        return getattr(scene.current_enemy, "level", 12)

    def enemy_attack(self, scene, default_mult: float) -> float:
        if self.is_wild and self.monster:
            return float(self.monster.get("attack", self.enemy_level(scene) * default_mult))
        return getattr(scene.current_enemy, "attack", self.enemy_level(scene) * default_mult)

    def enemy_defense(self, scene, default_mult: float) -> float:
        if self.is_wild and self.monster:
            return float(self.monster.get("defense", self.enemy_level(scene) * default_mult))
        return getattr(scene.current_enemy, "defense", self.enemy_level(scene) * default_mult)

    def enemy_max_hp(self) -> int:
        if self.is_wild and self.monster:
            return int(self.monster.get("max_hp", 120))
        return 120

    def enemy_name(self, scene) -> str:
        if self.is_wild and self.monster:
            return str(self.monster.get("name", "Wild Pokemon"))
        return getattr(scene.current_enemy, "name", "Enemy")

    def try_catch(self, scene):
        """Attempt a catch; returns (message, success, trigger_enemy_turn, fled)."""
        if not (scene.active and self.is_wild):
            return None, False, False, False
        if self.catch_attempted:
            return "No more chances to throw a ball!", False, False, False
        if self.monster is None:
            return "No wild target to catch!", False, False, False
        if scene.switch_mode or scene.bag_ref is None:
            return None, False, False, False
        pokeball = None
        for item in scene.bag_ref.items:
            if item.get("name", "").lower() == "pokeball":
                pokeball = item
                break
        if pokeball is None or pokeball.get("count", 0) <= 0:
            return "No pokeballs left!", False, False, False
        self.catch_attempted = True
        pokeball["count"] = max(0, pokeball.get("count", 0) - 1)
        self._start_catch_anim(scene)
        enemy_max = max(1.0, float(self.enemy_max_hp()))
        hp_ratio = max(0.0, min(1.0, float(scene.enemy_hp) / enemy_max))
        base_chance = 0.30
        bonus = (1.0 - hp_ratio) * 0.5  # up to +50% when enemy is at 0 HP
        success_chance = max(0.10, min(0.95, base_chance + bonus))
        success = random.random() <= success_chance
        if success:
            name = self.monster.get("name", "Wild Mon") if self.monster else "Wild Mon"
            self._catch_wild(scene)
            return f"Caught {name}!", True, False, False
        name = self.monster.get("name", "Wild Mon") if self.monster else "Wild Mon"
        self.start_flee()
        return f"{name} ran away! Hit SPACE to escape.", False, False, True

    def build_caught_monster(self) -> dict[str, object] | None:
        """Build the bag payload for the current wild monster."""
        if not (self.is_wild and self.monster):
            return None
        sprite_idx = self.monster.get("sprite_index", 1)
        try:
            sprite_idx_int = int(sprite_idx)
        except (TypeError, ValueError):
            sprite_idx_int = 1
        menu_sprite_path = self.monster.get("menu_sprite_path")
        sprite_path = str(menu_sprite_path) if menu_sprite_path else f"menu_sprites/menusprite{sprite_idx_int}.png"
        name = SPRITE_NAME_MAP.get(sprite_idx_int, self.monster.get("name", "Wild Mon"))
        return {
            "name": name,
            "hp": self.monster.get("max_hp", 100),
            "max_hp": self.monster.get("max_hp", 100),
            "level": self.monster.get("level", 5),
            "sprite_path": sprite_path,
            "attack": self.monster.get("attack", 0.1),
            "defense": self.monster.get("defense", 0.05),
            "element": self.monster.get("element"),
        }

    def _catch_wild(self, scene) -> None:
        if not (self.is_wild and self.monster and scene.bag_ref):
            return
        monster = self.build_caught_monster()
        if monster is None:
            return
        scene.bag_ref.add_monster(monster)
        try:
            scene._announce_wild_catch(monster)
        except Exception:
            pass
        scene._end_battle(victory=True)

    def _start_catch_anim(self, scene) -> None:
        self.catch_anim_timer = 0.6
        attacker_rect = scene._player_draw_rect
        target_rect = scene._enemy_draw_rect
        self.catch_start = (attacker_rect.centerx, attacker_rect.centery - 40)
        self.catch_end = (target_rect.centerx, target_rect.centery + 40)

    def update(self, dt: float) -> None:
        if self.catch_anim_timer > 0:
            self.catch_anim_timer = max(0.0, self.catch_anim_timer - dt)
            if self.catch_anim_timer == 0:
                self.catch_start = None
                self.catch_end = None
        if self.fleeing:
            self.flee_offset += 600 * dt
            if self.flee_offset > GameSettings.SCREEN_WIDTH:
                self.fleeing = False
                self.fled_done = True

    def draw_effects(self, scene, screen) -> None:
        # Catch ball trajectory
        if self.catch_anim_timer > 0 and self.catch_start and self.catch_end:
            progress = 1.0 - (self.catch_anim_timer / 0.6)
            pos_x = self.catch_start[0] + (self.catch_end[0] - self.catch_start[0]) * progress
            pos_y = self.catch_start[1] + (self.catch_end[1] - self.catch_start[1]) * progress
            rect = self.catch_effect.image.get_rect(center=(int(pos_x), int(pos_y)))
            screen.blit(self.catch_effect.image, rect)

    def start_flee(self) -> None:
        self.fleeing = True
        self.flee_offset = 0.0
        self.fled_done = False
