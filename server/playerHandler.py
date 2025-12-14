import threading
import time
from dataclasses import dataclass
from typing import Dict

TIMEOUT_TIME = 60.0
CHECK_INTERVAL_TIME = 10.0

"""
TODO:
In this file, you'll probably need to add more parameters for the direction change of other players.
We recommend you not change any part unless there is a 'HINT' above it.
"""

# HINT: This class is used to store player information. Since you'll probably need to deal with direction, etc.
# You can add other parameters if you need to.
@dataclass
class Player:
    id: int
    x: float
    y: float
    map: str
    direction: str
    last_update: float

    # HINT: This part might be helpful for direction change
    # Maybe you can add other parameters? 
    def update(self, x: float, y: float, map: str, direction: str = "down") -> None:
        if x != self.x or y != self.y or map != self.map or direction != self.direction:
            self.last_update = time.monotonic()
        self.x = x
        self.y = y
        self.map = map
        self.direction = direction

    def is_inactive(self) -> bool:
        now = time.monotonic()
        return (now - self.last_update) >= TIMEOUT_TIME


class PlayerHandler:
    _lock: threading.Lock
    _stop_event: threading.Event
    _thread: threading.Thread | None
    
    players: Dict[int, Player]
    _next_id: int

    def __init__(self):
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None
        
        self.players = {}
        self._next_id = 0
        
    # Threading
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._cleaner, name="PlayerCleaner", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _cleaner(self) -> None:
        while not self._stop_event.wait(CHECK_INTERVAL_TIME):
            now = time.monotonic()
            to_remove: list[int] = []
            with self._lock:
                for pid, p in list(self.players.items()):
                    if now - p.last_update >= TIMEOUT_TIME:
                        to_remove.append(pid)
                for pid in to_remove:
                    _ = self.players.pop(pid, None)
                    
    # API
    def register(self) -> int:
        with self._lock:
            pid = self._next_id
            self._next_id += 1
            # HINT: This part might be helpful for direction change
            # Maybe you can add other parameters? 
            self.players[pid] = Player(pid, 0.0, 0.0, "", "down", time.monotonic())
            return pid

    def unregister(self, pid: int) -> bool:
        """Remove a player from the system"""
        with self._lock:
            if pid in self.players:
                del self.players[pid]
                return True
            return False

    def update(self, pid: int, x: float, y: float, map_name: str, direction: str = "down") -> bool:
        with self._lock:
            p = self.players.get(pid)
            if not p:
                return False
            else:
                # HINT: This part might be helpful for direction change
                # Maybe you can add other parameters? 
                p.update(float(x), float(y), str(map_name), str(direction or "down"))
                return True

    def list_players(self) -> dict:
        with self._lock:
            player_list = {}
            for p in self.players.values():
                # HINT: This part might be helpful for direction change
                # Maybe you can add other parameters? 
                player_list[p.id] = {
                    "id": p.id,
                    "x": p.x,
                    "y": p.y,
                    "map": p.map,
                    "dir": getattr(p, "direction", "down")
                }
            return player_list
