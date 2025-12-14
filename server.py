import asyncio
import json
import time
import threading
from typing import Set, Any, Dict
from server.playerHandler import PlayerHandler

from websockets.asyncio.server import serve

PORT = 8989

PLAYER_HANDLER = PlayerHandler()
PLAYER_HANDLER.start()

# ------------------------------
# Simple in-memory chat storage
# ------------------------------
class ChatStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_id = 1
        self._messages: list[dict] = []

    def add(self, sender_id: int, text: str) -> dict:
        # Sanitize
        t = (text or "").strip()
        if len(t) > 200:
            t = t[:200]
        if not t:
            raise ValueError("empty")
        with self._lock:
            msg = {
                "id": self._next_id,
                "from": sender_id,
                "text": t,
                "ts": time.time(),
            }
            self._messages.append(msg)
            self._next_id += 1
            # Keep only the last N to avoid unbounded growth
            if len(self._messages) > 1000:
                self._messages = self._messages[-800:]
            return msg

    def list_since(self, since_id: int) -> list[dict]:
        with self._lock:
            if since_id <= 0:
                return list(self._messages[-100:])  # cap response size
            # Find first index with id > since_id
            # Messages are appended in increasing id order
            out: list[dict] = []
            for m in self._messages:
                if int(m.get("id", 0)) > since_id:
                    out.append(m)
            # Cap size
            if len(out) > 200:
                out = out[-200:]
            return out

CHAT = ChatStore()

# Track connected clients
CONNECTED_CLIENTS: Set[Any] = set()
CLIENTS_LOCK = asyncio.Lock()
PLAYER_SOCKETS: Dict[int, Any] = {}

# Battle session storage
# key: tuple(sorted(pid0, pid1)) -> dict with teams, active_index, turn, version, inputs
BATTLES: Dict[tuple[int, int], dict] = {}
PENDING_TEAMS: Dict[tuple[int, int], Dict[int, list]] = {}


async def _send_to_players(pids: tuple[int, int], payload: dict) -> None:
    """Send a JSON payload to both players in the tuple if connected."""
    msg = json.dumps(payload)
    for pid in pids:
        ws = PLAYER_SOCKETS.get(pid)
        if ws:
            try:
                await ws.send(msg)
            except Exception as exc:
                print(f"[Server] Failed to send to {pid}: {exc}")


def _first_healthy_index(team: list[dict]) -> int:
    for i, mon in enumerate(team):
        if mon.get("hp", 0) > 0:
            return i
    return 0


def _make_battle_state(pids: tuple[int, int], teams: Dict[int, list]) -> dict:
    a, b = pids
    return {
        "pids": [a, b],
        "version": 1,
        "turn": 0,
        "winner": None,
        "active": {a: _first_healthy_index(teams[a]), b: _first_healthy_index(teams[b])},
        "teams": {a: teams[a], b: teams[b]},
    }


def _resolve_turn(state: dict, inputs: Dict[int, dict]) -> None:
    """Apply one turn of battle: switches first, then moves."""
    p0, p1 = state["pids"]
    teams = state["teams"]
    active = state["active"]
    actions = {
        p0: inputs.get(p0, {"type": "WAIT"}),
        p1: inputs.get(p1, {"type": "WAIT"}),
    }
    # Run check ends battle immediately in opponent's favor
    if actions[p0].get("type") == "RUN":
        state["winner"] = state["pids"].index(p1)
        state["turn"] += 1
        state["version"] += 1
        return
    if actions[p1].get("type") == "RUN":
        state["winner"] = state["pids"].index(p0)
        state["turn"] += 1
        state["version"] += 1
        return
    # Switch phase
    for pid in (p0, p1):
        act = actions[pid]
        if act.get("type") == "SWITCH":
            to_idx = int(act.get("to", -1))
            team = teams[pid]
            if 0 <= to_idx < len(team) and team[to_idx].get("hp", 0) > 0 and to_idx != active[pid]:
                active[pid] = to_idx
    # Move phase (simultaneous simple damage)
    def apply_attack(attacker_pid: int, defender_pid: int) -> None:
        att_team = teams[attacker_pid]
        def_team = teams[defender_pid]
        att_idx = active[attacker_pid]
        def_idx = active[defender_pid]
        if not (0 <= att_idx < len(att_team) and 0 <= def_idx < len(def_team)):
            return
        defender = def_team[def_idx]
        if defender.get("hp", 0) <= 0:
            return
        dmg = max(1, int(defender.get("max_hp", defender.get("hp", 30)) * 0.15))
        defender["hp"] = max(0, defender.get("hp", 0) - dmg)

    if actions[p0].get("type") == "MOVE":
        apply_attack(p0, p1)
    if actions[p1].get("type") == "MOVE":
        apply_attack(p1, p0)

    # Winner check
    winner = None
    for pid in (p0, p1):
        team = teams[pid]
        if all(m.get("hp", 0) <= 0 for m in team):
            winner = p1 if pid == p0 else p0
    if winner is None:
        state["winner"] = None
    else:
        try:
            state["winner"] = state["pids"].index(winner)
        except Exception:
            state["winner"] = None
    state["turn"] += 1
    state["version"] += 1


