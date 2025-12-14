
from __future__ import annotations
import pygame as pg
from typing import Optional, Callable, List, Dict
from src.interface.components.component import UIComponent
from src.core.services import input_manager
from src.utils import Logger


class ChatOverlay(UIComponent):
    """Lightweight chat UI similar to Minecraft: toggle with a key, type, press Enter to send."""
    is_open: bool
    _input_text: str
    _cursor_timer: float
    _cursor_visible: bool
    _just_opened: bool
    _scroll_offset: int
    _max_lines: int
    _send_callback: Callable[[str], bool] | None    #  NOTE: This is a callable function, you need to give it a function that sends the message
    _get_messages: Callable[[int], list[dict]] | None # NOTE: This is a callable function, you need to give it a function that gets the messages
    _font_msg: pg.font.Font
    _font_input: pg.font.Font

    def __init__(
        self,
        send_callback: Callable[[str], bool] | None = None,
        get_messages: Callable[[int], list[dict]] | None = None,
        *,
        font_path: str = "assets/fonts/Minecraft.ttf"
    ) -> None:
        self.is_open = False
        self._input_text = ""
        self._cursor_timer = 0.0
        self._cursor_visible = True
        self._just_opened = False
        self._scroll_offset = 0
        self._max_lines = 12
        self._send_callback = send_callback
        self._get_messages = get_messages

        try:
            self._font_msg = pg.font.Font(font_path, 20)
            self._font_input = pg.font.Font(font_path, 22)
        except Exception:
            self._font_msg = pg.font.SysFont("consolas", 20)
            self._font_input = pg.font.SysFont("consolas", 22)

    def open(self) -> None:
        if not self.is_open:
            self.is_open = True
            self._cursor_timer = 0.0
            self._cursor_visible = True
            self._just_opened = True

    def close(self) -> None:
        self.is_open = False

    def _handle_typing(self, dt: float) -> None:
        # Letters and digits
        shift = input_manager.key_down(pg.K_LSHIFT) or input_manager.key_down(pg.K_RSHIFT)
        for k in range(pg.K_a, pg.K_z + 1):
            if input_manager.key_pressed(k):
                ch = chr(ord('a') + (k - pg.K_a))
                self._input_text += (ch.upper() if shift else ch)
        for k in range(pg.K_0, pg.K_9 + 1):
            if input_manager.key_pressed(k):
                ch = chr(ord('0') + (k - pg.K_0))
                self._input_text += ch
        # Space and basic punctuation
        if input_manager.key_pressed(pg.K_SPACE):
            self._input_text += " "
        if input_manager.key_pressed(pg.K_COMMA):
            self._input_text += ","
        if input_manager.key_pressed(pg.K_PERIOD):
            self._input_text += "."
        if input_manager.key_pressed(pg.K_MINUS):
            self._input_text += "-" if not shift else "_"
        if input_manager.key_pressed(pg.K_BACKSPACE):
            self._input_text = self._input_text[:-1]
        # Scroll history when open (PgUp/PgDn)
        scroll_delta = 0.0
        if getattr(input_manager, "mouse_wheel", 0) != 0:
            scroll_delta += input_manager.mouse_wheel * dt * 400  # align with switch menu (wheel up -> older)
        if input_manager.key_down(pg.K_UP):
            scroll_delta += 100 * dt
        if input_manager.key_down(pg.K_DOWN):
            scroll_delta -= 100 * dt
        if input_manager.key_pressed(pg.K_PAGEUP):
            scroll_delta += 250 * dt
        if input_manager.key_pressed(pg.K_PAGEDOWN):
            scroll_delta -= 250 * dt
        if scroll_delta:
            self._scroll_offset = max(0, min(2000, self._scroll_offset + scroll_delta))

        # Enter to send
        if input_manager.key_pressed(pg.K_RETURN) or input_manager.key_pressed(pg.K_KP_ENTER):
            txt = self._input_text.strip()
            if txt and self._send_callback:
                ok = False
                try:
                    ok = self._send_callback(txt)
                except Exception:
                    ok = False
                if ok:
                    self._input_text = ""

    def update(self, dt: float) -> None:
        if not self.is_open:
            self._scroll_offset = 0
            return
        # Close on Escape
        if input_manager.key_pressed(pg.K_ESCAPE):
            self.close()
            return
        # Typing
        if self._just_opened:
            self._just_opened = False
        else:
            self._handle_typing(dt)
        # Cursor blink
        self._cursor_timer += dt
        if self._cursor_timer >= 0.5:
            self._cursor_timer = 0.0
            self._cursor_visible = not self._cursor_visible

    def draw(self, screen: pg.Surface) -> None:
        # Only draw when chat is open
        if not self.is_open:
            return
        all_msgs = self._get_messages(500) if self._get_messages else []
        lines = []
        if all_msgs:
            # clamp scroll offset to available history
            max_scroll = max(0, len(all_msgs) - self._max_lines)
            self._scroll_offset = max(0, min(self._scroll_offset, max_scroll))
            start = max(0, len(all_msgs) - self._max_lines - int(self._scroll_offset))
            end = min(len(all_msgs), start + self._max_lines)
            lines = all_msgs[start:end]
        sw, sh = screen.get_size()
        x = 10
        # Move chat stack higher and make taller
        line_h = self._font_msg.get_height() + 6
        msg_block_h = max(120, line_h * max(1, len(lines)) + 12)
        y = sh - msg_block_h - 70
        # Draw background for messages
        if lines:
            container_w = max(200, int((sw - 20) * 0.7))
            bg = pg.Surface((container_w, msg_block_h), pg.SRCALPHA)
            bg.fill((0, 0, 0, 110 if self.is_open else 70))
            _ = screen.blit(bg, (x, y))
            # Render messages
            draw_y = y + 8
            for m in lines:
                sender = str(m.get("from", ""))
                text = str(m.get("text", ""))
                surf = self._font_msg.render(f"{sender}: {text}", True, (255, 255, 255))
                _ = screen.blit(surf, (x + 10, draw_y))
                draw_y += surf.get_height() + 4
        # Input box
        box_h = 32
        box_w = max(200, int((sw - 20) * 0.7))
        box_y = sh - box_h - 12
        # Background box
        bg2 = pg.Surface((box_w, box_h), pg.SRCALPHA)
        bg2.fill((0, 0, 0, 160))
        _ = screen.blit(bg2, (x, box_y))
        # Text
        txt = self._input_text
        text_surf = self._font_input.render(txt, True, (255, 255, 255))
        _ = screen.blit(text_surf, (x + 8, box_y + 4))
        # Caret
        if self._cursor_visible:
            cx = x + 8 + text_surf.get_width() + 2
            cy = box_y + 6
            pg.draw.rect(screen, (255, 255, 255), pg.Rect(cx, cy, 2, box_h - 12))
