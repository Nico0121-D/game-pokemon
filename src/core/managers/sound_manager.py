import pygame as pg
from src.utils import load_sound, GameSettings

class SoundManager:
    def __init__(self):
        pg.mixer.init()
        pg.mixer.set_num_channels(GameSettings.MAX_CHANNELS)
        self.current_bgm = None
        self.muted = GameSettings.MUTED
        
    def set_master_volume(self, volume: float) -> None:
        GameSettings.AUDIO_VOLUME = max(0.0, min(1.0, volume))
        if self.current_bgm and not self.muted:
            self.current_bgm.set_volume(GameSettings.AUDIO_VOLUME)
    
    def play_bgm(self, filepath: str):
        if self.current_bgm:
            self.current_bgm.stop()
        audio = load_sound(filepath)
        audio.set_volume(GameSettings.AUDIO_VOLUME if not self.muted else 0.0)
        audio.play(-1)
        self.current_bgm = audio
        if self.muted:
            self.pause_all()
        
    def pause_all(self):
        pg.mixer.pause()

    def resume_all(self):
        pg.mixer.unpause()
        if self.current_bgm and not self.muted:
            self.current_bgm.set_volume(GameSettings.AUDIO_VOLUME)

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        GameSettings.MUTED = muted
        if muted:
            self.pause_all()
            if self.current_bgm:
                self.current_bgm.set_volume(0.0)
        else:
            if self.current_bgm:
                self.current_bgm.set_volume(GameSettings.AUDIO_VOLUME)
            self.resume_all()
        
    def play_sound(self, filepath, volume=0.7):
        if self.muted:
            return
        sound = load_sound(filepath)
        sound.set_volume(volume)
        sound.play()

    def stop_all_sounds(self):
        pg.mixer.stop()
        self.current_bgm = None
