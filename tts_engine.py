"""
TTS 语音播报引擎 —— 百度 → 阿里云 → 本地 pyttsx3 三级故障转移。
从原 Sightguard 项目提取并精简。
"""

import hashlib
import os
import subprocess
import sys
import threading
import time

from aip import AipSpeech
from config import (BAIDU_APP_ID, BAIDU_API_KEY, BAIDU_SECRET_KEY,
                    ALI_ACCESS_KEY_ID, ALI_ACCESS_KEY_SECRET,
                    ALI_APP_KEY, TTS_CACHE_DIR)

# ---- 可选依赖 ----
NLS_AVAILABLE = False
try:
    from nls import NlsSpeechSynthesizer
    from nls.token import getToken as _getToken
    NLS_AVAILABLE = True
except ImportError:
    pass

PYGAME_AVAILABLE = False
try:
    import pygame
    pygame.mixer.init(frequency=22050, size=-16, channels=2, buffer=1024)
    PYGAME_AVAILABLE = True
except Exception:
    pass

PYTTSX3_AVAILABLE = False
try:
    import pyttsx3
    PYTTSX3_AVAILABLE = True
except ImportError:
    pass

# ---- 客户端 ----
baidu_client = AipSpeech(BAIDU_APP_ID, BAIDU_API_KEY, BAIDU_SECRET_KEY)


class TTSEngine:
    def __init__(self):
        os.makedirs(TTS_CACHE_DIR, exist_ok=True)
        self.is_speaking = False
        self._local_engine = None
        print(f"[TTS] 百度={'OK'} 阿里={'OK' if NLS_AVAILABLE else '无SDK'} "
              f"本地={'OK' if PYTTSX3_AVAILABLE else '无'} 播放={'pygame' if PYGAME_AVAILABLE else '备选'}")

    # ------------------------------------------------------------------
    def speak(self, text):
        """异步播报，故障转移：百度 → 阿里 → 本地"""
        if not text or self.is_speaking:
            return

        def _run():
            self.is_speaking = True
            try:
                if self._try_baidu(text):
                    return
                if self._try_ali(text):
                    return
                if self._try_local(text):
                    return
                print(f"[TTS] 全部播报方式均失败")
            finally:
                self.is_speaking = False

        threading.Thread(target=_run, daemon=True).start()

    # ------------------------------------------------------------------
    def _cache_path(self, text, prefix):
        h = hashlib.md5(text.encode()).hexdigest()
        return os.path.join(TTS_CACHE_DIR, f"{prefix}_{h}")

    # ------------------------------------------------------------------
    def _try_baidu(self, text):
        try:
            cache = self._cache_path(text, "baidu") + ".mp3"
            if os.path.exists(cache):
                print(f"[百度TTS] 缓存命中")
                return self._play(cache)

            result = baidu_client.synthesis(text, "zh", 1,
                {"vol": 5, "per": 0, "spd": 5, "pit": 5})
            if not isinstance(result, dict):
                with open(cache, "wb") as f:
                    f.write(result)
                return self._play(cache)
            return False
        except Exception as e:
            print(f"[百度TTS] 失败: {e}")
            return False

    # ------------------------------------------------------------------
    def _try_ali(self, text):
        if not NLS_AVAILABLE:
            return False
        try:
            cache = self._cache_path(text, "ali") + ".wav"
            if os.path.exists(cache):
                print(f"[阿里TTS] 缓存命中")
                return self._play(cache)

            token = _getToken(ALI_ACCESS_KEY_ID, ALI_ACCESS_KEY_SECRET)
            audio = bytearray()

            def on_data(data, *args):
                nonlocal audio
                audio += data

            s = NlsSpeechSynthesizer(
                token=token, appkey=ALI_APP_KEY,
                on_data=on_data,
                on_completed=lambda msg, *args: None,
                on_error=lambda msg, *args: print(f"[阿里TTS] 错误: {msg}"),
                on_close=lambda *args: None,
            )
            s.start(text=text, voice="zhitian_emo", aformat="wav",
                    sample_rate=16000, volume=50, speech_rate=0,
                    pitch_rate=0, wait_complete=True)
            s.shutdown()

            if audio:
                with open(cache, "wb") as f:
                    f.write(audio)
                return self._play(cache)
            return False
        except Exception as e:
            print(f"[阿里TTS] 失败: {e}")
            return False

    # ------------------------------------------------------------------
    def _try_local(self, text):
        if not PYTTSX3_AVAILABLE:
            return False
        try:
            if self._local_engine is None:
                self._local_engine = pyttsx3.init()
            print(f"[本地TTS] {text[:30]}...")
            self._local_engine.say(text)
            self._local_engine.runAndWait()
            return True
        except Exception as e:
            print(f"[本地TTS] 失败: {e}")
            return False

    # ------------------------------------------------------------------
    def _play(self, filepath):
        """播放音频文件"""
        if not os.path.exists(filepath):
            return False

        if PYGAME_AVAILABLE:
            try:
                if pygame.mixer.music.get_busy():
                    pygame.mixer.music.stop()
                pygame.mixer.music.load(filepath)
                pygame.mixer.music.play()
                while pygame.mixer.music.get_busy():
                    time.sleep(0.05)
                return True
            except Exception:
                pass

        # 备选
        for player in ["ffplay", "aplay", "mpg123"]:
            try:
                subprocess.run([player, filepath],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                return True
            except Exception:
                continue
        return False
