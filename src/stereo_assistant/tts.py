"""Priority speech playback with cloud synthesis and local fallback."""

from __future__ import annotations

import hashlib
import itertools
import logging
import os
import queue
import shutil
import subprocess
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from .config import CloudTTSConfig, TTSConfig


LOGGER = logging.getLogger(__name__)


class AudioSynthesizer:
    """Generate and cache speech files without owning audio playback."""

    def __init__(self, config: CloudTTSConfig, cache_dir: Path) -> None:
        self._config = config
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._baidu_client = None
        self._baidu_lock = threading.Lock()
        self._ali_token = None
        self._ali_token_expires_at = 0.0
        self._ali_lock = threading.Lock()
        self._text_locks: dict[str, threading.Lock] = {}
        self._text_locks_guard = threading.Lock()

    def cached_path(self, text: str) -> Path | None:
        digest = hashlib.md5(text.encode("utf-8")).hexdigest()
        for prefix, extension in (("baidu", ".mp3"), ("ali", ".wav")):
            path = self.cache_dir / f"{prefix}_{digest}{extension}"
            if path.is_file() and path.stat().st_size > 0:
                return path
        return None

    def synthesize(self, text: str) -> Path | None:
        cached = self.cached_path(text)
        if cached is not None:
            return cached
        with self._text_locks_guard:
            text_lock = self._text_locks.setdefault(text, threading.Lock())
        with text_lock:
            cached = self.cached_path(text)
            if cached is not None:
                return cached
            return self._synthesize_baidu(text) or self._synthesize_ali(text)

    @property
    def available_providers(self) -> tuple[str, ...]:
        providers: list[str] = []
        if all(
            (
                self._config.baidu_app_id,
                self._config.baidu_api_key,
                self._config.baidu_secret_key,
            )
        ):
            providers.append("百度")
        if all(
            (
                self._config.ali_access_key_id,
                self._config.ali_access_key_secret,
                self._config.ali_app_key,
            )
        ):
            providers.append("阿里云")
        return tuple(providers)

    def _synthesize_baidu(self, text: str) -> Path | None:
        if "百度" not in self.available_providers:
            return None
        try:
            if self._baidu_client is None:
                from aip import AipSpeech

                with self._baidu_lock:
                    if self._baidu_client is None:
                        self._baidu_client = AipSpeech(
                            self._config.baidu_app_id,
                            self._config.baidu_api_key,
                            self._config.baidu_secret_key,
                        )
            result = self._baidu_client.synthesis(
                text,
                "zh",
                1,
                {"vol": 5, "per": 0, "spd": 5, "pit": 5},
            )
            if isinstance(result, dict):
                LOGGER.warning("百度 TTS 返回错误：%s", result)
                return None
            return self._write_cache(text, "baidu", ".mp3", result)
        except Exception:
            LOGGER.warning("百度 TTS 生成失败", exc_info=True)
            return None

    def _synthesize_ali(self, text: str) -> Path | None:
        if "阿里云" not in self.available_providers:
            return None
        try:
            from nls import NlsSpeechSynthesizer
            from nls.token import getToken

            with self._ali_lock:
                now = time.monotonic()
                if self._ali_token is None or now >= self._ali_token_expires_at:
                    self._ali_token = getToken(
                        self._config.ali_access_key_id,
                        self._config.ali_access_key_secret,
                    )
                    self._ali_token_expires_at = now + 3500
                token = self._ali_token
            audio = bytearray()

            def on_data(data, *_args):
                audio.extend(data)

            synthesizer = NlsSpeechSynthesizer(
                token=token,
                appkey=self._config.ali_app_key,
                on_data=on_data,
                on_completed=lambda *_args: None,
                on_error=lambda message, *_args: LOGGER.warning(
                    "阿里云 TTS 返回错误：%s", message
                ),
                on_close=lambda *_args: None,
            )
            synthesizer.start(
                text=text,
                voice="zhitian_emo",
                aformat="wav",
                sample_rate=16000,
                volume=50,
                speech_rate=0,
                pitch_rate=0,
                wait_complete=True,
            )
            synthesizer.shutdown()
            if audio:
                return self._write_cache(text, "ali", ".wav", bytes(audio))
        except Exception:
            LOGGER.warning("阿里云 TTS 生成失败", exc_info=True)
        return None

    def _write_cache(
        self, text: str, prefix: str, extension: str, content: bytes
    ) -> Path:
        digest = hashlib.md5(text.encode("utf-8")).hexdigest()
        destination = self.cache_dir / f"{prefix}_{digest}{extension}"
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        temporary.write_bytes(content)
        os.replace(temporary, destination)
        return destination


