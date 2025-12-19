from __future__ import annotations
import pygame as pg
from typing import Callable
from src.data.bag import Bag
from src.core.services import resource_manager, input_manager
from src.utils.font_factory import FontFactory
from .component import UIComponent


class BackpackPanel(UIComponent):
    def __init__(self, bag: Bag, rect: pg.Rect, on_monster_select: Callable[[int], None] | None = None) -> None:
        self.bag = bag
        self.rect = rect
        self._section_font = FontFactory.get(30)
        self._entry_font = FontFactory.get(24)
        self._surface = pg.Surface((rect.width, rect.height), pg.SRCALPHA)
        self._icon_cache: dict[tuple[str, tuple[int, int]], pg.Surface] = {}
        self.scroll_offset = 0.0
        self._max_scroll = 0.0
        self.on_select = on_monster_select
        self.selected_index = bag.active_index

    def set_bag(self, bag: Bag) -> None:
        self.bag = bag
        self.selected_index = bag.active_index

    def update(self, dt: float) -> None:
        scroll_delta = 0.0
        if input_manager.mouse_wheel != 0:
            scroll_delta -= input_manager.mouse_wheel * dt*400
        if input_manager.key_down(pg.K_UP):
            scroll_delta -= 100 * dt
        if input_manager.key_down(pg.K_DOWN):
            scroll_delta += 100 * dt

        if scroll_delta != 0.0:
            self.scroll_offset = max(0.0, min(self.scroll_offset + scroll_delta, self._max_scroll))

    def draw(self, screen: pg.Surface) -> None:
        self._surface.fill((18, 24, 42, 220))
        padding = 20
        start_y = padding - self.scroll_offset
        monsters_bottom = self._draw_monsters(padding, start_y)
        content_bottom = self._draw_items(padding, monsters_bottom + 24)
        total_content_height = self._calc_content_height(padding)
        visible_height = self.rect.height
        self._max_scroll = max(0.0, total_content_height - visible_height)
        self.scroll_offset = max(0.0, min(self.scroll_offset, self._max_scroll))
        screen.blit(self._surface, self.rect.topleft)

    def _draw_monsters(self, x: int, y: int) -> int:
        header = self._section_font.render("Monsters", True, (255, 255, 255))
        self._surface.blit(header, (x, y))
        y += header.get_height() + 10

        if not self.bag.monsters:
            self._draw_empty(x, y, "No monsters yet.")
            return y + 28

        row_height = 70
        for index, monster in enumerate(self.bag.monsters):
            card_rect = pg.Rect(x, y, self.rect.width - 2 * x, row_height*1.25)
            base_color = (45, 60, 100) if index == self.selected_index else (30, 38, 65)
            border_color = (140, 200, 255) if index == self.selected_index else (70, 100, 150)
            pg.draw.rect(self._surface, base_color, card_rect, border_radius=10)
            pg.draw.rect(self._surface, border_color, card_rect, width=2, border_radius=10)

            icon = self._get_icon(monster["sprite_path"], (48, 48))
            icon_rect = icon.get_rect()
            icon_rect.midleft = (card_rect.x + 40, card_rect.centery)
            self._surface.blit(icon, icon_rect)

            text_x = icon_rect.right + 18
            name_text = self._entry_font.render(monster["name"], True, (255, 255, 255))
            level_text = self._entry_font.render(f"Lv. {monster['level']}", True, (200, 220, 200))
            self._surface.blit(name_text, (text_x, card_rect.y + 10))
            self._surface.blit(level_text, (text_x, card_rect.y + 50))

            hp_ratio = monster["hp"] / monster["max_hp"] if monster["max_hp"] else 0
            bar_width = card_rect.width - (text_x - card_rect.x) - 30
            hp_rect = pg.Rect(text_x, card_rect.bottom - 18, bar_width, 10)
            pg.draw.rect(self._surface, (55, 60, 80), hp_rect, border_radius=5)
            fill_rect = hp_rect.copy()
            fill_rect.width = max(4, int(hp_rect.width * hp_ratio))
            pg.draw.rect(self._surface, (115, 220, 150), fill_rect, border_radius=5)
            hp_text = self._entry_font.render(f"{monster['hp']}/{monster['max_hp']} HP", True, (225, 255, 230))
            self._surface.blit(hp_text, (hp_rect.x, hp_rect.y - 37))

            y += row_height + 12
            if input_manager.mouse_pressed(1):
                local_mouse = (
                    input_manager.mouse_pos[0] - self.rect.x,
                    input_manager.mouse_pos[1] - self.rect.y,
                )
                if card_rect.collidepoint(local_mouse):
                    self.selected_index = index
                    if self.on_select:
                        self.on_select(index)

        return y

    def _draw_items(self, x: int, y: int) -> int:
        header = self._section_font.render("Items", True, (255, 255, 255))
        self._surface.blit(header, (x, y))
        y += header.get_height() + 10

        if not self.bag.items:
            self._draw_empty(x, y, "Inventory empty.")
            return y + 28

        row_height = 52
        for item in self.bag.items:
            row_rect = pg.Rect(x, y, self.rect.width - 2 * x, row_height)
            pg.draw.rect(self._surface, (34, 40, 72), row_rect, border_radius=8)

            icon = self._get_icon(item["sprite_path"], (40, 40))
            icon_rect = icon.get_rect(center=(row_rect.x + 30, row_rect.centery))
            self._surface.blit(icon, icon_rect)

            name_text = self._entry_font.render(item["name"], True, (235, 235, 255))
            count_text = self._entry_font.render(f"x{item['count']}", True, (255, 220, 160))
            self._surface.blit(name_text, (icon_rect.right + 14, row_rect.y + 12))
            self._surface.blit(count_text, (row_rect.right - 60, row_rect.y + 12))
            y += row_height + 8
        return y

    def _draw_empty(self, x: int, y: int, message: str) -> None:
        text = self._entry_font.render(message, True, (200, 200, 200))
        self._surface.blit(text, (x + 8, y))

    def _get_icon(self, path: str, size: tuple[int, int]) -> pg.Surface:
        key = (path, size)
        cached = self._icon_cache.get(key)
        if cached:
            return cached
        image = resource_manager.get_image(path)
        if image is None:
            surf = pg.Surface(size, pg.SRCALPHA)
            surf.fill((255, 255, 255))
        else:
            # If this is the glock sprite sheet (horizontal frames), take only the first frame
            if "glock_17_no_suppressor" in path and image.get_width() > image.get_height():
                frame_w = image.get_width() // 7 if image.get_width() >= 7 else image.get_width()
                frame_h = image.get_height()
                frame = pg.Surface((frame_w, frame_h), pg.SRCALPHA)
                frame.blit(image, (0, 0), pg.Rect(0, 0, frame_w, frame_h))
                image = frame
            surf = pg.transform.smoothscale(image, size)
        self._icon_cache[key] = surf
        return surf

    def _calc_content_height(self, padding: int) -> float:
        monsters_height = self._calc_monsters_height()
        items_height = self._calc_items_height()
        return padding + monsters_height + 24 + items_height + padding

    def _calc_monsters_height(self) -> float:
        header = self._section_font.get_height()
        base = header + 10
        if not self.bag.monsters:
            return base + 28
        row_height = 70
        spacing = 12
        return base + len(self.bag.monsters) * (row_height + spacing) - spacing

    def _calc_items_height(self) -> float:
        header = self._section_font.get_height()
        base = header + 10
        if not self.bag.items:
            return base + 28
        row_height = 52
        spacing = 8
        return base + len(self.bag.items) * (row_height + spacing) - spacing
