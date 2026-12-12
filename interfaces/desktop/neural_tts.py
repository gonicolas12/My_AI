#!/usr/bin/env python3
"""
Cross-Platform Zero-VRAM Neural TTS Engine (My AI)
===================================================
A clean, branding-free adaptation of a zero-copy `/dev/shm` WAV ring buffer and
a CPU-only Kokoro-82M TTS architecture:

  - ShmWavArena: atomic, bounded WAV ring files on Linux `/dev/shm` (or tempdir
    fallback) so audio never touches disk VFS page caches.
  - NeuralTTSEngine: backends "auto" / "kokoro_http" / "kokoro_local" / "pyttsx3",
    strictly CPU-only (0 MB VRAM), lazy optional imports, stealth-headless safe.
  - play_wav: sounddevice+soundfile, else aplay/paplay (Linux), afplay (macOS),
    winsound (Windows); returns False under MY_AI_STEALTH=1 / MY_AI_HEADLESS=1.
"""

from __future__ import annotations

import base64
import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import List, Optional

DEFAULT_ARENA_DIR = os.environ.get("MY_AI_SHM_AUDIO_DIR", "/dev/shm/my_ai_audio")


def _default_arena_dir() -> str:
    """Pick a writable arena dir: /dev/shm if available, else tempdir."""
    try:
        if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK):
            st = os.statvfs("/dev/shm")
            if (st.f_bavail * st.f_frsize) >= (16 * 1024 * 1024):
                return DEFAULT_ARENA_DIR
    except Exception:
        pass
    return os.path.join(tempfile.gettempdir(), "my_ai_audio")


class ShmWavArena:
    """Atomic, bounded WAV ring buffer (zero-disk-I/O where possible)."""

    def __init__(self, arena_dir: Optional[str] = None, max_files: int = 32):
        self.arena_dir = arena_dir or _default_arena_dir()
        self.max_files = max(1, int(max_files))
        self._tracked: List[str] = []

    def _ensure_dir(self) -> Optional[str]:
        d = self.arena_dir
        try:
            if not os.path.isdir(d):
                old_umask = os.umask(0)
                try:
                    os.makedirs(d, mode=0o1777, exist_ok=True)
                finally:
                    os.umask(old_umask)
            if not os.access(d, os.W_OK | os.R_OK):
                return None
            return d
        except Exception:
            return None

    def _prune(self) -> int:
        d = self._ensure_dir()
        if not d:
            return 0
        removed = 0
        try:
            entries = []
            for fn in os.listdir(d):
                fp = os.path.join(d, fn)
                if not fn.endswith(".wav"):
                    continue
                try:
                    st = os.stat(fp)
                    entries.append((st.st_mtime, fp))
                except OSError:
                    continue
            if len(entries) > self.max_files:
                entries.sort(key=lambda t: t[0])
                for _, fp in entries[: len(entries) - self.max_files]:
                    try:
                        os.unlink(fp)
                        removed += 1
                    except OSError:
                        pass
        except Exception:
            pass
        return removed

    def write_wav(self, pcm_bytes: bytes, prefix: str = "tts") -> str:
        """Write raw WAV bytes atomically into the arena; return path."""
        d = self._ensure_dir()
        if not d or not pcm_bytes:
            return ""
        clean_prefix = prefix if prefix.isalnum() else "tts"
        key = f"{clean_prefix}_{int(time.time() * 1000)}_{os.getpid()}.wav"
        final_path = os.path.join(d, key)
        tmp_path = f"{final_path}.tmp"
        old_umask = os.umask(0)
        try:
            fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o666)
            try:
                os.write(fd, pcm_bytes)
            finally:
                os.close(fd)
            try:
                os.chmod(tmp_path, 0o666)
            except OSError:
                pass
            os.replace(tmp_path, final_path)
            self._tracked.append(final_path)
            self._prune()
            return final_path
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except OSError:
                pass
            return ""
        finally:
            os.umask(old_umask)

    def write_pcm16_wav(self, samples: List[float], sample_rate: int = 24000, prefix: str = "tts") -> str:
        """Pure stdlib wave + struct WAV writer (no numpy required)."""
        import struct
        import wave

        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(int(sample_rate))
            frames = bytearray()
            for s in samples:
                v = max(-1.0, min(1.0, float(s)))
                frames.extend(struct.pack("<h", int(v * 32767)))
            w.writeframes(bytes(frames))
        return self.write_wav(buf.getvalue(), prefix=prefix)

    def cleanup(self) -> int:
        """Remove tracked/arena wav files; return removed count."""
        d = self._ensure_dir()
        removed = 0
        if not d:
            return 0
        try:
            for fp in list(self._tracked):
                try:
                    if os.path.isfile(fp):
                        os.unlink(fp)
                        removed += 1
                except OSError:
                    pass
            self._tracked = []
            for fn in os.listdir(d):
                if fn.endswith(".wav"):
                    try:
                        os.unlink(os.path.join(d, fn))
                        removed += 1
                    except OSError:
                        pass
        except Exception:
            pass
        return removed


# Language -> Kokoro lang_code + default voice mapping
LANG_MAP = {
    "en": ("a", "af_heart"),
    "fr": ("f", "ff_heart"),
    "es": ("e", "ef_heart"),
    "it": ("i", "if_heart"),
    "pt": ("p", "pf_heart"),
    "ja": ("j", "jf_heart"),
    "zh": ("z", "zf_heart"),
}


