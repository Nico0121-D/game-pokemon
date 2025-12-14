from __future__ import annotations
import random
import pygame as pg
from typing import Optional

from src.utils import GameSettings
from src.utils.font_factory import FontFactory
from src.sprites import Sprite
from src.core.services import input_manager, resource_manager


class SlotMachineOverlay:
    """Simple slot machine mini-game."""

    def __init__(self, bag):
        self.bag = bag
        self.visible = False
        self.bet = 1
        self.bet_input = "1"
        self.message: Optional[str] = None
        self._font = FontFactory.get(28)
        self._small_font = FontFactory.get(22)
        self._hint_font = FontFactory.get(18)
        self.bg = Sprite("slot/slot-machine5.png", (GameSettings.SCREEN_WIDTH - 200, GameSettings.SCREEN_HEIGHT - 200))
        self.button_play = Sprite("UI/raw/UI_Flat_Button01a_2.png", (180, 52))
        self.button_small = Sprite("UI/raw/UI_Flat_Button01a_1.png", (140, 44))
        self.button_big = Sprite("UI/raw/UI_Flat_Button01a_1.png", (140, 44))
        self.button_small_hover = Sprite("UI/raw/UI_Flat_Button01a_2.png", (140, 44))
        self.button_big_hover = Sprite("UI/raw/UI_Flat_Button01a_2.png", (140, 44))
        self._backdrop = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
        self._backdrop.fill((0, 0, 0, 180))
        # Use menu sprites as symbols
        self.symbols = [self._load_symbol(i) for i in range(1, 9)]
        self.symbols = [s for s in self.symbols if s is not None]
        self.reels = [0, 1, 2]
        self._spinning = False
        self._spin_timer = 0.0
        self._spin_duration = 1.0
        self.choice = "ANY"  # slots has no small/big; keep for display

    def open(self):
        self.visible = True
        self.bet = 0
        self.bet_input = ""
        self.message = None
        self.reels = [0, 1, 2]
        self._spinning = False
        self._spin_timer = 0.0

    def close(self):
        self.visible = False

    def update(self, dt: float):
        if not self.visible:
            return
        coins = self.bag.get_item_count("Coins")
        max_bet = coins if coins > 0 else 1
        if self._spinning:
            self._spin_timer += dt
            if self._spin_timer < self._spin_duration:
                self.reels = [random.randint(0, len(self.symbols)-1) for _ in range(3)]
            else:
                self._spinning = False
                self._spin_timer = 0.0
                if hasattr(self, "_pending_finalize") and self._pending_finalize:
                    cb = self._pending_finalize
                    self._pending_finalize = None
                    cb()
            return

        mx, my = input_manager.mouse_pos
        click = input_manager.mouse_pressed(1)
        play_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 - 90, GameSettings.SCREEN_HEIGHT//2 + 140, 180, 52)

        # type bet amount
        for keycode in range(pg.K_0, pg.K_9 + 1):
            if input_manager.key_pressed(keycode):
                digit = chr(keycode - pg.K_0 + ord("0"))
                if len(self.bet_input) < 6:
                    self.bet_input += digit
        if input_manager.key_pressed(pg.K_BACKSPACE):
            self.bet_input = self.bet_input[:-1]

        filtered = "".join(ch for ch in self.bet_input if ch.isdigit())
        typed = int(filtered) if filtered else 0
        self.bet = max(1, min(max_bet, typed if typed > 0 else 1))
        # keep input as typed (strip leading zeros), but avoid forcing a leading 1
        self.bet_input = str(typed) if typed > 0 else ""

        if input_manager.key_pressed(pg.K_ESCAPE):
            self.close()
            return
        if input_manager.key_pressed(pg.K_RETURN) or input_manager.key_pressed(pg.K_SPACE) or (click and play_rect.collidepoint((mx, my))):
            self._play_round(max_bet)

    def _play_round(self, max_bet: int):
        coins = self.bag.get_item_count("Coins")
        if coins <= 0:
            self.message = "No coins to bet!"
            return
        bet = max(1, min(self.bet, max_bet))
        self.bag.add_item("Coins", "ingame_ui/coin.png", -bet)
        self._spinning = True
        self._spin_timer = 0.0

        def finalize():
            self.reels = [random.randint(0, len(self.symbols)-1) for _ in range(3)]
            if self.reels[0] == self.reels[1] == self.reels[2]:
                win = bet * 3
                self.bag.add_item("Coins", "ingame_ui/coin.png", win)
                self.message = f"Jackpot! +{win} coins"
            elif self.reels[0] == self.reels[1] or self.reels[1] == self.reels[2] or self.reels[0] == self.reels[2]:
                win = bet * 2
                self.bag.add_item("Coins", "ingame_ui/coin.png", win)
                self.message = f"Double! +{win} coins"
            else:
                self.message = f"Lose! lost {bet}"
        self._pending_finalize = finalize

    def draw(self, screen: pg.Surface):
        if not self.visible:
            return
        screen.blit(self._backdrop, (0, 0))
        bg_rect = self.bg.image.get_rect(center=(GameSettings.SCREEN_WIDTH//2, GameSettings.SCREEN_HEIGHT//2))
        screen.blit(self.bg.image, bg_rect)

        coins = self.bag.get_item_count("Coins")
        txt = self._font.render(f"Coins: {coins}", True, (0, 0, 0))
        screen.blit(txt, (GameSettings.SCREEN_WIDTH//2 - txt.get_width()//2, bg_rect.top + 20))

        # Bet input box
        bet_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 - 100, bg_rect.top + 70, 200, 50)
        pg.draw.rect(screen, (240, 240, 240), bet_rect, border_radius=8)
        pg.draw.rect(screen, (80, 80, 80), bet_rect, width=2, border_radius=8)
        bet_txt = self._font.render(f"Bet: {self.bet}", True, (0, 0, 0))
        screen.blit(bet_txt, (bet_rect.x + 12, bet_rect.y + 8))
        typed_txt = self._small_font.render(f"Type: {self.bet_input}", True, (0, 0, 0))
        screen.blit(typed_txt, (bet_rect.x + 12, bet_rect.y + 30))

        play_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 - 90, GameSettings.SCREEN_HEIGHT//2 + 140, 180, 52)
        screen.blit(self.button_play.image, play_rect)
        screen.blit(self._small_font.render("SPIN", True, (0,0,0)), (play_rect.x + 66, play_rect.y + 14))

        # reels
        reel_y = GameSettings.SCREEN_HEIGHT//2
        reel_x_start = GameSettings.SCREEN_WIDTH//2 - 150
        for i, idx in enumerate(self.reels):
            sym = self.symbols[idx % len(self.symbols)]
            sym_scaled = pg.transform.smoothscale(sym, (90, 90))
            r_rect = sym_scaled.get_rect()
            offset = -20 if i == 0 else (20 if i == 2 else 0)
            r_rect.center = (reel_x_start + i*150 + offset, reel_y + 20)
            screen.blit(sym_scaled, r_rect)

        if self.message:
            msg = self._small_font.render(self.message, True, (0,0,0))
            screen.blit(msg, (GameSettings.SCREEN_WIDTH//2 - msg.get_width()//2, play_rect.bottom + 12))

    def _load_symbol(self, idx: int) -> pg.Surface | None:
        """Load a menu sprite as a slot symbol."""
        try:
            surf = resource_manager.get_image(f"menu_sprites/menusprite{idx}.png")
            return surf.convert_alpha()
        except Exception:
            # fallback to a simple colored square
            s = pg.Surface((64, 64), pg.SRCALPHA)
            s.fill((200, 200 - idx * 10 % 180, 120 + idx * 15 % 120))
            return s
