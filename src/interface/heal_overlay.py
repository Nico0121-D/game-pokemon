from __future__ import annotations
import pygame as pg

from src.core.services import input_manager, resource_manager, sound_manager
from src.utils import GameSettings
from src.utils.font_factory import FontFactory
from src.sprites import Sprite


class HealOverlay:
    """Overlay to heal individual Pokemon for free."""

    def __init__(self, bag):
        self.bag = bag
        self.visible = False
        self.selection = 0
        self.cost = 0
        self._font = FontFactory.get(28)
        self._small = FontFactory.get(14)
        self._backdrop = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
        self._backdrop.fill((0, 0, 0, 180))
        self.frame_rect = pg.Rect(140, 100, GameSettings.SCREEN_WIDTH - 280, GameSettings.SCREEN_HEIGHT - 220)
        self.frame_sprite = Sprite("UI/raw/UI_Flat_Frame03a.png", (self.frame_rect.width, self.frame_rect.height))
        self.banner = Sprite("UI/raw/UI_Flat_Banner04a.png", (320, 48))
        self.coin_bar = Sprite("UI/raw/UI_Flat_Bar01a.png", (200, 44))
        self._icon_cache: dict[tuple[str, tuple[int, int]], pg.Surface] = {}
        self.scroll_offset: float = 0.0
        # Heal animation state
        self.healing_mon: dict | None = None
        self.heal_anim_timer: float = 0.0
        self.heal_anim_duration: float = 1.8
        self.heal_hp_start: float = 0.0
        self.just_opened: bool = False
        self.show_list: bool = True
        self._bgm_paused: bool = False

    def open(self) -> None:
        self.visible = True
        self.selection = 0
        self.scroll_offset = 0.0
        self.healing_mon = None
        self.heal_anim_timer = 0.0
        self.just_opened = True
        self.show_list = True

    def close(self) -> None:
        self.visible = False
        # Ensure music resumes if we paused it for healing
        if self._bgm_paused:
            try:
                sound_manager.resume_all()
            finally:
                self._bgm_paused = False

    def update(self, dt: float) -> None:
        if not self.visible:
            return
        # Skip first frame after opening to avoid double-trigger from the same SPACE press
        if self.just_opened:
            self.just_opened = False
            return
        mons = self.bag.monsters
        if input_manager.key_pressed(pg.K_ESCAPE):
            self.close()
            return
        # If currently animating a heal, only advance the animation
        if self.healing_mon and self.heal_anim_timer < self.heal_anim_duration:
            self.heal_anim_timer = min(self.heal_anim_duration, self.heal_anim_timer + dt)
            t = self.heal_anim_timer / self.heal_anim_duration
            new_hp = int(self.heal_hp_start + t * (self.healing_mon.get("max_hp", self.heal_hp_start) - self.heal_hp_start))
            self.healing_mon["hp"] = min(new_hp, self.healing_mon.get("max_hp", new_hp))
            # End animation instantly when done
            if self.heal_anim_timer >= self.heal_anim_duration:
                self.healing_mon = None
                self.show_list = True
                if self._bgm_paused:
                    try:
                        sound_manager.resume_all()
                    finally:
                        self._bgm_paused = False
            return
        # Scroll control
        scroll_delta = 0.0
        if input_manager.mouse_wheel != 0:
            scroll_delta -= input_manager.mouse_wheel * dt * 400
        if input_manager.key_down(pg.K_UP):
            scroll_delta -= 120 * dt
        if input_manager.key_down(pg.K_DOWN):
            scroll_delta += 120 * dt
        if scroll_delta:
            max_scroll = max(0.0, max(0, len(mons) * 64 - (self.frame_rect.height - 140)))
            self.scroll_offset = max(0.0, min(self.scroll_offset + scroll_delta, max_scroll))
        if input_manager.key_pressed(pg.K_UP):
            self.selection = (self.selection - 1) % max(1, len(mons))
        if input_manager.key_pressed(pg.K_DOWN):
            self.selection = (self.selection + 1) % max(1, len(mons))
        if input_manager.key_pressed(pg.K_RETURN) or input_manager.key_pressed(pg.K_SPACE):
            if mons:
                self._heal_mon(mons[self.selection])
        # Mouse selection
        mouse_pos = input_manager.mouse_pos
        click = input_manager.mouse_pressed(1)
        start_y = self.frame_rect.y + 110
        line_h = 64
        for idx, mon in enumerate(mons):
            y = start_y + idx * line_h - self.scroll_offset
            row_rect = pg.Rect(self.frame_rect.x + 12, y - 8, self.frame_rect.width - 24, line_h)
            if row_rect.collidepoint(mouse_pos):
                self.selection = idx
                if click:
                    self._heal_mon(mon)
        # Heal animation timer
        if self.healing_mon and self.heal_anim_timer < self.heal_anim_duration:
            self.heal_anim_timer = min(self.heal_anim_duration, self.heal_anim_timer + dt)
            t = self.heal_anim_timer / self.heal_anim_duration
            new_hp = int(self.heal_hp_start + t * (self.healing_mon.get("max_hp", self.heal_hp_start) - self.heal_hp_start))
            self.healing_mon["hp"] = min(new_hp, self.healing_mon.get("max_hp", new_hp))

    def _heal_mon(self, mon: dict) -> None:
        # Skip if already full HP
        if mon.get("hp", 0) >= mon.get("max_hp", mon.get("hp", 0)):
            return
        # Deduct coins only if a non-zero cost is configured
        if self.cost > 0:
            self.bag.add_item("Coins", "ingame_ui/coin.png", -self.cost)
        try:
            # Pause background music during the heal sound to keep it clear
            sound_manager.pause_all()
            self._bgm_paused = True
            sound_manager.play_sound("Health Bar Fill Sound Effect.mp3", volume=1.0, speed=3.0)
        except Exception:
            self._bgm_paused = False
        self.healing_mon = mon
        self.heal_hp_start = mon.get("hp", 0)
        self.heal_anim_timer = 0.0
        self.show_list = False

    def draw(self, screen: pg.Surface) -> None:
        if not self.visible:
            return
        screen.blit(self._backdrop, (0, 0))
        healing = self.healing_mon is not None
        # Frame (screen-space; direct blit)
        if not healing:
            screen.blit(self.frame_sprite.image, (self.frame_rect.x, self.frame_rect.y))
        # Title
        if not healing:
            banner_rect = self.banner.image.get_rect(center=(self.frame_rect.centerx, self.frame_rect.y + 40))
            # No hint text while healing; keep header hidden
        # Coins
        if not healing:
            coins = self.bag.get_item_count("Coins")
            coin_rect = self.coin_bar.image.get_rect()
            coin_rect.topright = (self.frame_rect.right - 20, self.frame_rect.y + 20)
            screen.blit(self.coin_bar.image, (coin_rect.x, coin_rect.y))
            coin_text = self._small.render(f"Coins: {coins}", True, (0, 0, 0))
            screen.blit(coin_text, coin_text.get_rect(center=coin_rect.center))

        # List mons
        if self.show_list and not self.healing_mon:
            mons = self.bag.monsters
            start_y = self.frame_rect.y + 110
            line_h = 64
            # Clip list to frame interior
            clip = pg.Rect(self.frame_rect.x + 8, self.frame_rect.y + 90, self.frame_rect.width - 16, self.frame_rect.height - 140)
            prev_clip = screen.get_clip()
            screen.set_clip(clip)
            for idx, mon in enumerate(mons):
                y = start_y + idx * line_h - self.scroll_offset
                row_rect = pg.Rect(self.frame_rect.x + 16, y - 10, self.frame_rect.width - 32, line_h)
                # Switch-style colors
                base_color = (58, 82, 138)
                border_color = (140, 200, 255)
                if idx == self.selection:
                    base_color = (45, 60, 100)
                    border_color = (140, 200, 255)
                pg.draw.rect(screen, base_color, row_rect, border_radius=10)
                pg.draw.rect(screen, border_color, row_rect, width=2, border_radius=10)
                # icon
                sprite_path = mon.get("sprite_path", "menu_sprites/menusprite1.png")
                icon = self._get_idle_frame(sprite_path, (48, 48))
                if icon:
                    icon_rect = icon.get_rect()
                    icon_rect.midleft = (row_rect.x + 40, row_rect.centery)
                    screen.blit(icon, icon_rect)
                text_x = row_rect.x + 100
                name = mon.get("name", "Mon")
                level = mon.get("level", 1)
                hp = mon.get("hp", 0)
                mx = mon.get("max_hp", hp)
                name_text = self._small.render(name, True, (255, 255, 255))
                level_text = self._small.render(f"Lv. {level}", True, (200, 220, 200))
                screen.blit(name_text, (text_x, row_rect.y + 6))
                screen.blit(level_text, (text_x, row_rect.y + 30))
                bar_width = row_rect.width - (text_x - row_rect.x) - 30
                hp_rect = pg.Rect(text_x, row_rect.bottom - 22, bar_width, 10)
                pg.draw.rect(screen, (55, 60, 80), hp_rect, border_radius=5)
                ratio = hp / mx if mx else 0
                fill_rect = hp_rect.copy()
                fill_rect.width = max(4, int(hp_rect.width * max(0.0, min(1.0, ratio))))
                pg.draw.rect(screen, (115, 220, 150), fill_rect, border_radius=5)
                hp_text = self._small.render(f"{hp}/{mx} HP", True, (225, 255, 230))
                screen.blit(hp_text, (hp_rect.x, hp_rect.y - 22))
            screen.set_clip(prev_clip)
        # Healing overlay in center
        if self.healing_mon:
            # Darken screen further when animating heal
            dim = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
            dim.fill((0, 0, 0, 140))
            screen.blit(dim, (0, 0))
            self._draw_heal_anim(screen)

    def _get_icon(self, path: str, size: tuple[int, int]) -> pg.Surface | None:
        key = (path, size)
        if key in self._icon_cache:
            return self._icon_cache[key]
        try:
            img = resource_manager.get_image(path)
            surf = pg.transform.smoothscale(img, size)
            self._icon_cache[key] = surf
            return surf
        except Exception:
            return None

    def _get_idle_frame(self, menu_path: str, size: tuple[int, int]) -> pg.Surface | None:
        """Return first frame from battle idle sheet matching menu sprite index."""
        digits = "".join(ch for ch in menu_path if ch.isdigit())
        if not digits:
            return self._get_icon(menu_path, size)
        try:
            idx = int(digits)
        except ValueError:
            return self._get_icon(menu_path, size)
        sheet_path = f"sprites/sprite{idx}_idle.png"
        try:
            sheet = resource_manager.get_image(sheet_path)
        except Exception:
            return self._get_icon(menu_path, size)
        if sheet.get_width() <= 0 or sheet.get_height() <= 0:
            return self._get_icon(menu_path, size)
        frame_w = sheet.get_width() // 4
        frame_h = sheet.get_height()
        frame = sheet.subsurface(pg.Rect(0, 0, frame_w, frame_h)).copy()
        return pg.transform.smoothscale(frame, size)

    def _draw_heal_anim(self, screen: pg.Surface) -> None:
        mon = self.healing_mon
        if not mon:
            return
        center = (GameSettings.SCREEN_WIDTH // 2, GameSettings.SCREEN_HEIGHT // 2)
        # Sprite
        sprite_path = mon.get("sprite_path", "menu_sprites/menusprite1.png")
        icon = self._get_idle_frame(sprite_path, (120, 120))
        if icon:
            rect = icon.get_rect(center=center)
            screen.blit(icon, rect.topleft)
        # HP bar anim
        max_hp = mon.get("max_hp", 1)
        hp = mon.get("hp", 0)
        bar_w = 220
        bar_h = 18
        bar_rect = pg.Rect(center[0] - bar_w // 2, center[1] - 110, bar_w, bar_h)
        pg.draw.rect(screen, (40, 40, 40), bar_rect, border_radius=4)
        fill_w = int(bar_w * max(0, min(1, hp / max_hp))) if max_hp > 0 else 0
        fill_rect = pg.Rect(bar_rect.x, bar_rect.y, fill_w, bar_h)
        pg.draw.rect(screen, (90, 200, 90), fill_rect, border_radius=4)
        txt = self._small.render(f"HP: {hp}/{max_hp}", True, (0, 0, 0))
        screen.blit(txt, txt.get_rect(center=bar_rect.center))
