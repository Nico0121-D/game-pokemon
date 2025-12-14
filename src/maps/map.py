import pygame as pg
import pytmx


from src.utils import load_tmx, Position, GameSettings, PositionCamera, Teleport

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

        pixel_w = self.tmxdata.width * GameSettings.TILE_SIZE
        pixel_h = self.tmxdata.height * GameSettings.TILE_SIZE

        # Prebake the map
        self._surface = pg.Surface((pixel_w, pixel_h), pg.SRCALPHA)
        self._render_all_layers(self._surface)
        # Prebake the collision map
        self._collision_map = self._create_collision_map()
        self._wild_zones = self._create_wild_zones()

    def update(self, dt: float):
        return

    def draw(self, screen: pg.Surface, camera: PositionCamera):
        screen.blit(self._surface, camera.transform_position(Position(0, 0)))
        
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
            image = self.tmxdata.get_tile_image_by_gid(gid)
            if image is None:
                continue

            image = pg.transform.scale(image, (GameSettings.TILE_SIZE, GameSettings.TILE_SIZE))
            target.blit(image, (x * GameSettings.TILE_SIZE, y * GameSettings.TILE_SIZE))
    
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