async def _broadcast_battle_state(key: tuple[int, int]) -> None:
    battle = BATTLES.get(key)
    if not battle:
        return
    state = battle["state"]
    p0, p1 = state["pids"]
    payload = {
        "type": "battle_state",
        "pids": [p0, p1],
        "state": {
            "version": state["version"],
            "turn": state["turn"],
            "winner": state.get("winner"),
            "active": [state["active"][p0], state["active"][p1]],
            "teams": [state["teams"][p0], state["teams"][p1]],
        },
    }
    await _send_to_players(key, payload)


async def handle_battle_message(sender: int, msg_type: str, data: dict) -> None:
    """Authoritative battle handling: teams + inputs -> resolved state."""
    if msg_type not in ("battle_team", "battle_input"):
        return
    target = int(data.get("target", -1))
    key = tuple(sorted((sender, target)))
    if msg_type == "battle_team":
        team = data.get("team", [])
        if not team or target < 0:
            return
        pending = PENDING_TEAMS.setdefault(key, {})
        pending[sender] = team
        if len(pending) == 2:
            teams = {pid: pending[pid] for pid in key}
            # Deep-copy monsters to avoid client mutation
            teams = {pid: [dict(m) for m in mons] for pid, mons in teams.items()}
            state = _make_battle_state(key, teams)
            BATTLES[key] = {"state": state, "inputs": {}}
            await _send_to_players(key, {"type": "battle_team_ready", "pids": list(key)})
            await _broadcast_battle_state(key)
    elif msg_type == "battle_input":
        battle = BATTLES.get(key)
        if not battle:
            return
        inp = data.get("input", {})
        battle["inputs"][sender] = inp
        # If switch, apply immediately so both see new active right away
        if inp.get("type") == "SWITCH":
            state = battle["state"]
            active = state["active"]
            teams = state["teams"]
            to_idx = int(inp.get("to", -1))
            if 0 <= to_idx < len(teams[sender]) and teams[sender][to_idx].get("hp", 0) > 0 and to_idx != active[sender]:
                active[sender] = to_idx
                state["version"] += 1
                # Clear partial inputs; switch is applied instantly
                battle["inputs"].clear()
                await _broadcast_battle_state(key)
        if len(battle["inputs"]) >= 2:
            _resolve_turn(battle["state"], battle["inputs"])
            battle["inputs"].clear()
            await _broadcast_battle_state(key)


async def broadcast_player_update():
    """Broadcast player list to all connected clients periodically"""
    while True:
        await asyncio.sleep(0.0167)  # 60 updates per second
        players = PLAYER_HANDLER.list_players()
        message = {
            "type": "players_update",
            "players": players,
            "timestamp": time.time()
        }
        msg_json = json.dumps(message)
        # Broadcast to all connected clients
        disconnected = set()
        async with CLIENTS_LOCK:
            for client in CONNECTED_CLIENTS:
                try:
                    await client.send(msg_json)
                except Exception:
                    disconnected.add(client)
            # Remove disconnected clients
            CONNECTED_CLIENTS.difference_update(disconnected)


