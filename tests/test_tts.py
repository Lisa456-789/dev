from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from stereo_assistant.config import CloudTTSConfig
from stereo_assistant.tts import AudioSynthesizer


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


if __name__ == "__main__":
    unittest.main()
