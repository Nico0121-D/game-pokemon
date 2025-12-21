from __future__ import annotations
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pygame as pg

from src.utils import GameSettings, Position, Teleport


@dataclass(frozen=True)
class NavNode:
    map_key: str
    x: int
    y: int


class Pathfinder:
    """Tile-based BFS pathfinder that supports inter-map travel via teleporters."""

    def __init__(self, game_manager) -> None:
        self.game_manager = game_manager
        self._collision_cache: Dict[str, set[tuple[int, int]]] = {}

    def clear_cache(self) -> None:
        """Clear the collision cache to force recalculation."""
        self._collision_cache.clear()

    def _collision_set(self, map_key: str) -> set[tuple[int, int]]:
        if map_key in self._collision_cache:
            return self._collision_cache[map_key]
        m = self.game_manager.maps[map_key]
        blocked: set[tuple[int, int]] = set()
        tile_size = GameSettings.TILE_SIZE
        for rect in m._collision_map:
            tx = rect.x // tile_size
            ty = rect.y // tile_size
            blocked.add((tx, ty))
        # Treat enemy trainers as obstacles (avoid them)
        for trainer in self.game_manager.enemy_trainers.get(map_key, []):
            if getattr(trainer, "defeated", False):
                continue
            tx = int(trainer.position.x // tile_size)
            ty = int(trainer.position.y // tile_size)
            blocked.add((tx, ty))
        self._collision_cache[map_key] = blocked
        return blocked

    def _map_bounds(self, map_key: str) -> tuple[int, int]:
        m = self.game_manager.maps[map_key]
        return m.tmxdata.width, m.tmxdata.height

    def _teleporter_targets(self, node: NavNode) -> list[NavNode]:
        """Return possible jump nodes via teleporter on this tile."""
        m = self.game_manager.maps[node.map_key]
        tile_size = GameSettings.TILE_SIZE
        px = node.x * tile_size
        py = node.y * tile_size
        results: list[NavNode] = []
        for tp in m.teleporters:
            if int(tp.pos.x // tile_size) == node.x and int(tp.pos.y // tile_size) == node.y:
                dest_key = tp.destination
                dest_map = self.game_manager.maps.get(dest_key)
                if dest_map is None:
                    continue
                if tp.arrival is not None:
                    ax = int(tp.arrival.x // tile_size)
                    ay = int(tp.arrival.y // tile_size)
                else:
                    # fallback similar to player teleport logic
                    back_tp: Optional[Teleport] = None
                    for t in dest_map.teleporters:
                        if t.destination == node.map_key:
                            back_tp = t
                            break
                    if back_tp:
                        ax = int(back_tp.pos.x // tile_size)
                        ay = int(back_tp.pos.y // tile_size)
                    else:
                        ax = int(dest_map.spawn.x // tile_size)
                        ay = int(dest_map.spawn.y // tile_size)
                results.append(NavNode(dest_key, ax, ay))
        return results

    def _is_walkable(self, map_key: str, x: int, y: int) -> bool:
        if x < 0 or y < 0:
            return False
        max_w, max_h = self._map_bounds(map_key)
        if x >= max_w or y >= max_h:
            return False
        return (x, y) not in self._collision_set(map_key)

    def find_path(
        self,
        start_map: str,
        start_pos: Position,
        dest_map: str,
        dest_pos: Position,
        max_nodes: int = 20000,
    ) -> list[NavNode] | None:
        """BFS across maps. Returns list of NavNode from start to goal (inclusive)."""
        start = NavNode(start_map, int(start_pos.x // GameSettings.TILE_SIZE), int(start_pos.y // GameSettings.TILE_SIZE))
        goal = NavNode(dest_map, int(dest_pos.x // GameSettings.TILE_SIZE), int(dest_pos.y // GameSettings.TILE_SIZE))

        queue: deque[NavNode] = deque([start])
        parents: Dict[NavNode, Optional[NavNode]] = {start: None}
        visited: set[NavNode] = {start}
        steps = 0

        while queue:
            current = queue.popleft()
            steps += 1
            if steps > max_nodes:
                break
            if current == goal:
                # reconstruct
                path: list[NavNode] = []
                node = current
                while node is not None:
                    path.append(node)
                    node = parents[node]
                path.reverse()
                return path

            # four directions
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = current.x + dx, current.y + dy
                nxt = NavNode(current.map_key, nx, ny)
                if nxt in visited:
                    continue
                if not self._is_walkable(current.map_key, nx, ny):
                    continue
                visited.add(nxt)
                parents[nxt] = current
                queue.append(nxt)

            # teleport neighbors
            for tele_target in self._teleporter_targets(current):
                if tele_target in visited:
                    continue
                if not self._is_walkable(tele_target.map_key, tele_target.x, tele_target.y):
                    continue
                visited.add(tele_target)
                parents[tele_target] = current
                queue.append(tele_target)
        return None


# Convenience list of known places (can be extended by reading map spawns)
def default_nav_places(game_manager) -> list[tuple[str, str, Position]]:
    places: list[tuple[str, str, Position]] = []
    name_map = {
        "map.tmx": "Town",
        "map2.tmx": "Ice Cave",
        "map3.tmx": "Hell",
        "gym.tmx": "Gym",
        "gym2.tmx": "Gym 2",
        "gym3.tmx": "Gym 3",
        "shop1.tmx": "Shop 1",
        "shop2.tmx": "Shop 2",
        "shop3.tmx": "Shop 3",
        "dungeon.tmx": "Dungeon",
        "evo center 2st floor.tmx": "Evo Center",
        "fort.tmx": "Fort",
        "health center 1st floor.tmx": "Health Center",
        "farewellmap.tmx": "Farewell",
    }
    for key, mp in game_manager.maps.items():
        label = name_map.get(key, key)
        places.append((label, key, mp.spawn.copy()))
    return places