class TTSEngine:
    """Play cached speech by priority while generating misses in the background."""

    def __init__(self, synthesizer: AudioSynthesizer, config: TTSConfig) -> None:
        self._synthesizer = synthesizer
        self._config = config
        self._queue: queue.PriorityQueue[tuple[int, int, str, bool]] = (
            queue.PriorityQueue()
        )
        self._sequence = itertools.count()
        self._running = threading.Event()
        self._running.set()
        self._pending: set[str] = set()
        self._pending_lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tts-gen")
        self._playback_lock = threading.Lock()
        self._interrupt_generation = 0
        self._process: subprocess.Popen | None = None
        self._local_engine = None
        self._pygame = self._initialize_pygame()
        self._worker = threading.Thread(
            target=self._worker_loop,
            name="tts-playback",
            daemon=True,
        )
        self._worker.start()
        self._warmup_done = threading.Event()
        self._warmup_thread: threading.Thread | None = None
        providers = "、".join(synthesizer.available_providers) or "无云端服务"
        LOGGER.info("TTS 已启动：%s；缓存 %d 条", providers, self._cache_count())
        if config.warmup_enabled and config.warmup_phrases:
            self._warmup_thread = threading.Thread(
                target=self._warmup_loop,
                name="tts-warmup",
                daemon=True,
            )
            self._warmup_thread.start()
        else:
            self._warmup_done.set()

    def speak(self, text: str, priority: int = 2) -> None:
        if not text or not self._running.is_set():
            return
        if priority == 0:
            self._interrupt_playback()
        self._queue.put((priority, next(self._sequence), text, False))

    def _worker_loop(self) -> None:
        while self._running.is_set():
            try:
                priority, _, text, local_only = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                if local_only:
                    self._speak_local(text)
                    continue
                cached = self._synthesizer.cached_path(text)
                if cached is not None:
                    self._play_file(cached)
                else:
                    self._schedule_generation(priority, text)
            finally:
                self._queue.task_done()

    def _schedule_generation(self, priority: int, text: str) -> None:
        with self._pending_lock:
            if text in self._pending:
                return
            self._pending.add(text)
        future = self._executor.submit(self._synthesizer.synthesize, text)
        future.add_done_callback(
            lambda result: self._generation_finished(priority, text, result)
        )

    def _generation_finished(
        self, priority: int, text: str, future: Future[Path | None]
    ) -> None:
        with self._pending_lock:
            self._pending.discard(text)
        if not self._running.is_set():
            return
        try:
            path = future.result()
        except Exception:
            LOGGER.exception("TTS 后台生成失败")
            path = None
        if priority == 0:
            self._interrupt_playback()
        self._queue.put((priority, next(self._sequence), text, path is None))

    def _warmup_loop(self) -> None:
        started = time.monotonic()
        generated = 0
        LOGGER.info("TTS 后台预热开始：%d 条高频完整播报", len(self._config.warmup_phrases))
        try:
            for phrase in self._config.warmup_phrases:
                if not self._running.is_set():
                    break
                if self._synthesizer.cached_path(phrase) is not None:
                    continue
                try:
                    future = self._executor.submit(self._synthesizer.synthesize, phrase)
                    if future.result() is not None:
                        generated += 1
                except RuntimeError:
                    break
                except Exception:
                    LOGGER.warning("TTS 预热失败：%s", phrase, exc_info=True)
                if self._config.warmup_delay_seconds:
                    time.sleep(self._config.warmup_delay_seconds)
        finally:
            self._warmup_done.set()
            LOGGER.info(
                "TTS 后台预热结束：新增 %d 条，耗时 %.1fs",
                generated,
                time.monotonic() - started,
            )

    def wait_until_warm(self, timeout: float | None = None) -> bool:
        """Wait for warmup completion; intended for health checks and tests."""
        return self._warmup_done.wait(timeout)

    def _play_file(self, path: Path) -> bool:
        with self._playback_lock:
            token = self._interrupt_generation

        if self._pygame is not None:
            try:
                self._pygame.mixer.music.load(str(path))
                self._pygame.mixer.music.play()
                while self._pygame.mixer.music.get_busy():
                    if self._was_interrupted(token):
                        self._pygame.mixer.music.stop()
                        return False
                    time.sleep(0.03)
                return True
            except Exception:
                LOGGER.debug("pygame 播放失败，尝试系统播放器", exc_info=True)

        player_commands = (
            ("ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"),
            ("aplay",),
            ("mpg123", "-q"),
        )
        for command in player_commands:
            executable = shutil.which(command[0])
            if executable is None:
                continue
            try:
                process = subprocess.Popen(
                    [executable, *command[1:], str(path)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                with self._playback_lock:
                    self._process = process
                while process.poll() is None:
                    if self._was_interrupted(token):
                        process.terminate()
                        return False
                    time.sleep(0.03)
                return process.returncode == 0
            except Exception:
                LOGGER.debug("系统播放器 %s 失败", command[0], exc_info=True)
            finally:
                with self._playback_lock:
                    self._process = None
        return False

    def _speak_local(self, text: str) -> bool:
        try:
            import pyttsx3

            if self._local_engine is None:
                self._local_engine = pyttsx3.init()
            self._local_engine.say(text)
            self._local_engine.runAndWait()
            return True
        except Exception:
            LOGGER.warning("本地 TTS 播报失败：%s", text, exc_info=True)
            return False

    def _interrupt_playback(self) -> None:
        with self._playback_lock:
            self._interrupt_generation += 1
            if self._pygame is not None:
                try:
                    self._pygame.mixer.music.stop()
                except Exception:
                    pass
            if self._process is not None and self._process.poll() is None:
                self._process.terminate()
            if self._local_engine is not None:
                try:
                    self._local_engine.stop()
                except Exception:
                    pass

    def _was_interrupted(self, token: int) -> bool:
        with self._playback_lock:
            return token != self._interrupt_generation

    @staticmethod
    def _initialize_pygame():
        try:
            import pygame

            pygame.mixer.init(frequency=22050, size=-16, channels=2, buffer=1024)
            return pygame
        except Exception:
            return None

    def _cache_count(self) -> int:
        return sum(1 for path in self._synthesizer.cache_dir.iterdir() if path.is_file())

    def close(self) -> None:
        if not self._running.is_set():
            return
        self._running.clear()
        self._interrupt_playback()
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._worker.join(timeout=1.0)
        if self._warmup_thread is not None:
            self._warmup_thread.join(timeout=1.0)
            self._warmup_thread = None

    def __enter__(self) -> "TTSEngine":
        return self

    def __exit__(self, *_args) -> None:
        self.close()
