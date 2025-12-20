import pygame as pg
import pytmx
import xml.etree.ElementTree as ET
from pathlib import Path
try:
    from pytmx.pytmx import GID_TRANS_FLIPX, GID_TRANS_FLIPY, GID_TRANS_ROT, GID_MASK, decode_gid, TileFlags
except ImportError:
    # Fallback for older pytmx without exported constants
    GID_TRANS_FLIPX = 0x80000000
    GID_TRANS_FLIPY = 0x40000000
    GID_TRANS_ROT = 0x20000000
    GID_MASK = 0xE0000000

    class TileFlags:
        def __init__(self, flipx: bool = False, flipy: bool = False, rot: bool = False):
            self.flipx = flipx
            self.flipy = flipy
            self.rot = rot

    def decode_gid(raw_gid: int):
        if raw_gid < GID_TRANS_ROT:
            return raw_gid, TileFlags()
        return (
            raw_gid & ~GID_MASK,
            TileFlags(
                raw_gid & GID_TRANS_FLIPX == GID_TRANS_FLIPX,
                raw_gid & GID_TRANS_FLIPY == GID_TRANS_FLIPY,
                raw_gid & GID_TRANS_ROT == GID_TRANS_ROT,
            ),
        )


from src.utils import load_tmx, Position, GameSettings, PositionCamera, Teleport, Logger

