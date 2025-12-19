from __future__ import annotations
import pygame as pg
import random

from src.scenes.scene import Scene
from src.utils import GameSettings, Logger, load_sound
from src.utils.font_factory import FontFactory
from src.core.services import scene_manager, resource_manager, input_manager
from src.data.bag import SPRITE_NAME_MAP
from src.interface.evolution_overlay import EvolutionOverlay
from src.core.services import sound_manager


EVOLUTION_CHAIN = {
    "Orchynx": "Metalynx",
    "Metalynx": "Mega Metalynx",
    "Raptorch": "Archilles",
    "Archilles": "Mega Archilles",
    "Eletux": "Electruxo",
    "Electruxo": "Mega Electruxo",
}


class EvolutionScene(Scene):
    def __init__(self, game_manager):
        super().__init__()
        self.game_manager = game_manager
        self.bg = self._safe_image("backgroundevo.jpg", (GameSettings.SCREEN_WIDTH, GameSettings.SCREEN_HEIGHT), fill=(30, 20, 50))
        self.chamber_up = self._safe_image("chamberup.png", (220, 260), fill=(90, 120, 180))
        self.chamber_down = self._safe_image("chamberdown.png", (220, 120), fill=(60, 90, 140))
        self.monitor = self._safe_image("monitor.png", (180, 90), fill=(240, 210, 60))
        self.slot_frame = self._safe_image("slot.png", (160, 190), fill=(40, 60, 90))
        self.slot_hover = self._safe_image("slothoover.png", self.slot_frame.get_size(), fill=(60, 80, 110))
        self.button = self._safe_image("UI/raw/UI_Flat_Button01a_1.png", (180, 52), fill=(80, 140, 90))
        self.button_hover = self._safe_image("UI/raw/UI_Flat_Button01a_2.png", (180, 52), fill=(90, 160, 110))
        self._icon_cache = {}
        self._font = FontFactory.get(26)
        self._small = FontFactory.get(18)
        self.selection_slots: list[dict | None] = [None, None, None]
        self.list_selection = 0
        self.scroll_offset = 0.0
        self.list_open = False
        self.anim_state = "idle"
        self.chamber_up_y = 120
        # Move chamber up to meet down platform snugly
        self.chamber_up_target = 360
        self.anim_timer = 0.0
        self.anim_duration_down = 0.6
        # Vibrate longer (4x)
        self.anim_duration_vibrate = 1.6
        self.anim_duration_up = 0.6
        self.anim_mon: dict | None = None
        self.anim_result: dict | None = None
        self.overlay = EvolutionOverlay()
        # Steam sounds
        self.steam3_len = 0.8
        self.steam4_len = 0.8
        # Particles
        self.spark_images = []
        for name in ["png_electric_spark2.png", "png_electric_spark3.png", "png_electric_spark4.png", "png_electric_spark6.png"]:
            try:
                self.spark_images.append(resource_manager.get_image(f"particals/{name}"))
            except Exception:
                continue
        try:
            self.smoke_particle = resource_manager.get_image("particals/png_particle_smoke.png")
        except Exception:
            self.smoke_particle = None
        self.spark_timer = 0.0
        self.spark_interval = 0.04  # slightly fewer sparks
        self.spark_positions: list[dict] = []
        self.smoke_timer = 0.0
        self.smoke_interval = 0.051  # even more smoke
        self.smoke_positions: list[dict] = []

    def enter(self) -> None:
        self.selection_slots = [None, None, None]
        self.list_selection = 0
        self.scroll_offset = 0.0
        self.anim_state = "idle"
        self.anim_timer = 0.0
        self.anim_mon = None
        self.anim_result = None
        self.chamber_up_y = -self.chamber_up.get_height()
        # Load steam sounds and sync movement durations
        try:
            s3 = load_sound("steam3.mp3")
            self.steam3_len = max(0.1, s3.get_length())
        except Exception:
            self.steam3_len = 0.8
        try:
            s4 = load_sound("steam4.mp3")
            self.steam4_len = max(0.1, s4.get_length())
        except Exception:
            self.steam4_len = 1.6
        self.anim_duration_down = self.steam3_len
        self.anim_duration_vibrate = self.steam4_len
        self.anim_duration_up = self.steam3_len
        # Play Loki ending theme as BGM (stops previous)
        try:
            sound_manager.play_bgm("LOKI ENDING.mp3")
        except Exception:
            sound_manager.stop_all_sounds()

    def exit(self) -> None:
        pass

    def update(self, dt: float) -> None:
        if input_manager.key_pressed(pg.K_ESCAPE):
            if self.overlay.visible:
                self.overlay.hide()
            elif self.list_open:
                self.list_open = False
            else:
                # leave evolution scene
                scene_manager.change_scene("game")
            return
        # If congrats overlay is showing, allow player to dismiss and start another evolution
        if self.overlay.visible:
            click = input_manager.mouse_pressed(1)
            choose_rect = self._choose_button_rect()
            if input_manager.key_pressed(pg.K_SPACE) or input_manager.key_pressed(pg.K_RETURN) or (click and choose_rect.collidepoint(input_manager.mouse_pos)):
                self.overlay.hide()
                self.anim_state = "idle"
                self.selection_slots = [None, None, None]
                self.list_selection = 0
                self.list_open = True  # reopen chooser
                self.scroll_offset = 0.0
                self.anim_mon = None
                self.anim_result = None
                self.chamber_up_y = -self.chamber_up.get_height()
            return
        if self.anim_state == "done":
            # reset state so player can evolve again
            self.anim_state = "idle"
        if self.anim_state != "idle":
            self._update_anim(dt)
            return
        mons = self.game_manager.bag.monsters
        mouse_pos = input_manager.mouse_pos
        click = input_manager.mouse_pressed(1)

        # Allow clicking a slot to clear selection
        slot_w = self.slot_frame.get_width()
        slot_h = self.slot_frame.get_height()
        slot_y = GameSettings.SCREEN_HEIGHT - slot_h - 40
        slot_x0 = GameSettings.SCREEN_WIDTH - (slot_w + 40) * 3 - 40
        if click:
            for i in range(3):
                x = slot_x0 + i * (slot_w + 40)
                slot_rect = pg.Rect(x, slot_y, slot_w, slot_h)
                if slot_rect.collidepoint(mouse_pos) and self.selection_slots[i] is not None:
                    self.selection_slots[i] = None
                    break

        # Toggle list with choose button click
        choose_rect = self._choose_button_rect()
        if click and choose_rect.collidepoint(mouse_pos):
            if not self.list_open:
                self.list_open = True
                self.list_selection = 0
                self.scroll_offset = 0.0
            else:
                self.list_open = False

        if self.list_open:
            # Scroll like switch UI
            if input_manager.key_down(pg.K_UP):
                self.scroll_offset = max(0.0, self.scroll_offset - dt * 200)
            if input_manager.key_down(pg.K_DOWN):
                max_scroll = max(0.0, len(mons) * 70 - 320)
                self.scroll_offset = min(max_scroll, self.scroll_offset + dt * 200)
            if input_manager.mouse_wheel != 0:
                delta = -input_manager.mouse_wheel * 200 * dt
                max_scroll = max(0.0, len(mons) * 70 - 320)
                self.scroll_offset = min(max_scroll, max(0.0, self.scroll_offset + delta))
            if input_manager.key_pressed(pg.K_UP):
                self.list_selection = (self.list_selection - 1) % max(1, len(mons))
            if input_manager.key_pressed(pg.K_DOWN):
                self.list_selection = (self.list_selection + 1) % max(1, len(mons))
            if input_manager.key_pressed(pg.K_SPACE) or input_manager.key_pressed(pg.K_RETURN):
                if mons:
                    self._toggle_select(mons[self.list_selection])
            # Mouse select
            list_rect = pg.Rect(GameSettings.SCREEN_WIDTH - 320, 40, 280, 320)
            start_y = list_rect.y
            line_h = 70
            for idx, mon in enumerate(mons):
                y = start_y + idx * line_h - self.scroll_offset
                row_rect = pg.Rect(list_rect.x, y, list_rect.width, line_h - 6)
                if row_rect.collidepoint(mouse_pos):
                    self.list_selection = idx
                    if click:
                        self._toggle_select(mon)

        # Evolve button
        if self._can_evolve() and click:
            btn_rect = self._evolve_button_rect()
            if btn_rect.collidepoint(mouse_pos):
                self._start_anim()

    def draw(self, screen: pg.Surface) -> None:
        screen.blit(self.bg, (0, 0))
        # Slots on right
        slot_w = self.slot_frame.get_width()
        slot_h = self.slot_frame.get_height()
        slot_y = GameSettings.SCREEN_HEIGHT - slot_h - 40
        slot_x0 = GameSettings.SCREEN_WIDTH - (slot_w + 40) * 3 - 40
        for i in range(3):
            x = slot_x0 + i * (slot_w + 40)
            slot_rect = pg.Rect(x, slot_y, slot_w, slot_h)
            hover = slot_rect.collidepoint(input_manager.mouse_pos)
            slot_surf = self.slot_hover if hover else self.slot_frame
            screen.blit(slot_surf, slot_rect)
            mon = self.selection_slots[i]
            if mon:
                icon = self._get_idle_frame(mon.get("sprite_path", ""), (120, 120))
                if icon:
                    rect = icon.get_rect(center=slot_rect.center)
                    screen.blit(icon, rect)
        # Monitor/button
        if self._can_evolve():
            btn_rect = self._evolve_button_rect()
            hover = btn_rect.collidepoint(input_manager.mouse_pos)
            surf = self.button_hover if hover else self.button
            screen.blit(surf, btn_rect.topleft)
            txt = self._font.render("EVOLVE", True, (0, 0, 0))
            screen.blit(txt, txt.get_rect(center=btn_rect.center))
        # Choose button
        choose_rect = self._choose_button_rect()
        hover = choose_rect.collidepoint(input_manager.mouse_pos)
        surf = self.button_hover if hover else self.button
        screen.blit(surf, choose_rect.topleft)
        c_txt = self._font.render("CHOOSE", True, (0, 0, 0))
        screen.blit(c_txt, c_txt.get_rect(center=choose_rect.center))
        # Chamber left
        base_x = 120
        base_y = GameSettings.SCREEN_HEIGHT - self.chamber_down.get_height() - 40
        screen.blit(self.chamber_down, (base_x, base_y))
        # Draw mon below chamber_up
        if self.anim_state in ("anim_down", "anim_up", "anim_vibrate", "reveal"):
            center_pos = (base_x + self.chamber_down.get_width() // 2, base_y + self.chamber_down.get_height() // 2 - int(30 * 1.5)-25)
            if self.anim_mon:
                icon = self._get_idle_frame(self.anim_mon.get("sprite_path", ""), (140, 140))
                if icon:
                    rect = icon.get_rect(center=center_pos)
                    screen.blit(icon, rect)
            if self.anim_state == "reveal" and self.anim_result:
                icon = self._get_idle_frame(self.anim_result.get("sprite_path", ""), (140, 140))
                if icon:
                    rect = icon.get_rect(center=center_pos)
                    screen.blit(icon, rect)
        screen.blit(self.chamber_up, (base_x, self.chamber_up_y))
        if self.anim_state == "anim_vibrate":
            jitter = random.randint(-4, 4)
            screen.blit(self.chamber_up, (base_x, self.chamber_up_target + jitter))
            self._draw_particles(screen, self.spark_positions)
        elif self.anim_state == "anim_up":
            self._draw_particles(screen, self.smoke_positions)
        # List shown on demand
        if self.list_open:
            self._draw_list(screen)
        # Congrats overlay
        self.overlay.draw(screen)

    # ---------------------- helpers ---------------------
    def _draw_list(self, screen: pg.Surface) -> None:
        mons = self.game_manager.bag.monsters
        # Move list to top-right, away from chamber
        list_rect = pg.Rect(GameSettings.SCREEN_WIDTH - 320, 40, 280, 320)
        pg.draw.rect(screen, (20, 30, 60), list_rect, border_radius=8)
        clip = screen.get_clip()
        screen.set_clip(list_rect.inflate(-8, -8))
        start_y = list_rect.y + 8
        line_h = 70
        for idx, mon in enumerate(mons):
            y = start_y + idx * line_h - self.scroll_offset
            row_rect = pg.Rect(list_rect.x + 8, y, list_rect.width - 16, line_h - 6)
            base = (58, 82, 138)
            border = (140, 200, 255)
            if idx == self.list_selection:
                base = (45, 60, 100)
            pg.draw.rect(screen, base, row_rect, border_radius=8)
            pg.draw.rect(screen, border, row_rect, width=2, border_radius=8)
            icon = self._get_idle_frame(mon.get("sprite_path", ""), (48, 48))
            if icon:
                icon_rect = icon.get_rect()
                icon_rect.midleft = (row_rect.x + 28, row_rect.centery)
                screen.blit(icon, icon_rect)
            text_x = row_rect.x + 90
            name = mon.get("name", "Mon")
            level = mon.get("level", 1)
            hp = mon.get("hp", 0)
            mx = mon.get("max_hp", hp)
            name_text = self._small.render(name, True, (255, 255, 255))
            level_text = self._small.render(f"Lv.{level}", True, (210, 230, 210))
            screen.blit(name_text, (text_x, row_rect.y + 6))
            screen.blit(level_text, (text_x, row_rect.y + 25))
            hp_text = self._small.render(f"{hp}/{mx}", True, (225, 255, 230))
            screen.blit(hp_text, (text_x, row_rect.bottom - 20))
        screen.set_clip(clip)

    def _toggle_select(self, mon: dict) -> None:
        # deselect if already in slots
        for i, m in enumerate(self.selection_slots):
            if m is mon:
                self.selection_slots[i] = None
                return
        # add to first empty slot
        for i in range(3):
            if self.selection_slots[i] is None:
                self.selection_slots[i] = mon
                return

    def _can_evolve(self) -> bool:
        filled = [m for m in self.selection_slots if m]
        if len(filled) != 3:
            return False
        names = {m.get("name", "") for m in filled}
        if len(names) != 1:
            return False
        base = next(iter(names))
        return base in EVOLUTION_CHAIN

    def _target_evo(self) -> str | None:
        if not self._can_evolve():
            return None
        base = self.selection_slots[0].get("name", "")
        return EVOLUTION_CHAIN.get(base)

    def _start_anim(self) -> None:
        target = self._target_evo()
        if not target:
            return
        self.anim_mon = self.selection_slots[0]
        self.anim_result = self._make_mon(target, self.anim_mon)
        self.anim_state = "anim_down"
        self.anim_timer = 0.0
        self.chamber_up_y = -self.chamber_up.get_height()
        # Stop other sounds and play steam3 for descent
        try:
            sound_manager.stop_all_sounds()
            sound_manager.play_sound("steam3.mp3", volume=min(1.0, GameSettings.AUDIO_VOLUME * 1.5))
        except Exception:
            pass

    def _update_anim(self, dt: float) -> None:
        if self.anim_state == "anim_down":
            self.anim_timer += dt
            t = min(1.0, self.anim_timer / self.anim_duration_down)
            start_y = -self.chamber_up.get_height()
            self.chamber_up_y = start_y + t * (self.chamber_up_target - start_y)
            if t >= 1.0:
                self.anim_state = "anim_vibrate"
                self.anim_timer = 0.0
                # during vibrate, overlay hidden until reveal
                self.overlay.hide()
                try:
                    sound_manager.stop_all_sounds()
                    sound_manager.play_sound("steam4.mp3", volume=min(1.0, GameSettings.AUDIO_VOLUME * 1.5))
                except Exception:
                    pass
        elif self.anim_state == "anim_vibrate":
            self.anim_timer += dt
            self.chamber_up_y = self.chamber_up_target
            self._spawn_sparks(dt)
            if self.anim_timer >= self.anim_duration_vibrate:
                self.anim_state = "anim_up"
                self.anim_timer = 0.0
                # swap to result when rising
                if self.anim_result:
                    self.anim_mon = self.anim_result
                try:
                    sound_manager.stop_all_sounds()
                    sound_manager.play_sound("steam3.mp3", volume=min(1.0, GameSettings.AUDIO_VOLUME * 1.5))
                except Exception:
                    pass
        elif self.anim_state == "anim_up":
            self.anim_timer += dt
            t = min(1.0, self.anim_timer / self.anim_duration_up)
            start_y = self.chamber_up_target
            end_y = -self.chamber_up.get_height()
            self.chamber_up_y = start_y + t * (end_y - start_y)
            self._spawn_smoke(dt)
            if t >= 1.0:
                self.anim_state = "done"
                self._apply_evolution()
                if self.anim_result:
                    self.overlay.show(self.anim_result.get("name", ""), self.anim_result.get("sprite_path"))
                    # Resume Loki theme once overlay is shown
                    try:
                        sound_manager.play_bgm("LOKI ENDING.mp3")
                    except Exception:
                        pass
                else:
                    scene_manager.change_scene("game")

    def _apply_evolution(self) -> None:
        target = self._target_evo()
        if not target:
            return
        bag = self.game_manager.bag
        # remove three instances of base name
        base = self.selection_slots[0].get("name", "")
        remaining = []
        removed = 0
        for mon in bag.monsters:
            if mon.get("name") == base and removed < 3:
                removed += 1
                continue
            remaining.append(mon)
        bag._monsters_data = remaining  # type: ignore[attr-defined]
        if self.anim_result:
            bag._monsters_data.append(self.anim_result)  # type: ignore[attr-defined]
        bag._active_index = min(bag._active_index, len(bag.monsters) - 1) if bag.monsters else 0  # type: ignore[attr-defined]
        # reset selections for next evolution
        self.selection_slots = [None, None, None]
        self.list_selection = 0
        self.scroll_offset = 0.0
        self.list_open = False

    def _make_mon(self, name: str, source: dict | None) -> dict:
        # Derive sprite index from SPRITE_NAME_MAP inverse
        idx = None
        for k, v in SPRITE_NAME_MAP.items():
            if v.lower() == name.lower():
                idx = k
                break
        sprite_path = f"menu_sprites/menusprite{idx}.png" if idx else source.get("sprite_path", "menu_sprites/menusprite1.png") if source else "menu_sprites/menusprite1.png"
        level = source.get("level", 10) if source else 10
        # Scale stats by 1.5x over the source for evolved forms
        factor = 1.5
        base_hp = source.get("max_hp", source.get("hp", 60)) if source else 60
        base_atk = float(source.get("attack", level * 0.025)) if source else level * 0.025
        base_def = float(source.get("defense", level * 0.015)) if source else level * 0.015
        max_hp = int(max(1, base_hp * factor))
        hp = max_hp
        attack = max(0.01, base_atk * factor)
        defense = max(0.01, base_def * factor)
        return {
            "name": name,
            "level": level,
            "hp": hp,
            "max_hp": max_hp,
            "sprite_path": sprite_path,
            "attack": attack,
            "defense": defense,
        }

    def _get_idle_frame(self, menu_path: str, size: tuple[int, int]) -> pg.Surface | None:
        digits = "".join(ch for ch in menu_path if ch.isdigit())
        if not digits:
            return self._safe_image(menu_path, size)
        try:
            idx = int(digits)
        except ValueError:
            return self._safe_image(menu_path, size)
        sheet_path = f"sprites/sprite{idx}_idle.png"
        try:
            sheet = resource_manager.get_image(sheet_path)
        except Exception:
            return self._safe_image(menu_path, size)
        frame_w = sheet.get_width() // 4
        frame_h = sheet.get_height()
        frame = sheet.subsurface(pg.Rect(0, 0, frame_w, frame_h)).copy()
        return pg.transform.smoothscale(frame, size)

    def _safe_image(self, path: str, size: tuple[int, int], fill=(80, 80, 80)) -> pg.Surface:
        try:
            return pg.transform.smoothscale(resource_manager.get_image(path), size)
        except Exception:
            surf = pg.Surface(size, pg.SRCALPHA)
            surf.fill(fill)
            return surf

    def _evolve_button_rect(self) -> pg.Rect:
        slot_w = self.slot_frame.get_width()
        slot_h = self.slot_frame.get_height()
        slot_y = GameSettings.SCREEN_HEIGHT - slot_h - 40
        slot_x0 = GameSettings.SCREEN_WIDTH - (slot_w + 40) * 3 - 40
        btn_rect = self.button.get_rect()
        btn_rect.topleft = (slot_x0, slot_y - 120)
        return btn_rect

    def _choose_button_rect(self) -> pg.Rect:
        slot_w = self.slot_frame.get_width()
        slot_h = self.slot_frame.get_height()
        slot_y = GameSettings.SCREEN_HEIGHT - slot_h - 40
        slot_x0 = GameSettings.SCREEN_WIDTH - (slot_w + 40) * 3 - 40
        rect = self.button.get_rect()
        rect.topleft = (slot_x0 + rect.width + 20, slot_y - 120)
        return rect

    # Particle helpers
    def _spawn_sparks(self, dt: float) -> None:
        if not self.spark_images:
            return
        self.spark_timer += dt
        center_x = 120 + self.chamber_up.get_width() // 2
        base_y = self.chamber_up_target + self.chamber_up.get_height() - 10
        while self.spark_timer >= self.spark_interval:
            self.spark_timer -= self.spark_interval
            pos = [center_x + random.randint(-self.chamber_up.get_width() // 2, self.chamber_up.get_width() // 2),
                   base_y + random.randint(-5, 15)]
            self.spark_positions.append({"pos": pos, "life": 0.35, "max": 0.35, "img": random.choice(self.spark_images)})

    def _spawn_smoke(self, dt: float) -> None:
        if not self.smoke_particle:
            return
        self.smoke_timer += dt
        center_x = 120 + self.chamber_down.get_width() // 2
        # emit from just above the chamber down so smoke fans out
        # bias closer to the bottom chamber
        bottom_y = GameSettings.SCREEN_HEIGHT - self.chamber_down.get_height() - 40
        top_y = self.chamber_up_y + self.chamber_up.get_height()
        base_y = bottom_y + (top_y - bottom_y) * 0.25
        while self.smoke_timer >= self.smoke_interval:
            self.smoke_timer -= self.smoke_interval
            pos = [center_x + random.randint(-120, 120), base_y + random.randint(-16, 22)]
            drift = random.uniform(-14, 14)
            self.smoke_positions.append({"pos": pos, "vx": drift, "life": 0.6, "max": 0.6})

    def _draw_particles(self, screen: pg.Surface, particles: list[dict]) -> None:
        remove = []
        # Decay particles with a small fixed timestep so they fade consistently
        decay = 0.016
        for i, p in enumerate(particles):
            p["life"] -= decay
            if p["life"] <= 0:
                remove.append(i)
                continue
            alpha = max(0, min(255, int(255 * (p["life"] / p["max"]))))
            if particles is self.spark_positions:
                surf_src = p.get("img")
            else:
                surf_src = self.smoke_particle
                # drift smoke sideways
                if "vx" in p:
                    p["pos"][0] += p["vx"] * decay * 60
            if not surf_src:
                continue
            surf = surf_src.copy()
            surf.set_alpha(alpha)
            rect = surf.get_rect(center=p["pos"])
            screen.blit(surf, rect)
        for idx in reversed(remove):
            particles.pop(idx)
