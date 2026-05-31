"""
TTS 语音播报引擎 —— 百度 → 阿里云 → 本地 pyttsx3 三级故障转移。
支持优先级队列与紧急打断（P0 立即打断当前播报）。
"""

import hashlib
import os
import queue
import subprocess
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
        self._local_engine = None
        self._queue = queue.PriorityQueue()
        self._seq = 0
        self._running = True
        self._cache_index = self._scan_cache()
        self._generating = set()          # 正在异步生成的文本，避免重复

        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

        print(f"[TTS] 百度={'OK'} 阿里={'OK' if NLS_AVAILABLE else '无SDK'} "
              f"本地={'OK' if PYTTSX3_AVAILABLE else '无'} 播放={'pygame' if PYGAME_AVAILABLE else '备选'} "
              f"缓存={len(self._cache_index)}条")

    # ------------------------------------------------------------------
    def _scan_cache(self):
        """扫描已有缓存，建立索引。"""
        idx = set()
        if not os.path.exists(TTS_CACHE_DIR):
            return idx
        for name in os.listdir(TTS_CACHE_DIR):
            if name.endswith(".mp3") or name.endswith(".wav"):
                idx.add(name)
        return idx

    # ------------------------------------------------------------------
    def speak(self, text, priority=2):
        """
        提交播报任务。
        priority: 0=紧急(打断当前), 1=高, 2=普通
        """
        if not text:
            return
        self._seq += 1
        self._queue.put((priority, self._seq, text))

    # ------------------------------------------------------------------
    def _worker_loop(self):
        """后台线程：从优先级队列取任务并播报。
        缓存未命中时，启动独立线程异步生成，本线程不阻塞。"""
        while self._running:
            try:
                priority, _, text = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue

            # P0 紧急：立即停止当前播放
            if priority == 0 and PYGAME_AVAILABLE:
                try:
                    if pygame.mixer.music.get_busy():
                        pygame.mixer.music.stop()
                        time.sleep(0.05)
                except Exception:
                    pass

            # 1) 尝试播放缓存（零延迟路径）
            if self._try_play_cached(text):
                self._queue.task_done()
                continue

            # 2) 缓存未命中：异步生成，worker 不阻塞
            if text not in self._generating:
                self._generating.add(text)
                threading.Thread(
                    target=self._generate_async,
                    args=(priority, text),
                    daemon=True,
                ).start()

            self._queue.task_done()

    # ------------------------------------------------------------------
    def _try_play_cached(self, text):
        """尝试从缓存播放。命中并播放成功返回 True，否则 False。"""
        for prefix, ext in [("baidu", ".mp3"), ("ali", ".wav")]:
            cache_name = f"{prefix}_{hashlib.md5(text.encode()).hexdigest()}{ext}"
            if cache_name in self._cache_index:
                cache_path = os.path.join(TTS_CACHE_DIR, cache_name)
                if self._play(cache_path):
                    return True
        return False

    # ------------------------------------------------------------------
    def _generate_async(self, priority, text):
        """后台线程：生成音频，完成后重新入队等待播放。"""
        try:
            if self._generate_one(text):
                self._seq += 1
                self._queue.put((priority, self._seq, text))
        finally:
            self._generating.discard(text)

    # ------------------------------------------------------------------
    def _generate_one(self, text):
        """仅生成音频文件，不播放。成功返回 True。"""
        try:
            cache = self._cache_path(text, "baidu") + ".mp3"
            result = baidu_client.synthesis(text, "zh", 1,
                {"vol": 5, "per": 0, "spd": 5, "pit": 5})
            if not isinstance(result, dict):
                with open(cache, "wb") as f:
                    f.write(result)
                self._cache_index.add(os.path.basename(cache))
                return True
        except Exception as e:
            print(f"[百度TTS-生成] 失败: {e}")

        if NLS_AVAILABLE:
            try:
                cache = self._cache_path(text, "ali") + ".wav"
                token = _getToken(ALI_ACCESS_KEY_ID, ALI_ACCESS_KEY_SECRET)
                audio = bytearray()

                def on_data(data, *args):
                    nonlocal audio
                    audio += data

                s = NlsSpeechSynthesizer(
                    token=token, appkey=ALI_APP_KEY,
                    on_data=on_data,
                    on_completed=lambda msg, *args: None,
                    on_error=lambda msg, *args: print(f"[阿里TTS-生成] 错误: {msg}"),
                    on_close=lambda *args: None,
                )
                s.start(text=text, voice="zhitian_emo", aformat="wav",
                        sample_rate=16000, volume=50, speech_rate=0,
                        pitch_rate=0, wait_complete=True)
                s.shutdown()

                if audio:
                    with open(cache, "wb") as f:
                        f.write(audio)
                    self._cache_index.add(os.path.basename(cache))
                    return True
            except Exception as e:
                print(f"[阿里TTS-生成] 失败: {e}")

        return False

    # ------------------------------------------------------------------
    def _cache_path(self, text, prefix):
        h = hashlib.md5(text.encode()).hexdigest()
        return os.path.join(TTS_CACHE_DIR, f"{prefix}_{h}")

    # ------------------------------------------------------------------
    def _try_baidu(self, text):
        try:
            cache = self._cache_path(text, "baidu") + ".mp3"
            if os.path.exists(cache):
                return self._play(cache)

            result = baidu_client.synthesis(text, "zh", 1,
                {"vol": 5, "per": 0, "spd": 5, "pit": 5})
            if not isinstance(result, dict):
                with open(cache, "wb") as f:
                    f.write(result)
                self._cache_index.add(os.path.basename(cache))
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
                self._cache_index.add(os.path.basename(cache))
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
        """播放音频文件，支持被 stop() 打断。"""
        if not os.path.exists(filepath):
            return False

        if PYGAME_AVAILABLE:
            try:
                pygame.mixer.music.load(filepath)
                pygame.mixer.music.play()
                while pygame.mixer.music.get_busy():
                    time.sleep(0.05)
                return True
            except Exception:
                pass

        # 备选播放器
        for player in ["ffplay", "aplay", "mpg123"]:
            try:
                subprocess.run([player, filepath],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                return True
            except Exception:
                continue
        return False

    # ------------------------------------------------------------------
    def close(self):
        self._running = False
        self._worker.join(timeout=1.0)
