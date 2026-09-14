from __future__ import annotations

import hashlib
import tempfile
import threading
import unittest
from pathlib import Path

from stereo_assistant.config import CloudTTSConfig, TTSConfig
from stereo_assistant.tts import AudioSynthesizer, TTSEngine


class AudioSynthesizerTests(unittest.TestCase):
    def test_empty_credentials_do_not_enable_cloud_clients(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            synthesizer = AudioSynthesizer(CloudTTSConfig(), Path(directory))
            self.assertEqual(synthesizer.available_providers, ())
            self.assertIsNone(synthesizer.synthesize("测试"))

    def test_existing_cache_is_found_without_cloud_dependencies(self) -> None:
        text = "前方行人，约1米"
        digest = hashlib.md5(text.encode("utf-8")).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            cached = Path(directory) / f"baidu_{digest}.mp3"
            cached.write_bytes(b"audio")
            synthesizer = AudioSynthesizer(CloudTTSConfig(), Path(directory))
            self.assertEqual(synthesizer.cached_path(text), cached)

    def test_warmup_generates_complete_phrases_in_background(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            synthesizer = FakeSynthesizer(Path(directory))
            engine = TTSEngine(
                synthesizer,
                TTSConfig(
                    warmup_enabled=True,
                    warmup_delay_seconds=0,
                    warmup_phrases=("前方行人，约1米", "前方汽车，约2米"),
                ),
            )
            try:
                self.assertTrue(engine.wait_until_warm(timeout=1.0))
                self.assertEqual(
                    synthesizer.generated,
                    ["前方行人，约1米", "前方汽车，约2米"],
                )
            finally:
                engine.close()


class FakeSynthesizer:
    available_providers = ()

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir
        self.generated = []
        self._lock = threading.Lock()

    def cached_path(self, text: str) -> Path | None:
        path = self.cache_dir / f"{text}.mp3"
        return path if path.exists() else None

    def synthesize(self, text: str) -> Path:
        with self._lock:
            self.generated.append(text)
            path = self.cache_dir / f"{text}.mp3"
            path.write_bytes(b"audio")
            return path


if __name__ == "__main__":
    unittest.main()