class NeuralTTSEngine:
    """CPU-only Neural TTS engine (Kokoro HTTP/local, pyttsx3 fallback)."""

    def __init__(
        self,
        backend: str = "pyttsx3",
        kokoro_url: str = "",
        voice: str = "af_heart",
        speed: float = 1.0,
        arena: Optional[ShmWavArena] = None,
        timeout: float = 30.0,
    ):
        self.backend = (backend or "pyttsx3").strip().lower()
        self.kokoro_url = (kokoro_url or "").strip()
        self.voice = voice or "af_heart"
        self.speed = float(speed or 1.0)
        self.arena = arena or ShmWavArena()
        self.timeout = float(timeout or 30.0)
        self._proc: Optional[subprocess.Popen] = None

    # ---------------- config helper ----------------
    @classmethod
    def from_config(cls) -> "NeuralTTSEngine":
        backend, url, voice, speed = "pyttsx3", "", "af_heart", 1.0
        try:
            from core.config import get_config
            c = get_config()
            if c is not None and hasattr(c, "get"):
                # Works for both Config.get("voice.tts_backend") and plain dict
                if "voice" in getattr(c, "config_data", {}) or callable(getattr(c, "get_section", None)):
                    backend = str(c.get("voice.tts_backend", backend) or backend)
                    url = str(c.get("voice.kokoro_url", url) or url)
                    voice = str(c.get("voice.kokoro_voice", voice) or voice)
                    speed = float(c.get("voice.kokoro_speed", speed) or speed)
                elif isinstance(c, dict):
                    vcfg = c.get("voice", {}) or {}
                    backend = str(vcfg.get("tts_backend", backend) or backend)
                    url = str(vcfg.get("kokoro_url", url) or url)
                    voice = str(vcfg.get("kokoro_voice", voice) or voice)
                    speed = float(vcfg.get("kokoro_speed", speed) or speed)
        except Exception:
            pass
        return cls(backend=backend, kokoro_url=url, voice=voice, speed=speed)

    # ---------------- synthesis ----------------
    def synthesize_to_wav(
        self,
        text: str,
        lang: Optional[str] = None,
        voice: Optional[str] = None,
    ) -> Optional[str]:
        text = str(text or "").strip()[:3000]
        if not text:
            return None
        lang_code, default_voice = LANG_MAP.get((lang or "en").strip().lower(), ("a", "af_heart"))
        v = voice or self.voice or default_voice
        if self.backend == "pyttsx3":
            return None  # caller uses pyttsx3 directly
        if self.backend in ("kokoro_http", "auto") and self.kokoro_url:
            try:
                import requests
                resp = requests.post(
                    f"{self.kokoro_url.rstrip('/')}/api/tts",
                    json={"text": text, "voice": v, "lang": lang or "en", "speed": self.speed},
                    timeout=self.timeout,
                )
                if resp.status_code == 200:
                    data = resp.content
                    if data.startswith(b"RIFF"):
                        path = self.arena.write_wav(data, prefix="tts")
                        return path or None
                    try:
                        payload = resp.json()
                        b64 = payload.get("audio") or payload.get("wav") or payload.get("data")
                        if b64:
                            raw = base64.b64decode(b64)
                            path = self.arena.write_wav(raw, prefix="tts")
                            return path or None
                    except Exception:
                        pass
            except Exception:
                if self.backend == "kokoro_http":
                    return None
        if self.backend in ("kokoro_local", "auto"):
            try:
                from kokoro import KPipeline  # lazy optional import
                p = KPipeline(lang_code=lang_code, device="cpu", repo_id="hexgrad/Kokoro-82M")
                samples: List[float] = []
                sr = 24000
                for item in p(text, voice=v):
                    try:
                        arr = item[0] if isinstance(item, (tuple, list)) else item
                        try:
                            import numpy as np
                            arr = np.asarray(arr)
                        except Exception:
                            pass
                        samples.extend([float(x) for x in arr])
                        sr = getattr(item, "sample_rate", sr) if hasattr(item, "sample_rate") else sr
                    except Exception:
                        continue
                if samples:
                    path = self.arena.write_pcm16_wav(samples, sample_rate=sr, prefix="tts")
                    return path or None
            except Exception:
                return None
        return None

    def play_wav(self, wav_path: str) -> bool:
        """Play a WAV file unless stealth/headless mode is active."""
        if os.environ.get("MY_AI_STEALTH") == "1" or os.environ.get("MY_AI_HEADLESS") == "1":
            return False
        if not wav_path or not os.path.isfile(wav_path):
            return False
        try:
            import sounddevice as sd
            import soundfile as sf
            data, sr = sf.read(wav_path, dtype="float32")
            sd.play(data, sr)
            sd.wait()
            return True
        except Exception:
            pass
        if sys.platform.startswith("linux"):
            for player in ("paplay", "aplay"):
                try:
                    self._proc = subprocess.Popen(
                        [player, wav_path],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    rc = self._proc.wait(timeout=self.timeout)
                    self._proc = None
                    if rc == 0:
                        return True
                except Exception:
                    self._proc = None
        elif sys.platform == "darwin":
            try:
                self._proc = subprocess.Popen(
                    ["afplay", wav_path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                rc = self._proc.wait(timeout=self.timeout)
                self._proc = None
                return rc == 0
            except Exception:
                self._proc = None
        elif sys.platform == "win32":
            try:
                import winsound
                winsound.PlaySound(wav_path, winsound.SND_FILENAME)
                return True
            except Exception:
                pass
        return False

    def stop(self) -> None:
        """Stop any active playback subprocess."""
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self._proc = None
