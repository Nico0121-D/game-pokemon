from __future__ import annotations
import pygame as pg
from typing import List, Dict

from src.core.services import input_manager, resource_manager
from src.utils import GameSettings, Logger
from src.utils.font_factory import FontFactory
from src.sprites import Sprite


class ShopOverlay:
    """Simple buy/sell overlay."""

    def __init__(self, bag):
        self.bag = bag
        self.visible = False
        self.mode = "buy"  # or "sell"
        self.selection = 0
        self._font = FontFactory.get(28)
        self._small_font = FontFactory.get(22)
        self._hint_font = FontFactory.get(16)
        self._section_font = FontFactory.get(30)
        self.buy_items: List[Dict[str, object]] = [
            {"name": "Potion", "price": 10, "sprite_path": "ingame_ui/potion.png", "type": "item"},
            {"name": "Pokeball", "price": 15, "sprite_path": "ingame_ui/ball.png", "type": "item"},
            {"name": "Super Potion", "price": 25, "sprite_path": "ingame_ui/potion.png", "type": "item"},
            {"name": "Heal Potion", "price": 35, "sprite_path": "ingame_ui/potion.png", "type": "item"},
            {"name": "Strength Potion", "price": 40, "sprite_path": "ingame_ui/strpotion.png", "type": "item"},
            {"name": "Defense Potion", "price": 35, "sprite_path": "ingame_ui/potion.png", "type": "item"},
            {"name": "Glock", "price": 120, "sprite_path": "ingame_ui/glock_17_no_suppressor.png", "type": "item"},
        ]
        self.hint_text: str | None = None
        self.scroll_offset: float = 0.0
        self.frame_rect = pg.Rect(120, 80, GameSettings.SCREEN_WIDTH - 240, GameSettings.SCREEN_HEIGHT - 200)
        self.frame_sprite = Sprite('UI/raw/UI_Flat_Frame03a.png', (self.frame_rect.width, self.frame_rect.height))
        self._backdrop = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
        self._backdrop.fill((0, 0, 0, 160))
        self._icon_cache: dict[tuple[str, tuple[int, int]], pg.Surface] = {}
        self.hint_banner = Sprite("UI/raw/UI_Flat_Banner04a.png", (420, 48))
        self.title_banner = Sprite("UI/raw/UI_Flat_Banner04a.png", (220, 48))
        self.tab_banner = Sprite("UI/raw/UI_Flat_Banner04a.png", (140, 44))
        self.button_buy = Sprite("UI/raw/UI_Flat_Button01a_1.png", (140, 44))
        self.button_sell = Sprite("UI/raw/UI_Flat_Button01a_1.png", (140, 44))
        self.button_buy_hover = Sprite("UI/raw/UI_Flat_Button01a_2.png", (140, 44))
        self.button_sell_hover = Sprite("UI/raw/UI_Flat_Button01a_2.png", (140, 44))
        self.coin_bar = Sprite("UI/raw/UI_Flat_Bar01a.png", (220, 44))

    def open(self) -> None:
        self.visible = True
        self.selection = 0
        self.mode = "buy"
        self.scroll_offset = 0.0
        self.hint_text = None

    def close(self) -> None:
        self.visible = False

    def set_hint(self, text: str) -> None:
        self.hint_text = text

    def update(self, dt: float) -> None:
        if not self.visible:
            return
        items = self._current_items()
        mouse_pos = input_manager.mouse_pos
        click = input_manager.mouse_pressed(1)
        scroll_delta = 0.0
        if input_manager.mouse_wheel != 0:
            scroll_delta -= input_manager.mouse_wheel * dt * 400
        if input_manager.key_down(pg.K_UP):
            scroll_delta -= 100 * dt
        if input_manager.key_down(pg.K_DOWN):
            scroll_delta += 100 * dt
        if scroll_delta != 0.0:
            self.scroll_offset = max(0.0, min(self.scroll_offset + scroll_delta, max(0.0, self._max_scroll(items))))

        # Toggle buy/sell with mouse on tabs
        panel_rect = self.frame_rect
        tab_buy = pg.Rect(panel_rect.x + 260, panel_rect.y + 14, 140, 44)
        tab_sell = pg.Rect(panel_rect.x + 410, panel_rect.y + 14, 140, 44)
        if click:
            if tab_buy.collidepoint(mouse_pos):
                self.mode = "buy"
                self.selection = 0
                self.scroll_offset = 0.0
            if tab_sell.collidepoint(mouse_pos):
                self.mode = "sell"
                self.selection = 0
                self.scroll_offset = 0.0

        if input_manager.key_pressed(pg.K_ESCAPE):
            self.close()
            return
        if input_manager.key_pressed(pg.K_TAB):
            self.mode = "sell" if self.mode == "buy" else "buy"
            self.selection = 0
            self.scroll_offset = 0
        if input_manager.key_pressed(pg.K_UP):
            self.selection = (self.selection - 1) % max(1, len(items))
        if input_manager.key_pressed(pg.K_DOWN):
            self.selection = (self.selection + 1) % max(1, len(items))
        if input_manager.key_pressed(pg.K_RETURN) or input_manager.key_pressed(pg.K_SPACE):
            if items:
                self._execute(items[self.selection])
        # mouse selection/click
        start_y = panel_rect.y + 110
        line_h = 60
        hover_desc: str | None = None
        for idx, item in enumerate(items):
            y = start_y + (idx * line_h) - self.scroll_offset
            if y < start_y - line_h or y > panel_rect.bottom - 40:
                continue
            row_rect = pg.Rect(panel_rect.x + 10, y - 6, panel_rect.width - 20, 52)
            if row_rect.collidepoint(mouse_pos):
                self.selection = idx
                hover_desc = self._item_description(item)
                if click:
                    self._execute(item)
        if hover_desc:
            self.hint_text = hover_desc

    def _execute(self, item: Dict[str, object]) -> None:
        coins = self.bag.get_item_count("Coins")
        name = str(item["name"])
        price = int(item.get("price", 0))
        sprite_path = str(item.get("sprite_path", "ingame_ui/coin.png"))
        kind = item.get("type", "item")
        if self.mode == "buy":
            if coins < price:
                Logger.warning("Not enough coins to buy %s", name)
                return
            self.bag.add_item("Coins", "ingame_ui/coin.png", -price)
            if kind == "monster":
                template = item.get("template") or {}
                monster = {
                    "name": template.get("name", name),
                    "hp": template.get("hp", 50),
                    "max_hp": template.get("max_hp", 50),
                    "level": template.get("level", 5),
                    "sprite_path": template.get("sprite_path", sprite_path),
                }
                self.bag.add_monster(monster)
            else:
                self.bag.add_item(name, sprite_path, 1)
        else:
            if kind == "monster":
                removed = self.bag.remove_monster_by_name(name)
                if removed is None:
                    Logger.warning("No monster to sell")
                    return
                sell_price = max(1, price // 2)
                self.bag.add_item("Coins", "ingame_ui/coin.png", sell_price)
            else:
                count = self.bag.get_item_count(name)
                if count <= 0:
                    Logger.warning("Nothing to sell")
                    return
                sell_price = max(1, price // 2)
                self.bag.add_item(name, sprite_path, -1)
                self.bag.add_item("Coins", "ingame_ui/coin.png", sell_price)

    def _current_items(self) -> List[Dict[str, object]]:
        if self.mode == "buy":
            return self.buy_items
        sell_items: List[Dict[str, object]] = [
            {"name": itm["name"], "price": itm.get("price", 5), "sprite_path": itm.get("sprite_path", ""), "count": itm.get("count", 1), "type": "item"}
            for itm in self.bag.items
            if itm["name"].lower() != "coins"
        ]
        sell_monsters = [
            {"name": mon.get("name", "Monster"), "price": 50, "sprite_path": mon.get("sprite_path", "menu_sprites/menusprite1.png"), "type": "monster"}
            for mon in self.bag.monsters
        ]
        return sell_items + sell_monsters

    def _item_description(self, item: Dict[str, object]) -> str:
        name = str(item.get("name", "")).lower()
        if "potion" in name and "super" not in name and "heal" not in name and "strength" not in name and "defense" not in name:
            return "Potion: restores a small amount of HP."
        if "super potion" in name:
            return "Super Potion: restores more HP."
        if "heal potion" in name:
            return "Heal Potion: fully heals a monster."
        if "strength potion" in name:
            return "Strength Potion: boosts attack."
        if "defense potion" in name:
            return "Defense Potion: boosts defense."
        if "pokeball" in name:
            return "Pokeball: catch wild monsters."
        if "glock" in name:
            return "Glock: ends the current battle."
        if item.get("type") == "monster":
            return "Monster: add this creature to your party."
        return "Item."

    def draw(self, screen: pg.Surface) -> None:
        if not self.visible:
            return
        # dim background
        screen.blit(self._backdrop, (0, 0))
        panel_rect = self.frame_rect
        # outer frame like backpack overlay
        screen.blit(self.frame_sprite.image, panel_rect)

        # Title banner
        title = f"Shop - {self.mode.upper()}"
        title_rect = self.title_banner.image.get_rect()
        title_rect.topleft = (panel_rect.x + 16, panel_rect.y + 10)
        screen.blit(self.title_banner.image, title_rect)
        screen.blit(self._font.render(title, True, (0, 0, 0)), (title_rect.x + 14, title_rect.y + 10))

        # Tabs
        tab_buy = pg.Rect(panel_rect.x + 260, panel_rect.y + 14, 140, 44)
        tab_sell = pg.Rect(panel_rect.x + 410, panel_rect.y + 14, 140, 44)
        for tab_rect, label, active in [(tab_buy, "BUY", self.mode == "buy"), (tab_sell, "SELL", self.mode == "sell")]:
            btn_sprite = self.button_buy_hover if active else self.button_buy
            screen.blit(btn_sprite.image, tab_rect)
            text_pos = (tab_rect.x + 40, tab_rect.y + 10)
            screen.blit(self._small_font.render(label, True, (0, 0, 0)), text_pos)

        items = self._current_items()
        list_rect = pg.Rect(panel_rect.x + 16, panel_rect.y + 108, panel_rect.width - 32, panel_rect.height - 176)
        pg.draw.rect(screen, (20, 24, 40, 220), list_rect, border_radius=8)

        start_y = list_rect.y + 12
        line_h = 60
        hover_desc: str | None = None
        for idx, item in enumerate(items):
            y = start_y + (idx * line_h) - self.scroll_offset
            if y < start_y - line_h or y > list_rect.bottom - 20:
                continue
            row_rect = pg.Rect(list_rect.x + 6, y - 6, list_rect.width - 12, 52)
            base_color = (30, 38, 65) if idx == self.selection else (24, 28, 48)
            border_color = (140, 200, 255) if idx == self.selection else (80, 100, 140)
            pg.draw.rect(screen, base_color, row_rect, border_radius=8)
            pg.draw.rect(screen, border_color, row_rect, width=2, border_radius=8)

            icon = self._get_icon(str(item.get("sprite_path", "")), (30, 30))
            icon_rect = icon.get_rect()
            icon_rect.midleft = (row_rect.x + 26, row_rect.centery)
            screen.blit(icon, icon_rect)

            name = str(item["name"])
            price = int(item.get("price", 0))
            count = item.get("count")
            price_text = f"{price} coins" if self.mode == "buy" else f"Sell for {max(1, price//2)}"
            name_text = self._small_font.render(name, True, (235, 235, 255))
            price_surf = self._small_font.render(price_text, True, (200, 220, 200))
            screen.blit(name_text, (icon_rect.right + 16, row_rect.y + 8))
            screen.blit(price_surf, (icon_rect.right + 16, row_rect.y + 28))
            if count is not None:
                count_text = self._small_font.render(f"x{count}", True, (255, 220, 160))
                screen.blit(count_text, (row_rect.right - 80, row_rect.y + 16))
            if row_rect.collidepoint(input_manager.mouse_pos):
                hover_desc = self._item_description(item)

        coins = self.bag.get_item_count("Coins")
        coins_text = f"Coins: {coins}"
        coin_rect = self.coin_bar.image.get_rect()
        coin_rect.topright = (panel_rect.right - 20, panel_rect.y + 12)
        screen.blit(self.coin_bar.image, coin_rect)
        screen.blit(self._font.render(coins_text, True, (0, 0, 0)), (coin_rect.x + 14, coin_rect.y + 8))

        # Hover tooltip near cursor
        if hover_desc:
            tip = self._hint_font.render(hover_desc, True, (255, 255, 255))
            pad = 6
            bg = pg.Surface((tip.get_width() + pad * 2, tip.get_height() + pad * 2), pg.SRCALPHA)
            bg.fill((0, 0, 0, 200))
            bg.blit(tip, (pad, pad))
            mx, my = input_manager.mouse_pos
            tip_rect = bg.get_rect(topleft=(mx + 12, my + 12))
            screen.blit(bg, tip_rect)

    def draw_hint_world(self, screen: pg.Surface) -> None:
        if self.visible:
            return
        if not self.hint_text:
            return
        surf = self._hint_font.render(self.hint_text, True, (0, 0, 0))
        banner = pg.transform.scale(self.hint_banner.image, (surf.get_width() + 24, max(32, surf.get_height() + 12)))
        pos = (GameSettings.SCREEN_WIDTH - banner.get_width() - 20, GameSettings.SCREEN_HEIGHT - 90)
        screen.blit(banner, pos)
        screen.blit(surf, (pos[0] + 10, pos[1] + (banner.get_height() - surf.get_height()) // 2))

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
            # If this is the glock spritesheet (horizontal frames), take the first frame only
            if "glock_17_no_suppressor" in path and image.get_width() > image.get_height():
                frame_w = image.get_width() // 7 if image.get_width() >= 7 else image.get_width()
                frame_h = image.get_height()
                frame = pg.Surface((frame_w, frame_h), pg.SRCALPHA)
                frame.blit(image, (0, 0), pg.Rect(0, 0, frame_w, frame_h))
                image = frame
            surf = pg.transform.smoothscale(image, size)
        self._icon_cache[key] = surf
        return surf

    def _max_scroll(self, items: List[Dict[str, object]]) -> float:
        line_h = 60
        visible_h = (self.frame_rect.height - 170)
        total_h = len(items) * line_h
        return max(0.0, total_h - visible_h)
