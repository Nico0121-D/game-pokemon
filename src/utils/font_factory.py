from __future__ import annotations
import pygame as pg
from src.core.services import resource_manager

class FontFactory:
    DEFAULT_FONT_PATH = 'Minecraft.ttf'

    @classmethod
    def get(cls, size: int) -> pg.font.Font:
        return resource_manager.get_font(cls.DEFAULT_FONT_PATH, size)
