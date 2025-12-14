from __future__ import annotations
import random
import pygame as pg
from typing import Optional

from src.utils import GameSettings
from src.utils.font_factory import FontFactory
from src.sprites import Sprite
from src.core.services import input_manager, resource_manager


class TaiXiuOverlay:
    """Dice betting mini-game (Tai Xiu)."""

    def __init__(self, bag):
        self.bag = bag
        self.visible = False
        self.bet = 1
        self.choice = "SMALL"  # SMALL <=9, BIG >9
        self.message: Optional[str] = None
        self.bet_input: str = "1"
        self._font = FontFactory.get(28)
        self._small_font = FontFactory.get(22)
        self._hint_font = FontFactory.get(18)
        self.table = Sprite("UI/raw/UI_Flat_Frame03a.png", (GameSettings.SCREEN_WIDTH - 200, GameSettings.SCREEN_HEIGHT - 200))
        self.button = {
            "up": Sprite("UI/raw/UI_Flat_Button01a_1.png", (120, 44)),
            "down": Sprite("UI/raw/UI_Flat_Button01a_1.png", (120, 44)),
            "play": Sprite("UI/raw/UI_Flat_Button01a_2.png", (180, 52)),
            "small": Sprite("UI/raw/UI_Flat_Button01a_1.png", (140, 44)),
            "big": Sprite("UI/raw/UI_Flat_Button01a_1.png", (140, 44)),
            "small_hover": Sprite("UI/raw/UI_Flat_Button01a_2.png", (140, 44)),
            "big_hover": Sprite("UI/raw/UI_Flat_Button01a_2.png", (140, 44)),
        }
        self._backdrop = pg.Surface((GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), pg.SRCALPHA)
        self._backdrop.fill((0, 0, 0, 180))
        self.dice_sheet = resource_manager.get_image("dice/blue_die.png")
        self.dice_faces = self._slice_dice_faces(self.dice_sheet)
        self.rolls = [1, 2, 3]
        self._rolling = False
        self._roll_timer = 0.0
        self._roll_duration = 0.8
        self._pending_finalize = None
        self._orbit_speed = 6.0  # radians per second

    def open(self):
        self.visible = True
        self.bet = 1
        self.choice = "SMALL"
        self.message = None
        self.bet_input = "1"
        self.rolls = [1, 2, 3]
        self._rolling = False
        self._roll_timer = 0.0
        self._pending_finalize = None

    def close(self):
        self.visible = False

    def _slice_dice_faces(self, sheet: pg.Surface) -> list[pg.Surface]:
        # Sheet is 160x112; faces arranged 3 columns x 2 rows as in the source sprite
        faces: list[pg.Surface] = []
        cols = 3
        rows = 2
        cw = sheet.get_width() // cols
        ch = sheet.get_height() // rows
        for y in range(rows):
            for x in range(cols):
                rect = pg.Rect(x * cw, y * ch, cw, ch)
                surf = pg.Surface((cw, ch), pg.SRCALPHA)
                surf.blit(sheet, (0, 0), rect)
                faces.append(pg.transform.smoothscale(surf, (72, 72)))
        return faces[:6]

    def _roll(self):
        self.rolls = [random.randint(1, 6) for _ in range(3)]

    def update(self, dt: float):
        if not self.visible:
            return
        coins = self.bag.get_item_count("Coins")
        max_bet = coins if coins > 0 else 1
        if self._rolling:
            self._roll_timer += dt
            # shuffle display while rolling
            if self._roll_timer < self._roll_duration:
                faces = [random.randint(1, 6) for _ in range(3)]
                random.shuffle(faces)
                # Also shuffle positions over time using dt to permute indices
                permute_steps = max(1, int(dt * 60))
                for _ in range(permute_steps):
                    random.shuffle(faces)
                self.rolls = faces
            else:
                self._rolling = False
                self._roll_timer = 0.0
                if self._pending_finalize:
                    cb = self._pending_finalize
                    self._pending_finalize = None
                    cb()
            return
        mx, my = input_manager.mouse_pos
        click = input_manager.mouse_pressed(1)
        btn_dn_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 - 240, GameSettings.SCREEN_HEIGHT//2 - 20, 120, 44)
        btn_up_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 + 120, GameSettings.SCREEN_HEIGHT//2 - 20, 120, 44)
        play_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 - 90, GameSettings.SCREEN_HEIGHT//2 + 120, 180, 52)
        small_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 - 200, GameSettings.SCREEN_HEIGHT//2 - 90, 140, 44)
        big_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 + 60, GameSettings.SCREEN_HEIGHT//2 - 90, 140, 44)

        if input_manager.key_pressed(pg.K_ESCAPE):
            self.close()
            return
        # type bet amount
        # typed digits: use key_pressed polling for 0-9 and backspace
        for keycode in range(pg.K_0, pg.K_9 + 1):
            if input_manager.key_pressed(keycode):
                digit = chr(keycode - pg.K_0 + ord("0"))
                if len(self.bet_input) < 6:
                    self.bet_input += digit
        if input_manager.key_pressed(pg.K_BACKSPACE):
            self.bet_input = self.bet_input[:-1]
        # sync bet from typed value
        filtered = "".join(ch for ch in self.bet_input if ch.isdigit())
        typed = int(filtered) if filtered else 0
        self.bet = max(1, min(max_bet, typed if typed > 0 else 1))
        self.bet_input = str(typed) if typed > 0 else ""
        if click and small_rect.collidepoint((mx, my)):
            self.choice = "SMALL"
        if click and big_rect.collidepoint((mx, my)):
            self.choice = "BIG"
        if input_manager.key_pressed(pg.K_RETURN) or input_manager.key_pressed(pg.K_SPACE) or (click and play_rect.collidepoint((mx, my))):
            self._play_round(max_bet)

    def _play_round(self, max_bet: int):
        coins = self.bag.get_item_count("Coins")
        if coins <= 0:
            self.message = "No coins to bet!"
            return
        bet = max(1, min(self.bet, max_bet))
        self.bag.add_item("Coins", "ingame_ui/coin.png", -bet)
        self._rolling = True
        self._roll_timer = 0.0
        # finalize result after rolling duration
        def finalize():
            self._roll()
            total = sum(self.rolls)
            result = "SMALL" if total <= 9 else "BIG"
            if result == self.choice:
                win = bet * 2
                self.bag.add_item("Coins", "ingame_ui/coin.png", win)
                self.message = f"Win! Total={total}, +{win} coins"
            else:
                self.message = f"Lose! Total={total}, lost {bet}"
        # store callback for when rolling ends
        self._pending_finalize = finalize

    def draw(self, screen: pg.Surface):
        if not self.visible:
            return
        screen.blit(self._backdrop, (0, 0))
        table_rect = self.table.image.get_rect(center=(GameSettings.SCREEN_WIDTH//2, GameSettings.SCREEN_HEIGHT//2))
        screen.blit(self.table.image, table_rect)

        coins = self.bag.get_item_count("Coins")
        txt = self._font.render(f"Coins: {coins}", True, (0, 0, 0))
        screen.blit(txt, (GameSettings.SCREEN_WIDTH//2 - txt.get_width()//2, table_rect.top + 20))

        # Bet input box
        bet_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 - 100, table_rect.top + 60, 200, 50)
        pg.draw.rect(screen, (240, 240, 240), bet_rect, border_radius=8)
        pg.draw.rect(screen, (80, 80, 80), bet_rect, width=2, border_radius=8)
        bet_txt = self._font.render(f"Bet: {self.bet}", True, (0, 0, 0))
        screen.blit(bet_txt, (bet_rect.x + 12, bet_rect.y + 8))
        typed_txt = self._small_font.render(f"Type amount: {self.bet_input}", True, (0, 0, 0))
        screen.blit(typed_txt, (bet_rect.x + 12, bet_rect.y + 30))

        btn_dn_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 - 240, GameSettings.SCREEN_HEIGHT//2 - 20, 120, 44)
        btn_up_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 + 120, GameSettings.SCREEN_HEIGHT//2 - 20, 120, 44)
        play_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 - 90, GameSettings.SCREEN_HEIGHT//2 + 120, 180, 52)
        small_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 - 200, GameSettings.SCREEN_HEIGHT//2 - 90, 140, 44)
        big_rect = pg.Rect(GameSettings.SCREEN_WIDTH//2 + 60, GameSettings.SCREEN_HEIGHT//2 - 90, 140, 44)

        screen.blit(self.button["play"].image, play_rect)
        screen.blit(self._small_font.render("ROLL", True, (0,0,0)), (play_rect.x + 60, play_rect.y + 14))

        screen.blit(self.button["small_hover" if self.choice=="SMALL" else "small"].image, small_rect)
        screen.blit(self.button["big_hover" if self.choice=="BIG" else "big"].image, big_rect)
        screen.blit(self._small_font.render("SMALL <= 9", True, (0,0,0)), (small_rect.x + 10, small_rect.y + 10))
        screen.blit(self._small_font.render("BIG > 9", True, (0,0,0)), (big_rect.x + 30, big_rect.y + 10))
        choice_txt = self._small_font.render(f"Chosen: {self.choice}", True, (0,0,0))
        screen.blit(choice_txt, (GameSettings.SCREEN_WIDTH//2 - choice_txt.get_width()//2, small_rect.y - 30))

        # dice positions (orbit when rolling)
        base_positions = [
            (GameSettings.SCREEN_WIDTH//2 - 90, GameSettings.SCREEN_HEIGHT//2 + 20),
            (GameSettings.SCREEN_WIDTH//2, GameSettings.SCREEN_HEIGHT//2 + 20),
            (GameSettings.SCREEN_WIDTH//2 + 90, GameSettings.SCREEN_HEIGHT//2 + 20),
        ]
        cx = sum(p[0] for p in base_positions) / 3
        cy = sum(p[1] for p in base_positions) / 3
        if self._rolling:
            angle = self._roll_timer * self._orbit_speed
            radius = 35
            phases = [0, 2.094, 4.188]  # 120 degree offsets
            orbit_positions = []
            for phase in phases:
                px = cx + radius * pg.math.Vector2(1,0).rotate_rad(angle + phase).x
                py = cy + radius * pg.math.Vector2(1,0).rotate_rad(angle + phase).y
                orbit_positions.append((px, py))
        else:
            orbit_positions = base_positions

        for pos, val in zip(orbit_positions, self.rolls):
            face = self.dice_faces[(val-1) % len(self.dice_faces)]
            rect = face.get_rect()
            rect.center = pos
            screen.blit(face, rect)

        if self.message:
            msg = self._small_font.render(self.message, True, (0,0,0))
            screen.blit(msg, (GameSettings.SCREEN_WIDTH//2 - msg.get_width()//2, play_rect.bottom + 10))
