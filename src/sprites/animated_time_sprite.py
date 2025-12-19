from __future__ import annotations
import pygame as pg
from typing import List, Optional, Sequence, Tuple

from src.core.services import resource_manager
from src.utils import PositionCamera


class AnimatedTimeBasedSprite:
    """
    Lightweight animated sprite that advances frames based on per-frame durations.
    Useful for map props or UI elements where you want explicit timing control.
    """

    def __init__(
        self,
        image_path: str | None = None,
        frame_size: Tuple[int, int] | None = None,
        frame_count: int | None = None,
        frame_durations_ms: Sequence[int] | None = None,
        scale_to: Tuple[int, int] | None = None,
        frame_paths: Sequence[str] | None = None,
        frames: List[pg.Surface] | None = None,
    ) -> None:
        """
        :param image_path: Path to the spritesheet.
        :param frame_size: (w, h) of each frame in the sheet.
        :param frame_count: number of frames laid horizontally (ignored when frame_paths is used).
        :param frame_durations_ms: list of durations per frame in milliseconds.
                                  If None, all frames are 100 ms.
        :param scale_to: optional (w, h) to scale each frame to when rendering.
        :param frame_paths: optional list of individual frame image paths (bypasses spritesheet slicing).
        """
        self.frames: List[pg.Surface] = []
        frame_total = 0
        if frames is not None:
            self.frames.extend(frames)
            frame_total = len(self.frames)
        elif frame_paths:
            for p in frame_paths:
                img = resource_manager.get_image(p)
                if scale_to:
                    img = pg.transform.smoothscale(img, scale_to)
                self.frames.append(img)
            frame_total = len(self.frames)
        else:
            if image_path is None or frame_size is None or frame_count is None:
                raise ValueError("Provide image_path, frame_size, frame_count or frame_paths")
            sheet = resource_manager.get_image(image_path)
            fw, fh = frame_size
            for i in range(frame_count):
                rect = pg.Rect(i * fw, 0, fw, fh)
                frame = pg.Surface((fw, fh), pg.SRCALPHA)
                frame.blit(sheet, (0, 0), rect)
                if scale_to:
                    frame = pg.transform.smoothscale(frame, scale_to)
                self.frames.append(frame)
            frame_total = frame_count

        if not self.frames:
            raise ValueError("No frames loaded for AnimatedTimeBasedSprite")

        if frame_durations_ms is None or len(frame_durations_ms) != frame_total:
            # default uniform 100 ms per frame
            self.durations = [100 for _ in range(frame_total)]
        else:
            self.durations = list(frame_durations_ms)

        self.accumulator_ms = 0.0
        self.current_index = 0
        self.position = pg.Vector2(0, 0)
        # Rect for compatibility with other sprite handlers
        w, h = self.frames[0].get_size()
        self.rect = pg.Rect(0, 0, w, h)

    def set_pos(self, x: float, y: float) -> None:
        self.position.update(x, y)
        self.rect.topleft = (int(x), int(y))

    def update(self, dt_seconds: float) -> None:
        """Advance animation using delta time in seconds."""
        self.accumulator_ms += dt_seconds * 1000.0
        while self.accumulator_ms >= self.durations[self.current_index]:
            self.accumulator_ms -= self.durations[self.current_index]
            self.current_index = (self.current_index + 1) % len(self.frames)

    def draw(self, screen: pg.Surface, camera: Optional[PositionCamera] = None) -> None:
        frame = self.frames[self.current_index]
        target_rect = frame.get_rect(topleft=self.rect.topleft)
        if camera:
            screen.blit(frame, camera.transform_rect(target_rect))
        else:
            screen.blit(frame, target_rect)
