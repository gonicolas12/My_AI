#!/usr/bin/env python3
"""Comprehensive pytest suite for versioned memory, PRIME window, remote Ollama failover, neural TTS, headless stealth mode, skill forge, and media sidecar.

No live network calls, no GPU usage, clean tmp_path isolation.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.gbrain_memory import GBrainMemory, classify_module
from core.knowledge_base_manager import KnowledgeBaseManager
from core.prime_window import CortexSlidingWindowCompressor, HybridSlidingWindowPrimeEngine
from core.skill_forge import SkillForge, run_skill_self_test, validate_skill_source
from core.skills import SkillLibrary
from interfaces.desktop import api_memory
from interfaces.desktop.neural_tts import NeuralTTSEngine, ShmWavArena
from models.image_generation import ImageGenConfig, ImageGenerator
from models.local_llm import LocalLLM, is_local_ollama_url, should_enable_thinking
from utils import desktop_notify


# ---------------------------------------------------------------------------
# 1. GBrainMemory + KnowledgeBaseManager + API Routes
# ---------------------------------------------------------------------------


class TestGBrainAndKnowledgeBase:
    def test_remember_lifecycle_and_history(self, tmp_path):
        mem = GBrainMemory(str(tmp_path / "gbrain.sqlite"))
        r1 = mem.remember("knowledge_hub", "Hardware", "gpu_vram", "16 GB")
        assert r1["status"] == "RECORDED"

        r2 = mem.remember("knowledge_hub", "Hardware", "gpu_vram", "16 GB")
        assert r2["status"] == "UNCHANGED"

        r3 = mem.remember("knowledge_hub", "Hardware", "gpu_vram", "24 GB", provenance="manual")
        assert r3["status"] == "UPDATED"
        assert "16 GB" in r3["previous"]

        hist = mem.history("gpu_vram")
        assert len(hist) == 1
        assert hist[0]["content"] == "16 GB"
        assert hist[0]["reason"] == "superseded"

    def test_forget_restore_links_and_context_pack(self, tmp_path):
        mem = GBrainMemory(str(tmp_path / "gbrain.sqlite"))
        a = mem.remember("knowledge_hub", "Hardware", "gpu_model", "RX 9060 XT 16GB", trust_tier="core")
        b = mem.remember("project_context", "Storage", "bulk_drive", "/data 2.7TB")

        assert mem.forget("bulk_drive")["count"] == 1
        assert mem.get_by_key("bulk_drive", active_only=True) is None
        assert mem.restore("bulk_drive")["status"] == "RESTORED"
        assert mem.get_by_key("bulk_drive", active_only=True)["content"] == "/data 2.7TB"

        link_res = mem.link_by_keys("gpu_model", "bulk_drive", relationship="stores_weights_on")
        assert link_res["status"] == "LINKED"
        nbrs = mem.neighbors(a["id"])
        assert len(nbrs) == 1
        assert nbrs[0]["id"] == b["id"]
        assert nbrs[0]["direction"] == "outgoing"

        recalled = mem.recall("bulk drive storage", limit=4)
        assert any(r["key"] == "bulk_drive" for r in recalled)

        pack = mem.context_pack("Where is bulk_drive storage?", token_budget=120)
        assert isinstance(pack, str)
        assert len(pack) <= 120 * 4 + 40
        assert "gpu_model" in pack or "bulk_drive" in pack

        stats = mem.stats()
        assert stats["active_count"] == 2
        assert stats["history_entries"] >= 2
        assert stats["links"] == 1
        assert classify_module("Fix pytest endpoint bug", "technical", "project_api") == "project_context"

    def test_kb_mirroring_and_memory_api_routes(self, tmp_path):
        kb = KnowledgeBaseManager(str(tmp_path / "facts.db"))
        fid = kb.add_fact("technical", "cache_dir", "/data/huggingface_cache", source="manual")
        assert kb.update_fact(fid, "/data/hf_cache") is True
        assert kb.delete_fact(fid) is True

        hist = kb.get_fact_history("cache_dir")
        assert len(hist) == 2
        assert hist[0]["reason"] == "superseded"
        assert hist[1]["reason"] == "forgotten"

        restored = kb.restore_fact("cache_dir")
        assert restored["status"] == "RESTORED"
        assert kb.get_fact("cache_dir")["value"] == "/data/hf_cache"

        kb.add_fact("technical", "model_dir", "/data/models", source="manual")
        assert kb.link_facts("cache_dir", "model_dir", "colocated_with")["status"] == "LINKED"
        assert kb.gbrain_stats()["links"] == 1
        assert "cache_dir" in kb.gbrain_context_pack("cache_dir")

        # FastAPI route integration
        api = FastAPI()
        fake_store = SimpleNamespace(knowledge_base=kb)
        fake_memory_svc = SimpleNamespace(_store=lambda: fake_store)
        fake_app = SimpleNamespace(memory=fake_memory_svc, notify=lambda *a, **k: None)
        api_memory.register(api, fake_app)
        client = TestClient(api)

        r_stats = client.get("/api/memory/gbrain/stats")
        assert r_stats.status_code == 200
        assert r_stats.json()["active_count"] >= 2

        r_hist = client.get("/api/memory/facts/cache_dir/history")
        assert r_hist.status_code == 200
        assert len(r_hist.json()["history"]) >= 2

        r_link = client.post(
            "/api/memory/links",
            json={"source_key": "cache_dir", "target_key": "model_dir", "relationship": "peers"},
        )
        assert r_link.status_code == 200
        assert r_link.json()["status"] == "LINKED"

        kb.delete_fact(kb.get_fact("model_dir")["id"])
        r_rest = client.post("/api/memory/facts/model_dir/restore")
        assert r_rest.status_code == 200
        assert r_rest.json()["status"] == "RESTORED"
        kb.close()


# ---------------------------------------------------------------------------
# 2. PRIME Sliding-Window Context Compressor
# ---------------------------------------------------------------------------


class TestPrimeSlidingWindow:
    def test_hybrid_engine_constant_state_and_step(self):
        eng = HybridSlidingWindowPrimeEngine(num_heads=4, head_dim=16, window_size=4)
        bytes_before = eng.prime_state_bytes
        for i in range(12):
            vec = [0.1 * ((i + d) % 5 + 1) for d in range(16)]
            out = eng.step(vec, vec, vec)
            assert len(out) == 16
        assert eng.prime_state_bytes == bytes_before
        assert eng.tokens_processed == 12

    def test_compress_context_and_messages(self):
        comp = CortexSlidingWindowCompressor(window_tokens=30, head_dim=32)
        chunks = [
            "Earlier we talked about weather and coffee preferences.",
            "Important database migration decision: use PostgreSQL 16 on port 5432 with WAL.",
            "Then we chatted about music playlists and podcasts.",
            "Current question context about lunch plans.",
        ]
        res = comp.compress_context("PostgreSQL port migration", chunks, max_evicted_keep=1)
        assert "PostgreSQL 16" in res["compressed_text"]
        assert res["compressed_tokens_est"] < res["original_tokens_est"]

        messages = [{"role": "system", "content": "You are a helpful assistant."}]
        for i in range(6):
            messages.append({"role": "user", "content": f"Turn {i}: filler discussion about topic {i} " * 4})
            messages.append({"role": "assistant", "content": f"Reply {i}: acknowledgment for topic {i} " * 4})
        messages[1]["content"] = "Critical constraint: deploy backend using Docker Compose and port 8090."

        mres = comp.compress_messages(
            "What port does Docker Compose use?",
            messages,
            keep_recent_turns=2,
            max_evicted_keep=2,
        )
        assert mres["evicted_count"] > 0
        assert mres["compressed_tokens_est"] < mres["original_tokens_est"]
        assert any("[PRIME Context Recall]" in m["content"] for m in mres["messages"] if m["role"] == "system")
        assert mres["messages"][-1]["content"] == messages[-1]["content"]


# ---------------------------------------------------------------------------
# 3. Split-Cluster Ollama Routing & Adaptive Thinking
# ---------------------------------------------------------------------------


class TestLocalLLMSplitAndThinking:
    def test_url_classification_and_adaptive_thinking(self):
        assert is_local_ollama_url("http://127.0.0.1:11434") is True
        assert is_local_ollama_url("http://localhost:11434/api/chat") is True
        assert is_local_ollama_url("http://192.168.1.50:11434") is False

        assert should_enable_thinking("Explain why this Python race condition happens") is True
        assert should_enable_thinking("Hey, good morning!") is False
        assert should_enable_thinking("Tell me a short story about a fox") is False

    def test_effective_num_ctx_failover_and_prime_hook(self):
        llm = LocalLLM.__new__(LocalLLM)
        llm.model = "qwen3.5:4b"
        llm.ollama_url = "http://127.0.0.1:11434/api/generate"
        llm.chat_url = "http://127.0.0.1:11434/api/chat"
        llm.gen_num_ctx = 32768
        llm.remote_url = "http://192.168.1.50:11434"
        llm.remote_num_ctx = 8192
        llm.keep_alive = -1
        llm.timeout = 5
        llm.prime_window_tokens = 20
        llm.prime_keep_recent_turns = 1
        llm.prime_max_evicted_keep = 1
        llm.prime_head_dim = 16
        llm.prime_decay = 0.995

        assert llm._effective_num_ctx("http://192.168.1.50:11434/api/chat") == 8192
        assert llm._effective_num_ctx("http://127.0.0.1:11434/api/chat") == 32768

        calls = []

        def fake_post(url, **kwargs):
            calls.append((url, kwargs["json"]["options"]["num_ctx"], kwargs["json"]["keep_alive"]))
            if "192.168.1.50" in url:
                raise requests.exceptions.ConnectionError("remote down")
            return SimpleNamespace(status_code=200, json=lambda: {"message": {"content": "ok"}})

        with patch.object(llm, "_post", side_effect=fake_post):
            resp = llm._post_with_failover(
                {"model": "qwen3.5:4b", "messages": [{"role": "user", "content": "hi"}],
                 "keep_alive": llm.keep_alive, "options": {"num_ctx": 32768}},
                timeout=5,
            )
        assert resp.status_code == 200
        assert calls[0][0].startswith("http://192.168.1.50:11434")
        assert calls[0][1] == 8192
        assert calls[1][0] == "http://127.0.0.1:11434/api/chat"
        assert calls[1][1] == 32768

        long_msgs = [
            {"role": "user", "content": "alpha beta gamma " * 10},
            {"role": "assistant", "content": "delta epsilon " * 10},
            {"role": "user", "content": "recent question"},
            {"role": "assistant", "content": "recent answer"},
        ]
        compressed = llm.compress_history_with_prime("alpha beta", long_msgs)
        assert len(compressed) < len(long_msgs)


# ---------------------------------------------------------------------------
# 4. Zero-VRAM Neural TTS & ShmWavArena
# ---------------------------------------------------------------------------


class TestNeuralTTSAndArena:
    def test_arena_write_prune_cleanup(self, tmp_path):
        arena = ShmWavArena(arena_dir=str(tmp_path / "arena"), max_files=2)
        p1 = arena.write_pcm16_wav([0.0, 0.25, -0.25, 0.0], sample_rate=24000, prefix="a")
        assert p1.endswith(".wav") and Path(p1).read_bytes()[:4] == b"RIFF"
        p2 = arena.write_wav(b"RIFF\x00\x00\x00\x00WAVEfmt ", prefix="b")
        p3 = arena.write_wav(b"RIFF\x00\x00\x00\x00WAVEfmt ", prefix="c")
        assert os.path.exists(p3)
        wavs = [f for f in os.listdir(arena.arena_dir) if f.endswith(".wav")]
        assert len(wavs) <= 2
        assert arena.cleanup() >= 1
        assert [f for f in os.listdir(arena.arena_dir) if f.endswith(".wav")] == []

    def test_kokoro_http_and_stealth_silence(self, tmp_path, monkeypatch):
        arena = ShmWavArena(arena_dir=str(tmp_path / "arena"))
        tts = NeuralTTSEngine(backend="kokoro_http", kokoro_url="http://127.0.0.1:17862", arena=arena)
        fake_wav = b"RIFF\x24\x00\x00\x00WAVEfmt "

        with patch("requests.post", return_value=SimpleNamespace(status_code=200, content=fake_wav)):
            out_path = tts.synthesize_to_wav("Hello world", lang="en")
        assert out_path and Path(out_path).read_bytes() == fake_wav

        monkeypatch.setenv("MY_AI_STEALTH", "1")
        assert tts.play_wav(out_path) is False


# ---------------------------------------------------------------------------
# 5. Headless / Stealth Mode
# ---------------------------------------------------------------------------


class TestHeadlessAndStealth:
    def test_cli_flags_and_stealth_notifications(self, monkeypatch):
        import main as app_main

        monkeypatch.setattr(
            sys, "argv", ["main.py", "--mode", "headless", "--stealth", "--no-tunnel"]
        )
        args = app_main.parse_arguments()
        assert args.mode == "headless"
        assert args.stealth is True
        assert args.no_tunnel is True

        monkeypatch.setenv("DISPLAY", ":0")
        app_main.apply_stealth_environment()
        assert "DISPLAY" not in os.environ
        assert os.environ.get("MY_AI_STEALTH") == "1"
        assert os.environ.get("MY_AI_HEADLESS") == "1"
        assert desktop_notify.notify_desktop("Test", "Hello") is False


# ---------------------------------------------------------------------------
# 6. SkillForge & media_bridge
# ---------------------------------------------------------------------------


class TestSkillForgeAndMediaBridge:
    def test_ast_guard_and_self_test_promotion(self, tmp_path):
        ok_bad1, errs1 = validate_skill_source("import os\nos.system('id')\ndef self_test(): pass\n")
        assert not ok_bad1 and any("os.system" in e for e in errs1)

        ok_bad2, _ = validate_skill_source("eval('1+1')\ndef self_test(): pass\n")
        assert not ok_bad2

        ok_bad3, _ = validate_skill_source("import subprocess\nsubprocess.run('ls', shell=True)\ndef self_test(): pass\n")
        assert not ok_bad3

        ok_bad4, _ = validate_skill_source("def helper(): return 1\n")
        assert not ok_bad4

        forge = SkillForge(target_dir=str(tmp_path / "forged"))
        failing_code = (
            "import sys\n"
            "def self_test():\n"
            "    assert 1 == 2\n"
            "if '--self-test' in sys.argv:\n"
            "    self_test()\n"
        )
        fail_res = forge.forge_and_verify("Bad Skill", "Fails test", failing_code)
        assert fail_res["success"] is False
        assert fail_res["stage"] == "self_test"
        assert not (tmp_path / "forged" / "bad-skill.py").exists()

        passing_code = (
            "import sys\n"
            "def add(a, b):\n"
            "    return a + b\n"
            "def self_test():\n"
            "    assert add(2, 3) == 5\n"
            "if '--self-test' in sys.argv:\n"
            "    self_test()\n"
            "    print('SELF_TEST_PASSED')\n"
        )
        ok_res = forge.forge_and_verify("Adder Tool", "Adds numbers", passing_code)
        assert ok_res["success"] is True
        assert Path(ok_res["script_path"]).exists()

        lib = SkillLibrary(tmp_path / "skills_lib")
        lib_res = forge.forge_and_verify("Adder Skill", "Adds numbers cleanly", passing_code, skill_library=lib)
        assert lib_res["success"] is True
        skill = lib.get("adder-skill")
        assert skill is not None
        assert any(rel == "scripts/adder-skill.py" for rel, _ in skill.files())

    def test_media_bridge_image_and_video(self, tmp_path):
        cfg = ImageGenConfig(
            backend="media_bridge",
            media_bridge_url="http://127.0.0.1:17861",
            output_directory=str(tmp_path / "outputs"),
        )
        gen = ImageGenerator(cfg)
        png_bytes = b"\x89PNG\r\n\x1a\nfake_png_payload"

        with patch("models.image_generation.requests.get", return_value=SimpleNamespace(status_code=200)), \
             patch("models.image_generation.requests.post", return_value=SimpleNamespace(
                 status_code=200,
                 headers={"Content-Type": "image/png"},
                 content=png_bytes,
             )):
            res = gen.generate("a serene mountain lake")
        assert res.success is True
        assert res.backend == "media_bridge"
        assert Path(res.image_path).read_bytes() == png_bytes

        with patch("models.image_generation.requests.post", return_value=SimpleNamespace(
            status_code=200, json=lambda: {"video_path": "/tmp/out.mp4"}
        )):
            vres = gen.generate_video("a flowing river")
        assert vres["success"] is True
        assert vres["video_path"] == "/tmp/out.mp4"

        offline = ImageGenerator(ImageGenConfig(backend="media_bridge", media_bridge_url=""))
        assert offline.generate_video("test")["success"] is False
