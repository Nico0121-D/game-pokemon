import pygame as pg
import json
from src.utils import GameSettings
from src.utils.definition import Monster, Item
from typing import Optional

ELEMENT_MAP = {
    "orchynx": "grass",
    "metalynx": "grass",
    "mega metalynx": "grass",
    "chyinmunk": "fire",
    "birbie": "fire",
    "cubblfly": "water",
    "raptorch": "fire",
    "archilles": "fire",
    "mega archilles": "fire",
    "grozard": "fire",
    "tonemy": "fire",
    "eletux": "water",
    "electruxo": "water",
    "mega electruxo": "water",
    "cubbug": "grass",
    "nimflora": "grass",
}
# Fallback by sprite index used in menu/battle sprites
SPRITE_ELEMENT_MAP = {
    1: "grass",
    2: "grass",
    3: "grass",
    4: "fire",
    5: "fire",
    6: "water",
    7: "fire",
    8: "fire",
    9: "fire",
    10: "fire",
    11: "fire",
    12: "water",
    13: "water",
    14: "water",
    15: "grass",
    16: "grass",
}
SPRITE_NAME_MAP = {
    1: "Orchynx",
    2: "Metalynx",
    3: "Mega Metalynx",
    4: "Chyinmunk",
    5: "Birbie",
    6: "Cubblfly",
    7: "Raptorch",
    8: "Archilles",
    9: "Mega Archilles",
    10: "Grozard",
    11: "Tonemy",
    12: "Eletux",
    13: "Electruxo",
    14: "Mega Electruxo",
    15: "Cubbug",
    16: "Nimflora",
}

def _infer_element(mon: Monster) -> str | None:
    name = str(mon.get("name", "")).lower()
    if name in ELEMENT_MAP:
        return ELEMENT_MAP[name]
    # try sprite_path digits
    path = str(mon.get("sprite_path", ""))
    digits = "".join(ch for ch in path if ch.isdigit())
    if digits:
        try:
            idx = int(digits)
            if idx in SPRITE_ELEMENT_MAP:
                return SPRITE_ELEMENT_MAP[idx]
        except ValueError:
            pass
    return None

class Bag:
    _monsters_data: list[Monster]
    _items_data: list[Item]
    _active_index: int

    def __init__(self, monsters_data: list[Monster] | None = None, items_data: list[Item] | None = None, active_index: int = 0):
        self._monsters_data = monsters_data if monsters_data else []
        # Ensure each monster has an element field
        for mon in self._monsters_data:
            if "element" not in mon or mon.get("element") is None:
                mon["element"] = _infer_element(mon)
        self._items_data = items_data if items_data else []
        self._active_index = active_index if 0 <= active_index < len(self._monsters_data) else 0

    def update(self, dt: float):
        pass

    def draw(self, screen: pg.Surface):
        pass

    def _find_item(self, name: str) -> Optional[Item]:
        for item in self._items_data:
            if item["name"] == name:
                return item
        return None

    def add_monster(self, monster: Monster) -> None:
        self._monsters_data.append(monster)

    def remove_monster_by_name(self, name: str) -> Optional[Monster]:
        for idx, mon in enumerate(self._monsters_data):
            if mon.get("name") == name:
                return self._monsters_data.pop(idx)
        return None

    def add_item(self, name: str, sprite_path: str, delta: int) -> None:
        """Add (or remove) items by delta; removes entry if count <= 0."""
        item = self._find_item(name)
        if item is None:
            if delta <= 0:
                return
            self._items_data.append({"name": name, "count": delta, "sprite_path": sprite_path})
            return
        item["count"] += delta
        item["sprite_path"] = item.get("sprite_path", sprite_path) or sprite_path
        if item["count"] <= 0:
            self._items_data = [i for i in self._items_data if i["name"] != name]

    def get_item_count(self, name: str) -> int:
        item = self._find_item(name)
        return int(item["count"]) if item else 0

    @property
    def monsters(self) -> list[Monster]:
        return self._monsters_data

    @property
    def items(self) -> list[Item]:
        return self._items_data

    @property
    def active_index(self) -> int:
        return min(self._active_index, len(self._monsters_data) - 1) if self._monsters_data else 0

    def get_active_monster(self) -> Monster | None:
        if not self._monsters_data:
            return None
        return self._monsters_data[self.active_index]

    def set_active_monster(self, index: int) -> None:
        if 0 <= index < len(self._monsters_data):
            self._active_index = index

    def to_dict(self) -> dict[str, object]:
        return {
            "monsters": list(self._monsters_data),
            "items": list(self._items_data),
            "active_index": self.active_index
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "Bag":
        monsters = data.get("monsters") or []
        items = data.get("items") or []
        active_index = data.get("active_index", 0)
        bag = cls(monsters, items, active_index if isinstance(active_index, int) else 0)
        return bag