async def handle_client(websocket: Any):
    """Handle a WebSocket client connection"""
    player_id = -1
    
    async with CLIENTS_LOCK:
        CONNECTED_CLIENTS.add(websocket)
    
    try:
        # Register player on connection - server assigns ID
        player_id = PLAYER_HANDLER.register()
        PLAYER_SOCKETS[player_id] = websocket
        await websocket.send(json.dumps({
            "type": "registered",
            "id": player_id
        }))
        
        # Send initial player list
        players = PLAYER_HANDLER.list_players()
        await websocket.send(json.dumps({
            "type": "players_update",
            "players": players,
            "timestamp": time.time()
        }))
        
        # Send recent chat messages
        recent_chat = CHAT.list_since(0)
        await websocket.send(json.dumps({
            "type": "chat_update",
            "messages": recent_chat
        }))
        
        # Handle incoming messages
        async for message in websocket:
            try:
                data = json.loads(message)
                msg_type = data.get("type")
                
                
                if msg_type == "player_update":
                    # Update player position - use server-assigned ID, ignore client ID
                    x = float(data.get("x", 0))
                    y = float(data.get("y", 0))
                    map_name = str(data.get("map", ""))
                    direction = str(data.get("dir", "down"))
                    
                    # Use the server-assigned player_id, not client-provided
                    # HINT: This part might be helpful for direction change
                    # Maybe you can add other parameters? 
                    PLAYER_HANDLER.update(player_id, x, y, map_name, direction)
                    
                elif msg_type == "chat_send":
                    # Send chat message - use server-assigned ID
                    text = str(data.get("text", ""))
                    if text:
                        try:
                            msg = CHAT.add(player_id, text)  # Use server-assigned ID
                            # Broadcast to all clients
                            chat_msg = {
                                "type": "chat_update",
                                "messages": [msg]
                            }
                            chat_json = json.dumps(chat_msg)
                            async with CLIENTS_LOCK:
                                disconnected = set()
                                for client in CONNECTED_CLIENTS:
                                    try:
                                        await client.send(chat_json)
                                    except Exception:
                                        disconnected.add(client)
                                CONNECTED_CLIENTS.difference_update(disconnected)
                        except ValueError:
                            await websocket.send(json.dumps({
                                "type": "error",
                                "message": "empty_message"
                            }))
                elif msg_type == "battle_request":
                    target = int(data.get("target", -1))
                    party = data.get("party", [])
                    target_ws = PLAYER_SOCKETS.get(target)
                    payload = json.dumps({
                        "type": "battle_request",
                        "from": player_id,
                        "party": party
                    })
                    if target_ws:
                        try:
                            await target_ws.send(payload)
                        except Exception as exc:
                            print(f"[Server] Failed to deliver battle_request to {target}: {exc}")
                    else:
                        print(f"[Server] battle_request target {target} not connected")
                elif msg_type == "battle_accept":
                    target = int(data.get("target", -1))
                    party = data.get("party", [])
                    target_ws = PLAYER_SOCKETS.get(target)
                    if target_ws:
                        try:
                            await target_ws.send(json.dumps({
                                "type": "battle_accept",
                                "from": player_id,
                                "party": party
                            }))
                        except Exception:
                            pass
                elif msg_type in ("battle_team", "battle_input", "battle_state"):
                    await handle_battle_message(player_id, msg_type, data)
                            
            except json.JSONDecodeError:
                await websocket.send(json.dumps({
                    "type": "error",
                    "message": "invalid_json"
                }))
            except Exception as e:
                await websocket.send(json.dumps({
                    "type": "error",
                    "message": str(e)
                }))
                
    except Exception as e:
        print(f"[Server] Client handler error: {e}")
    finally:
        # Unregister player on disconnect
        if player_id >= 0:
            PLAYER_HANDLER.unregister(player_id)
            PLAYER_SOCKETS.pop(player_id, None)
        async with CLIENTS_LOCK:
            CONNECTED_CLIENTS.discard(websocket)


async def main():
    print(f"[Server] Running WebSocket server on ws://0.0.0.0:{PORT}")
    # Start broadcast task
    asyncio.create_task(broadcast_player_update())
    # Start server
    async with serve(handle_client, "0.0.0.0", PORT):
        await asyncio.Future()  # run forever


if __name__ == "__main__":
    asyncio.run(main())
