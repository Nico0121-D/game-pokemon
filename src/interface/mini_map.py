from __future__ import annotations
import pygame as pg
from src.utils import GameSettings


class MiniMap:
    """Simple minimap that scales the current map surface and shows player position.

    Press M to toggle fullscreen view.
    """

    def __init__(self):
        self.fullscreen = False
        self.small_rect = pg.Rect(18, 18, 180, 180)
        self._backdrop = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
        self._backdrop.fill((0, 0, 0, 180))
        self._last_rect: pg.Rect | None = None

    def toggle_fullscreen(self) -> None:
        self.fullscreen = not self.fullscreen

    def handle_input(self, mouse_pos: tuple[int, int], click: bool, esc: bool = False) -> None:
        if esc and self.fullscreen:
            self.fullscreen = False
            return
        if click and self._last_rect and self._last_rect.collidepoint(mouse_pos):
            self.toggle_fullscreen()

    def _current_player_frame(self, player) -> pg.Surface | None:
        anim = player.animation
        frames = anim.animations.get(anim.cur_row)
        if not frames:
            return None
        idx = int((anim.accumulator / anim.loop) * anim.n_keyframes) % len(frames)
        return frames[idx]

    def draw(self, screen: pg.Surface, game_manager) -> None:
        current_map = game_manager.current_map
        player = game_manager.player
        if current_map is None or player is None:
            return

        map_surface = getattr(current_map, "_surface", None)
        if map_surface is None:
            return

        map_w, map_h = map_surface.get_size()
        if self.fullscreen:
            screen.blit(self._backdrop, (0, 0))
            target_w = int(GameSettings.SCREEN_WIDTH * 0.85)
            target_h = int(GameSettings.SCREEN_HEIGHT * 0.85)
            target_rect = pg.Rect(
                (GameSettings.SCREEN_WIDTH - target_w) // 2,
                (GameSettings.SCREEN_HEIGHT - target_h) // 2,
                target_w,
                target_h
            )
            scale = min(target_rect.width / map_w, target_rect.height / map_h)
            scaled_size = (max(1, int(map_w * scale)), max(1, int(map_h * scale)))
            scaled_map = pg.transform.smoothscale(map_surface, scaled_size)
            map_rect = scaled_map.get_rect(center=target_rect.center)
            bg = pg.Surface(target_rect.size, pg.SRCALPHA)
            bg.fill((0, 0, 0, 100))
            screen.blit(bg, target_rect.topleft)
            screen.blit(scaled_map, map_rect)
            player_px = player.position.x + GameSettings.TILE_SIZE / 2
            player_py = player.position.y + GameSettings.TILE_SIZE / 2
            marker_x = map_rect.x + (player_px / map_w) * scaled_size[0]
            marker_y = map_rect.y + (player_py / map_h) * scaled_size[1]
            player_frame = self._current_player_frame(player)
            if player_frame:
                marker = pg.transform.smoothscale(player_frame, (20, 20))
            else:
                marker = pg.Surface((10, 10), pg.SRCALPHA)
                pg.draw.circle(marker, (255, 255, 0), (5, 5), 5)
            m_rect = marker.get_rect(center=(marker_x, marker_y))
            screen.blit(marker, m_rect)
            self._last_rect = map_rect
        else:
            diameter = min(self.small_rect.width, self.small_rect.height)
            target_rect = pg.Rect(self.small_rect.x, self.small_rect.y, diameter, diameter)
            # zoom in for small minimap
            zoom = 3.0
            base_scale = min(diameter / map_w, diameter / map_h)
            scale = base_scale * zoom
            scaled_w = max(1, int(map_w * scale))
            scaled_h = max(1, int(map_h * scale))
            scaled_map = pg.transform.smoothscale(map_surface, (scaled_w, scaled_h))

            square = pg.Surface((diameter, diameter), pg.SRCALPHA)
            map_rect = scaled_map.get_rect()
            player_px = player.position.x + GameSettings.TILE_SIZE / 2
            player_py = player.position.y + GameSettings.TILE_SIZE / 2
            player_scaled_x = player_px * scale
            player_scaled_y = player_py * scale
            # Center view on player, clamped so map always covers the circle
            desired_x = (diameter // 2) - player_scaled_x
            desired_y = (diameter // 2) - player_scaled_y
            min_x = min(diameter - scaled_w, 0)
            min_y = min(diameter - scaled_h, 0)
            map_rect.x = max(min(desired_x, 0), min_x)
            map_rect.y = max(min(desired_y, 0), min_y)
            square.blit(scaled_map, map_rect)

            mask = pg.Surface((diameter, diameter), pg.SRCALPHA)
            pg.draw.circle(mask, (255, 255, 255, 255), (diameter // 2, diameter // 2), diameter // 2)
            square.blit(mask, (0, 0), special_flags=pg.BLEND_RGBA_MULT)

            frame = pg.Surface((diameter + 8, diameter + 8), pg.SRCALPHA)
            pg.draw.circle(frame, (0, 0, 0, 160), (frame.get_width() // 2, frame.get_height() // 2), (diameter + 8) // 2)
            frame_rect = frame.get_rect(center=target_rect.center)
            screen.blit(frame, frame_rect)

            dest_rect = square.get_rect(center=target_rect.center)
            screen.blit(square, dest_rect)

            player_frame = self._current_player_frame(player)
            if player_frame:
                marker = pg.transform.smoothscale(player_frame, (18, 18))
            else:
                marker = pg.Surface((10, 10), pg.SRCALPHA)
                pg.draw.circle(marker, (255, 255, 0), (5, 5), 5)
            # Marker follows the scaled map position (keeps map coordinates aligned)
            marker_x = dest_rect.x + map_rect.x + player_scaled_x
            marker_y = dest_rect.y + map_rect.y + player_scaled_y
            m_rect = marker.get_rect(center=(marker_x, marker_y))
            screen.blit(marker, m_rect)
            self._last_rect = dest_rect