class Map:
    # Map Properties
    path_name: str
    tmxdata: pytmx.TiledMap
    # Position Argument
    spawn: Position
    teleporters: list[Teleport]
    # Rendering Properties
    _surface: pg.Surface
    _collision_map: list[pg.Rect]
    _wild_zones: list[pg.Rect]

    def __init__(self, path: str, tp: list[Teleport], spawn: Position):
        self.path_name = path
        self.tmxdata = load_tmx(path)
        self.spawn = spawn
        self.teleporters = tp
        self._tile_props = dict(getattr(self.tmxdata, "tile_properties", {}))
        self._load_tileset_animations()
        self._tmx_update_error_logged = False
        self._tmx_draw_error_logged = False
        animated_count = sum(1 for p in self._tile_props.values() if p and "frames" in p)
        Logger.info(f"Loaded {self.path_name} with {animated_count} animated tiles")

        pixel_w = self.tmxdata.width * GameSettings.TILE_SIZE
        pixel_h = self.tmxdata.height * GameSettings.TILE_SIZE

        # Prebake surface for minimap
        self._surface = pg.Surface((pixel_w, pixel_h), pg.SRCALPHA)
        self._rebuild_surface()
        # Prebake the collision map
        self._collision_map = self._create_collision_map()
        self._wild_zones = self._create_wild_zones()

    def update(self, dt: float):
        # No-op: we handle animated tile timing during draw using pygame time
        return

    def _load_tileset_animations(self) -> None:
        """Augment tile props with animations parsed directly from tileset XML (for tilesets pytmx misses)."""
        base_dir = Path("assets/maps")
        for ts in self.tmxdata.tilesets:
            first_gid = getattr(ts, "firstgid", 0) or 0
            src = getattr(ts, "source", "") or ""
            candidates = []
            # Try explicit source if it is a .tsx
            if src.lower().endswith(".tsx"):
                candidates.append(base_dir / src)
            # Try matching by tileset name
            candidates.append(base_dir / f"{ts.name}.tsx")
            chosen = None
            for c in candidates:
                if c.exists():
                    chosen = c
                    break
            if not chosen:
                continue
            try:
                root = ET.parse(chosen).getroot()
            except Exception:
                continue
            for tile_el in root.findall("tile"):
                tile_id = tile_el.get("id")
                if tile_id is None:
                    continue
                tile_gid = first_gid + int(tile_id)
                anim_el = tile_el.find("animation")
                if anim_el is None:
                    continue
                frames = []
                for f in anim_el.findall("frame"):
                    tileid = f.get("tileid")
                    dur = f.get("duration")
                    if tileid is None or dur is None:
                        continue
                    frame_gid = first_gid + int(tileid)
                    frames.append(type("Frame", (), {"gid": frame_gid, "duration": int(dur)}))
                if frames:
                    props = self._tile_props.get(tile_gid, {})
                    props["frames"] = frames
                    self._tile_props[tile_gid] = props

    def _get_tile_image(self, gid: int, tile_w: int, tile_h: int) -> pg.Surface | None:
        """Resolve static or animated tile image for a gid."""
        base_gid, flags = decode_gid(gid)
        props = self._tile_props.get(base_gid, {})
        frames = props.get("frames")
        encoded_flags = (
            (GID_TRANS_FLIPX if getattr(flags, "flipx", False) else 0)
            | (GID_TRANS_FLIPY if getattr(flags, "flipy", False) else 0)
            | (GID_TRANS_ROT if getattr(flags, "rot", False) else 0)
        )
        if frames:
            # Compute frame based on total duration
            now_ms = pg.time.get_ticks()
            total = sum(f.duration for f in frames)
            if total <= 0:
                frame_gid = frames[0].gid
            else:
                mod = now_ms % total
                accum = 0
                frame_gid = frames[-1].gid
                for f in frames:
                    accum += f.duration
                    if mod < accum:
                        frame_gid = f.gid
                        break
            frame_gid |= encoded_flags
            try:
                image = self.tmxdata.get_tile_image_by_gid(frame_gid)
            except Exception as exc:
                if not self._tmx_draw_error_logged:
                    Logger.warning(f"TMX draw failed for {self.path_name} (gid {frame_gid}): {exc}")
                    self._tmx_draw_error_logged = True
                return None
        else:
            try:
                image = self.tmxdata.get_tile_image_by_gid(gid)
            except Exception as exc:
                if not self._tmx_draw_error_logged:
                    Logger.warning(f"TMX draw failed for {self.path_name} (gid {gid}): {exc}")
                    self._tmx_draw_error_logged = True
                return None
        if image is None:
            return None
        if (image.get_width(), image.get_height()) != (tile_w, tile_h):
            image = pg.transform.scale(image, (tile_w, tile_h))
        return image

    def draw(self, screen: pg.Surface, camera: PositionCamera):
        # Draw each visible tile layer fresh so animated tiles can update per frame.
        tile_w = GameSettings.TILE_SIZE
        tile_h = GameSettings.TILE_SIZE
        for layer in self.tmxdata.visible_layers:
            if isinstance(layer, pytmx.TiledTileLayer):
                for x, y, gid in layer:
                    if gid == 0:
                        continue
                    image = self._get_tile_image(gid, tile_w, tile_h)
                    if image is None:
                        continue
                    screen.blit(image, camera.transform_rect(pg.Rect(x * tile_w, y * tile_h, tile_w, tile_h)))
        
        # Draw the hitboxes collision map
        if GameSettings.DRAW_HITBOXES:
            for rect in self._collision_map:
                pg.draw.rect(screen, (255, 0, 0), camera.transform_rect(rect), 1)
        
    def check_collision(self, rect: pg.Rect) -> bool:
        '''
        [TODO HACKATHON 4]
        Return True if collide if rect param collide with self._collision_map
        Hint: use API colliderect and iterate each rectangle to check
        '''
        for collision_rect in self._collision_map:
            if rect.colliderect(collision_rect):
                return True
        return False

    def check_wild_zone(self, rect: pg.Rect) -> bool:
        """Return True if the rect overlaps a wild zone (bush/grass)."""
        for zone in self._wild_zones:
            if rect.colliderect(zone):
                return True
        return False
        
    def check_teleport(self, pos: Position) -> Teleport | None:
        '''[TODO HACKATHON 6] 
        Teleportation: Player can enter a building by walking into certain tiles defined inside saves/*.json, and the map will be changed
        Hint: Maybe there is an way to switch the map using something from src/core/managers/game_manager.py called switch_... 
        '''
        tile_size = GameSettings.TILE_SIZE
        
        for teleporter in self.teleporters:
            # Create a bounding box (Rect) for the teleporter tile in world coordinates
            teleporter_rect = pg.Rect(
                teleporter.pos.x, 
                teleporter.pos.y, 
                tile_size, 
                tile_size
            )
            # Check if the player's position (pos) is inside the teleporter tile
            if teleporter_rect.collidepoint(pos.x, pos.y): 
                return teleporter
        return None

    def _render_all_layers(self, target: pg.Surface) -> None:
        for layer in self.tmxdata.visible_layers:
            if isinstance(layer, pytmx.TiledTileLayer):
                self._render_tile_layer(target, layer)
            # elif isinstance(layer, pytmx.TiledImageLayer) and layer.image:
            #     target.blit(layer.image, (layer.x or 0, layer.y or 0))
 
    def _render_tile_layer(self, target: pg.Surface, layer: pytmx.TiledTileLayer) -> None:
        for x, y, gid in layer:
            if gid == 0:
                continue
            # Use gid-based lookup so Tiled flips/rotations are applied
            image = self.tmxdata.get_tile_image_by_gid(gid)
            if image is None:
                continue

            image = pg.transform.scale(image, (GameSettings.TILE_SIZE, GameSettings.TILE_SIZE))
            target.blit(image, (x * GameSettings.TILE_SIZE, y * GameSettings.TILE_SIZE))

    def _rebuild_surface(self) -> None:
        """Rebuild the cached surface (used by minimap) with current tile frames."""
        self._surface.fill((0, 0, 0, 0))
        for layer in self.tmxdata.visible_layers:
            if isinstance(layer, pytmx.TiledTileLayer):
                self._render_tile_layer(self._surface, layer)
    
    def _create_collision_map(self) -> list[pg.Rect]:
        rects = []
        teleporter_tiles = {
            (int(tp.pos.x // GameSettings.TILE_SIZE), int(tp.pos.y // GameSettings.TILE_SIZE))
            for tp in self.teleporters
        }
        for layer in self.tmxdata.visible_layers:
            if isinstance(layer, pytmx.TiledTileLayer):
                lname = layer.name.strip().lower() if layer.name else ""

                # Explicitly collidable layer names
                collidable_layers = {
                    "collision",
                    "collisionwater",
                    "collisiontree",
                    "collisionfall",
                    "house",
                    "enemytrainer",
                    "decorative",
                    "decor1",
                    "decor 2",
                    "shop",
                    "mount1",
                    "mount3",
                    "bound",
                    "fence",
                    "fence2",
                    "fence3",
                    "club",
                    "char",
                    "table",
                    "decor",
                    "poker table",
                    "rollete table",
                    "shop table",
                    "slot machine",
                    "wall",
                    "bush collision",
                }

                # Ignore the massive ice river collision layer (keeps movement free)
                if "ice river collision" in lname:
                    continue
                # Also ignore bridge tiles for collision so drawn bridges don't block movement
                if lname == "bridge":
                    continue
                if lname == "bridge2":
                    continue

                if lname in collidable_layers:
                    for x, y, gid in layer:
                        if gid == 0:
                            continue
                        # Map2: carve a walkable gap near the top-right bridge area (but keep bound collidable)
                        if (
                            self.path_name.endswith("map2.tmx")
                            and x >= 55 and y <= 7
                            and lname != "bound"
                        ):
                            continue
                        # Map2: carve a small gap around (62,16-18) (but keep bound collidable)
                        if (
                            self.path_name.endswith("map2.tmx")
                            and x == 62 and 16 <= y <= 18
                            and lname != "bound"
                        ):
                            continue
                        # Map-specific exception: allow passage on the fence strip in map2 around (31-36,31)
                        if lname.startswith("fence") and self.path_name.endswith("map2.tmx"):
                            if y == 31 and 31 <= x <= 36:
                                continue
                        if (x, y) in teleporter_tiles:
                            # Teleporter tiles should stay walkable so you can enter/exit
                            continue
                        rects.append(pg.Rect(x * GameSettings.TILE_SIZE, y * GameSettings.TILE_SIZE, GameSettings.TILE_SIZE, GameSettings.TILE_SIZE))

        # Add collision for evo machine layer except interaction tiles
        if "evo center" in self.path_name:
            for layer in self.tmxdata.visible_layers:
                if isinstance(layer, pytmx.TiledTileLayer):
                    lname = layer.name.strip().lower() if layer.name else ""
                    if lname == "evo machine":
                        for x, y, gid in layer:
                            if gid == 0:
                                continue
                            if (x, y) in {(12, 22), (13, 22)}:
                                continue
                            rects.append(pg.Rect(x * GameSettings.TILE_SIZE, y * GameSettings.TILE_SIZE, GameSettings.TILE_SIZE, GameSettings.TILE_SIZE))

        # Map3 specific: seal gap above the lava teleport strip
        if self.path_name.endswith("map3.tmx"):
            for x in (29, 30):
                rects.append(
                    pg.Rect(
                        x * GameSettings.TILE_SIZE,
                        22 * GameSettings.TILE_SIZE,
                        GameSettings.TILE_SIZE,
                        GameSettings.TILE_SIZE,
                    )
                )

        return rects

    def _create_wild_zones(self) -> list[pg.Rect]:
        """Collect tiles from layers that look like grass/bush for wild encounters."""
        zones: list[pg.Rect] = []
        keywords = ("bush", "grass", "wild")
        for layer in self.tmxdata.visible_layers:
            if isinstance(layer, pytmx.TiledTileLayer):
                name = layer.name.lower() if layer.name else ""
                if any(k in name for k in keywords):
                    for x, y, gid in layer:
                        if gid != 0:
                            zones.append(pg.Rect(x * GameSettings.TILE_SIZE, y * GameSettings.TILE_SIZE, GameSettings.TILE_SIZE, GameSettings.TILE_SIZE))
                else:
                    # Check per-tile properties
                    for x, y, gid in layer:
                        if gid == 0:
                            continue
                        props = self.tmxdata.get_tile_properties_by_gid(gid) or {}
                        if any(key in props for key in ("bush", "grass", "wild")):
                            zones.append(pg.Rect(x * GameSettings.TILE_SIZE, y * GameSettings.TILE_SIZE, GameSettings.TILE_SIZE, GameSettings.TILE_SIZE))
        return zones

    

    @classmethod
    def from_dict(cls, data: dict) -> "Map":
        tp = [Teleport.from_dict(t) for t in data["teleport"]]
        pos = Position(data["player"]["x"] * GameSettings.TILE_SIZE, data["player"]["y"] * GameSettings.TILE_SIZE)
        return cls(data["path"], tp, pos)

    def to_dict(self):
        return {
            "path": self.path_name,
            "teleport": [t.to_dict() for t in self.teleporters],
            "player": {
                "x": self.spawn.x // GameSettings.TILE_SIZE,
                "y": self.spawn.y // GameSettings.TILE_SIZE,
            }
        }
