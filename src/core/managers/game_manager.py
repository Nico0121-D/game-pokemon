from __future__ import annotations
from src.utils import Logger, GameSettings, Position, Teleport
from src.core.navigation import Pathfinder, default_nav_places
import json, os
import pygame as pg
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.maps.map import Map
    from src.entities.player import Player
    from src.entities.enemy_trainer import EnemyTrainer
    from src.entities.shop_npc import ShopNPC
    from src.entities.gamble_npc import GambleNPC
    from src.entities.heal_npc import HealNPC
    from src.data.bag import Bag

class GameManager:
    # Entities
    player: Player | None
    enemy_trainers: dict[str, list[EnemyTrainer]]
    shop_npcs: dict[str, list["ShopNPC"]]
    gamble_npcs: dict[str, list["GambleNPC"]]
    heal_npcs: dict[str, list[HealNPC]]
    bag: "Bag"
    
    # Map properties
    current_map_key: str
    maps: dict[str, Map]
    
    # Changing Scene properties
    should_change_scene: bool
    next_map: str
    
    def __init__(self, maps: dict[str, Map], start_map: str, 
                 player: Player | None,
                 enemy_trainers: dict[str, list[EnemyTrainer]],
                 shop_npcs: dict[str, list["ShopNPC"]] | None = None,
                 gamble_npcs: dict[str, list["GambleNPC"]] | None = None,
                 heal_npcs: dict[str, list[HealNPC]] | None = None,
                 bag: Bag | None = None):
                     
        from src.data.bag import Bag
        # Game Properties
        self.maps = maps
        self.current_map_key = start_map
        self.player = player
        self.enemy_trainers = enemy_trainers
        self.shop_npcs = shop_npcs if shop_npcs is not None else {}
        self.gamble_npcs = gamble_npcs if gamble_npcs is not None else {}
        self.heal_npcs = heal_npcs if heal_npcs is not None else {}
        self.bag = bag if bag is not None else Bag([], [])
        # Navigation helpers
        self.pathfinder = Pathfinder(self)
        self.nav_places = default_nav_places(self)
        
        # Check If you should change scene
        self.should_change_scene = False
        self.next_map = ""
        
    @property
    def current_map(self) -> Map:
        return self.maps[self.current_map_key]
        
    @property
    def current_enemy_trainers(self) -> list[EnemyTrainer]:
        return self.enemy_trainers[self.current_map_key]

    @property
    def current_shop_npcs(self):
        return self.shop_npcs.get(self.current_map_key, [])

    @property
    def current_gamble_npcs(self):
        return self.gamble_npcs.get(self.current_map_key, [])
    @property
    def current_gamble_npcs(self):
        return self.gamble_npcs.get(self.current_map_key, [])
    @property
    def current_heal_npcs(self):
        return self.heal_npcs.get(self.current_map_key, [])
        
    @property
    def current_teleporter(self) -> list[Teleport]:
        return self.maps[self.current_map_key].teleporters
    
    def switch_map(self, target: str) -> None:
        if target not in self.maps:
            Logger.warning(f"Map '{target}' not loaded; cannot switch.")
            return
        
        self.next_map = target
        self.should_change_scene = True
            
    def try_switch_map(self) -> None:
        if self.should_change_scene:
            self.current_map_key = self.next_map
            self.next_map = ""
            self.should_change_scene = False
            if self.player:
                self.player.position = self.maps[self.current_map_key].spawn

    def reload_current_map(self) -> None:
        """Hot-reload the current map TMX (keeps teleports/spawn)."""
        try:
            self.reload_map(self.current_map_key)
        except Exception as e:
            Logger.warning(f"Failed to reload map: {e}")

    def reload_map(self, map_key: str) -> None:
        """Reload a specific map by key."""
        try:
            if map_key not in self.maps:
                Logger.warning(f"Map {map_key} not loaded; cannot reload")
                return
            old = self.maps[map_key]
            from src.maps.map import Map
            new_map = Map(old.path_name, old.teleporters, old.spawn)
            self.maps[map_key] = new_map
            Logger.info(f"Reloaded map {old.path_name}")
        except Exception as e:
            Logger.warning(f"Failed to reload map {map_key}: {e}")

    def reload_all_maps(self) -> None:
        """Reload every map (useful after bulk TMX edits)."""
        for key in list(self.maps.keys()):
            self.reload_map(key)
            
    def check_collision(self, rect: pg.Rect) -> bool:
        if self.maps[self.current_map_key].check_collision(rect):
            return True
        for entity in self.enemy_trainers[self.current_map_key]:
            if getattr(entity, "defeated", False):
                continue
            if rect.colliderect(entity.animation.rect):
                return True
        
        return False
        
    def save(self, path: str) -> None:
        try:
            with open(path, "w") as f:
                json.dump(self.to_dict(), f, indent=2)
            Logger.info(f"Game saved to {path}")
        except Exception as e:
            Logger.warning(f"Failed to save game: {e}")
             
    @classmethod
    def load(cls, path: str) -> "GameManager | None":
        if not os.path.exists(path):
            Logger.error(f"No file found: {path}, ignoring load function")
            return None

        with open(path, "r") as f:
            data = json.load(f)
        return cls.from_dict(data)

    def to_dict(self) -> dict[str, object]:
        map_blocks: list[dict[str, object]] = []
        for key, m in self.maps.items():
            block = m.to_dict()
            block["enemy_trainers"] = [t.to_dict() for t in self.enemy_trainers.get(key, [])]
            block["shop_npcs"] = [n.to_dict() for n in self.shop_npcs.get(key, [])]
            block["gamble_npcs"] = [n.to_dict() for n in self.gamble_npcs.get(key, [])]
            block["heal_npcs"] = [n.to_dict() for n in self.heal_npcs.get(key, [])]
           
            map_blocks.append(block)
        return {
            "map": map_blocks,
            "current_map": self.current_map_key,
            "player": self.player.to_dict() if self.player is not None else None,
            "bag": self.bag.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "GameManager":
        from src.maps.map import Map
        from src.entities.player import Player
        from src.entities.enemy_trainer import EnemyTrainer
        from src.entities.shop_npc import ShopNPC
        from src.entities.gamble_npc import GambleNPC
        from src.entities.heal_npc import HealNPC
        from src.data.bag import Bag
        
        Logger.info("Loading maps")
        maps_data = data["map"]
        maps: dict[str, Map] = {}
        player_spawns: dict[str, Position] = {}
        trainers: dict[str, list[EnemyTrainer]] = {}

        for entry in maps_data:
            path = entry["path"]
            maps[path] = Map.from_dict(entry)
            sp = entry.get("player")
            if sp:
                player_spawns[path] = Position(
                    sp["x"] * GameSettings.TILE_SIZE,
                    sp["y"] * GameSettings.TILE_SIZE
                )
        current_map = data["current_map"]
        gm = cls(
            maps, current_map,
            None, # Player
            trainers,
            shop_npcs={},
            gamble_npcs={},
            heal_npcs={},
            bag=None
        )
        gm.current_map_key = current_map
        
        Logger.info("Loading enemy trainers")
        for m in data["map"]:
            raw_data = m["enemy_trainers"]
            gm.enemy_trainers[m["path"]] = [EnemyTrainer.from_dict(t, gm) for t in raw_data]
            raw_shop = m.get("shop_npcs", [])
            gm.shop_npcs[m["path"]] = [ShopNPC.from_dict(s, gm) for s in raw_shop]
            raw_gamble = m.get("gamble_npcs", [])
            gm.gamble_npcs[m["path"]] = [GambleNPC.from_dict(s, gm) for s in raw_gamble]
            raw_heal = m.get("heal_npcs", [])
            gm.heal_npcs[m["path"]] = [HealNPC.from_dict(s, gm) for s in raw_heal]
        
        Logger.info("Loading Player")
        if data.get("player"):
            gm.player = Player.from_dict(data["player"], gm)
        
        Logger.info("Loading bag")
        from src.data.bag import Bag as _Bag
        gm.bag = Bag.from_dict(data.get("bag", {})) if data.get("bag") else _Bag([], [])
        # Override bag monsters with ordered spawn list only if no monsters were in save
        try:
            from src.core.wild_encounter import get_ordered_spawn_list
            spawn_list = get_ordered_spawn_list()
        except Exception:
            spawn_list = []
        if spawn_list and not gm.bag.monsters:
            mons = []
            for mon in spawn_list:
                sprite_idx = mon.get("sprite_index", 1)
                menu_path = mon.get("menu_sprite_path", f"menu_sprites/menusprite{sprite_idx}.png")
                mons.append({
                    "name": mon.get("name", f"menusprite{sprite_idx}"),
                    "hp": mon.get("max_hp", 100),
                    "max_hp": mon.get("max_hp", 100),
                    "level": mon.get("level", 5),
                    "sprite_path": menu_path,
                    "attack": mon.get("attack", 0.1),
                    "defense": mon.get("defense", 0.05),
                    "element": mon.get("element"),
                })
            gm.bag._monsters_data = mons  # type: ignore[attr-defined]
            gm.bag._active_index = 0      # type: ignore[attr-defined]

        return gm
