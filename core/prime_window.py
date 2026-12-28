#!/usr/bin/env python3
"""
PRIME Sliding-Window Context Compressor
=======================================
Pure Python standard library + optional compiled C99 `libprime.so` ctypes bridge.

1. Hybrid Sliding-Window + Second-Order PRIME Moment Attention:
   - Local Sliding Window [t - W + 1, t]: Exact Softmax over recent W tokens.
   - Evicted History [0, t - W]: Compressed into constant O(D^2) second-order
     Taylor polynomial moment state (S0, S1, S2, Z0, Z1, Z2) with per-head
     QK-Norm and bounded state size.

2. CortexSlidingWindowCompressor:
   - Deterministic 0-LLM-call context & multi-turn history compressor.
   - Keeps recent turns verbatim and scores evicted turns via second-order
     PRIME moment readout against the user's query.
"""

from __future__ import annotations

import ctypes
import math
import os
import re
import time
from typing import Any, Dict, List, Optional


class _PrimeConfigC(ctypes.Structure):
    _fields_ = [
        ("num_heads", ctypes.c_int),
        ("head_dim", ctypes.c_int),
        ("decay", ctypes.c_float),
        ("eps", ctypes.c_float),
        ("use_qk_norm", ctypes.c_int),
        ("use_delta_rule", ctypes.c_int),
        ("lyapunov_bound", ctypes.c_float),
        ("use_harmonic_rope", ctypes.c_int),
    ]


class _PrimeStateC(ctypes.Structure):
    _fields_ = [
        ("num_heads", ctypes.c_int),
        ("head_dim", ctypes.c_int),
        ("s0", ctypes.POINTER(ctypes.c_float)),
        ("s1", ctypes.POINTER(ctypes.c_float)),
        ("s2", ctypes.POINTER(ctypes.c_float)),
        ("k0", ctypes.POINTER(ctypes.c_float)),
        ("k1", ctypes.POINTER(ctypes.c_float)),
        ("k2", ctypes.POINTER(ctypes.c_float)),
        ("state_bytes", ctypes.c_size_t),
    ]


def _load_c_prime_lib() -> Optional[ctypes.CDLL]:
    """Optionally load compiled C99 libprime.so if explicitly provided."""
    base_dir = os.path.dirname(os.path.realpath(__file__))
    candidates = []
    env_lib = os.environ.get("MY_AI_PRIME_LIB", "").strip()
    if env_lib:
        candidates.append(env_lib)
    candidates.append(os.path.join(base_dir, "c_prime", "bin", "libprime.so"))

    for path in candidates:
        if path and os.path.exists(path):
            try:
                lib = ctypes.CDLL(path)
                lib.prime_default_config.argtypes = [ctypes.c_int, ctypes.c_int]
                lib.prime_default_config.restype = _PrimeConfigC
                lib.prime_state_create.argtypes = [ctypes.c_int, ctypes.c_int]
                lib.prime_state_create.restype = ctypes.POINTER(_PrimeStateC)
                lib.prime_state_reset.argtypes = [ctypes.POINTER(_PrimeStateC)]
                lib.prime_state_reset.restype = None
                lib.prime_state_free.argtypes = [ctypes.POINTER(_PrimeStateC)]
                lib.prime_state_free.restype = None
                lib.prime_step.argtypes = [
                    ctypes.POINTER(_PrimeConfigC),
                    ctypes.POINTER(_PrimeStateC),
                    ctypes.POINTER(ctypes.c_float),
                    ctypes.POINTER(ctypes.c_float),
                    ctypes.POINTER(ctypes.c_float),
                    ctypes.POINTER(ctypes.c_float),
                ]
                lib.prime_step.restype = None
                return lib
            except Exception:
                continue
    return None


_C_PRIME_LIB = _load_c_prime_lib()


def _layer_norm_vec(vec: List[float]) -> List[float]:
    n = len(vec)
    if n == 0:
        return vec
    mean = sum(vec) / n
    var = sum((x - mean) * (x - mean) for x in vec) / n
    inv_std = 1.0 / math.sqrt(var + 1e-5)
    return [(x - mean) * inv_std for x in vec]


def _dot(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _estimate_text_tokens(text: str) -> int:
    if not text:
        return 0
    return max(len(text.split()), len(text) // 4)


class HybridSlidingWindowPrimeEngine:
    """Pure-Python Hybrid Sliding-Window + Second-Order PRIME Moment Attention."""

    def __init__(
        self,
        num_heads: int = 8,
        head_dim: int = 64,
        window_size: int = 64,
        decay: float = 0.9995,
        alpha: float = 0.5,
        use_qk_norm: bool = True,
    ):
        self.num_heads = int(num_heads)
        self.head_dim = int(head_dim)
        self.window_size = max(4, int(window_size))
        self.decay = float(decay)
        self.alpha = float(alpha)
        self.use_qk_norm = bool(use_qk_norm)
        self.inv_sqrt_d = 1.0 / math.sqrt(self.head_dim)
        self.inv_2d = 0.5 / float(self.head_dim)
        self.reset_state()

    def reset_state(self) -> None:
        D = self.head_dim
        self.S0: List[float] = [0.0] * D
        self.S1: List[List[float]] = [[0.0] * D for _ in range(D)]
        self.S2: List[List[float]] = [[0.0] * D for _ in range(D)]
        self.Z0: float = 0.0
        self.Z1: List[float] = [0.0] * D
        self.Z2: List[float] = [0.0] * D
        self.k_window: List[List[float]] = []
        self.v_window: List[List[float]] = []
        self.tokens_processed = 0

    @property
    def prime_state_bytes(self) -> int:
        H, D = self.num_heads, self.head_dim
        return (2 * D * D + 3 * D + 1) * H * 4

    def _evict_into_prime_state(self, k_evict: List[float], v_evict: List[float]) -> None:
        D = self.head_dim
        lam = self.decay
        kn = _layer_norm_vec(k_evict) if self.use_qk_norm else k_evict
        k2 = [x * x for x in kn]

        for d in range(D):
            self.S0[d] = lam * self.S0[d] + v_evict[d]
            self.Z1[d] = lam * self.Z1[d] + kn[d]
            self.Z2[d] = lam * self.Z2[d] + k2[d]
            kd = kn[d]
            k2d = k2[d]
            s1_row = self.S1[d]
            s2_row = self.S2[d]
            for e in range(D):
                ve = v_evict[e]
                s1_row[e] = lam * s1_row[e] + kd * ve
                s2_row[e] = lam * s2_row[e] + k2d * ve

        self.Z0 = lam * self.Z0 + 1.0

    def _query_prime_state(self, q_t: List[float]) -> List[float]:
        D = self.head_dim
        if self.Z0 < 1e-6:
            return [0.0] * D
        qn = _layer_norm_vec(q_t) if self.use_qk_norm else q_t
        q2 = [x * x for x in qn]

        out = [0.0] * D
        for e in range(D):
            t1 = 0.0
            t2 = 0.0
            for d in range(D):
                t1 += qn[d] * self.S1[d][e]
                t2 += q2[d] * self.S2[d][e]
            out[e] = self.S0[e] + t1 * self.inv_sqrt_d + t2 * self.inv_2d

        den = max(
            self.Z0 + _dot(qn, self.Z1) * self.inv_sqrt_d + _dot(q2, self.Z2) * self.inv_2d,
            1e-4,
        )
        return [x / den for x in out]

    def step(self, q_t: List[float], k_t: List[float], v_t: List[float]) -> List[float]:
        if len(self.k_window) >= self.window_size:
            k_old = self.k_window.pop(0)
            v_old = self.v_window.pop(0)
            self._evict_into_prime_state(k_old, v_old)

        self.k_window.append(list(k_t))
        self.v_window.append(list(v_t))
        self.tokens_processed += 1

        scores = [_dot(q_t, kw) * self.inv_sqrt_d for kw in self.k_window]
        m_score = max(scores)
        exps = [math.exp(s - m_score) for s in scores]
        s_exp = sum(exps) + 1e-6
        weights = [x / s_exp for x in exps]

        D = self.head_dim
        out_local = [0.0] * D
        for w_i, vw in zip(weights, self.v_window):
            for d in range(D):
                out_local[d] += w_i * vw[d]

        out_prime = self._query_prime_state(q_t)
        a = self.alpha
        return [a * l_v + (1.0 - a) * p_v for l_v, p_v in zip(out_local, out_prime)]


class CortexSlidingWindowCompressor:
    """
    Applies Hybrid Sliding-Window + PRIME Second-Order Moment Salience Scoring
    to long prompts / multi-turn histories before sending to an LLM backend.
    """

    def __init__(self, window_tokens: int = 80, head_dim: int = 32, decay: float = 0.995):
        self.window_tokens = max(16, int(window_tokens))
        self.head_dim = max(8, int(head_dim))
        self.decay = float(decay)

    def _embed_text_chunk(self, text: str) -> List[float]:
        vec = [0.0] * self.head_dim
        words = re.findall(r"[a-z0-9_]+", (text or "").lower())
        if not words:
            return vec
        for idx, w in enumerate(words):
            h = 0
            for ch in w:
                h = (h * 31 + ord(ch)) & 0xFFFFFFFF
            slot = h % self.head_dim
            sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
            vec[slot] += sign * (1.0 + 0.1 * math.cos(idx))
        return _layer_norm_vec(vec)

    def _score_chunks(self, query: str, chunks: List[str]) -> List[tuple]:
        q_vec = self._embed_text_chunk(query)
        q_sq = [x * x for x in q_vec]
        D = self.head_dim
        eng = HybridSlidingWindowPrimeEngine(
            num_heads=1, head_dim=D, window_size=4, decay=self.decay, use_qk_norm=True
        )
        chunk_vecs = []
        for ch in chunks:
            kv = self._embed_text_chunk(ch)
            chunk_vecs.append(kv)
            eng._evict_into_prime_state(kv, kv)

        o_prime = eng._query_prime_state(q_vec)
        scored = []
        for idx, (ch, kv) in enumerate(zip(chunks, chunk_vecs)):
            kv_sq = [x * x for x in kv]
            linear_term = _dot(q_vec, kv) / math.sqrt(D)
            quad_term = 0.5 * _dot(q_sq, kv_sq) / D
            moment_align = _dot(o_prime, kv) / D
            score = 1.0 + linear_term + quad_term + 0.5 * moment_align
            scored.append((score, idx, ch))
        return scored

    def compress_context(
        self, query: str, historical_chunks: List[str], max_evicted_keep: int = 1
    ) -> Dict[str, Any]:
        """Compress historical text chunks while keeping the latest chunk verbatim."""
        t0 = time.perf_counter()
        if not historical_chunks:
            return {
                "compressed_text": "",
                "original_tokens_est": 0,
                "compressed_tokens_est": 0,
                "prime_latency_ms": 0.0,
            }

        orig_tokens = sum(_estimate_text_tokens(c) for c in historical_chunks)
        if orig_tokens <= self.window_tokens or len(historical_chunks) <= 1:
            joined = "\n".join(historical_chunks)
            return {
                "compressed_text": joined,
                "original_tokens_est": orig_tokens,
                "compressed_tokens_est": orig_tokens,
                "prime_latency_ms": (time.perf_counter() - t0) * 1000.0,
            }

        local_window = [historical_chunks[-1]]
        evicted = historical_chunks[:-1]
        scored = self._score_chunks(query, evicted)
        scored.sort(key=lambda x: x[0], reverse=True)
        kept_evicted = [
            item[2] for item in sorted(scored[:max_evicted_keep], key=lambda x: x[1])
        ]

        final_chunks = kept_evicted + local_window
        compressed_text = "\n".join(final_chunks)
        comp_tokens = sum(_estimate_text_tokens(c) for c in final_chunks)

        return {
            "compressed_text": compressed_text,
            "original_tokens_est": orig_tokens,
            "compressed_tokens_est": comp_tokens,
            "prime_latency_ms": (time.perf_counter() - t0) * 1000.0,
        }

    def compress_messages(
        self,
        query: str,
        messages: List[Dict[str, str]],
        keep_recent_turns: int = 4,
        max_evicted_keep: int = 3,
    ) -> Dict[str, Any]:
        """Compress an OpenAI/Ollama message list while preserving system + recent turns."""
        t0 = time.perf_counter()
        msgs = [dict(m) for m in (messages or [])]
        if not msgs:
            return {
                "messages": [],
                "original_tokens_est": 0,
                "compressed_tokens_est": 0,
                "evicted_count": 0,
                "kept_evicted_count": 0,
                "prime_latency_ms": 0.0,
            }

        system_msgs = [m for m in msgs if m.get("role") == "system"]
        convo_msgs = [m for m in msgs if m.get("role") != "system"]
        orig_tokens = sum(_estimate_text_tokens(str(m.get("content", ""))) for m in convo_msgs)
        keep_count = max(2, int(keep_recent_turns) * 2)

        if orig_tokens <= self.window_tokens or len(convo_msgs) <= keep_count:
            return {
                "messages": msgs,
                "original_tokens_est": orig_tokens,
                "compressed_tokens_est": orig_tokens,
                "evicted_count": 0,
                "kept_evicted_count": 0,
                "prime_latency_ms": (time.perf_counter() - t0) * 1000.0,
            }

        recent_msgs = convo_msgs[-keep_count:]
        evicted_msgs = convo_msgs[:-keep_count]
        evicted_texts = [
            f"{m.get('role', 'user')}: {m.get('content', '')}" for m in evicted_msgs
        ]
        scored = self._score_chunks(query, evicted_texts)
        scored.sort(key=lambda x: x[0], reverse=True)
        chosen = sorted(scored[: max(0, int(max_evicted_keep))], key=lambda x: x[1])

        recall_lines = [f"- {item[2][:400]}" for item in chosen]
        final_msgs: List[Dict[str, str]] = list(system_msgs)
        if recall_lines:
            final_msgs.append(
                {
                    "role": "system",
                    "content": "[PRIME Context Recall]\n" + "\n".join(recall_lines),
                }
            )
        final_msgs.extend(recent_msgs)
        comp_tokens = sum(
            _estimate_text_tokens(str(m.get("content", "")))
            for m in final_msgs
            if m.get("role") != "system" or str(m.get("content", "")).startswith("[PRIME Context Recall]")
        )

        return {
            "messages": final_msgs,
            "original_tokens_est": orig_tokens,
            "compressed_tokens_est": comp_tokens,
            "evicted_count": len(evicted_msgs),
            "kept_evicted_count": len(chosen),
            "prime_latency_ms": (time.perf_counter() - t0) * 1000.0,
        }


def benchmark_c_prime_engine(
    num_heads: int = 8, head_dim: int = 64, steps: int = 2000
) -> Dict[str, Any]:
    """Run the compiled C99 or pure-Python PRIME second-order recurrence benchmark."""
    state_bytes = (2 * head_dim * head_dim + 3 * head_dim + 1) * num_heads * 4
    if _C_PRIME_LIB is not None:
        cfg = _C_PRIME_LIB.prime_default_config(num_heads, head_dim)
        cfg.use_qk_norm = 1
        st = _C_PRIME_LIB.prime_state_create(num_heads, head_dim)
        total_dim = num_heads * head_dim
        q = (ctypes.c_float * total_dim)(*[0.1 * ((i % 7) - 3) for i in range(total_dim)])
        k = (ctypes.c_float * total_dim)(*[0.1 * ((i % 5) - 2) for i in range(total_dim)])
        v = (ctypes.c_float * total_dim)(*[0.05 * ((i % 9) - 4) for i in range(total_dim)])
        out = (ctypes.c_float * total_dim)()

        t0 = time.perf_counter()
        for _ in range(steps):
            _C_PRIME_LIB.prime_step(ctypes.byref(cfg), st, q, k, v, out)
        elapsed = max(time.perf_counter() - t0, 1e-9)
        _C_PRIME_LIB.prime_state_free(st)

        return {
            "backend": "C99 Native (libprime.so)",
            "steps": steps,
            "elapsed_s": elapsed,
            "tokens_per_sec": steps / elapsed,
            "us_per_token": (elapsed * 1e6) / steps,
            "state_kb": state_bytes / 1024.0,
        }

    eng = HybridSlidingWindowPrimeEngine(
        num_heads=num_heads, head_dim=head_dim, window_size=32
    )
    q = [0.1] * head_dim
    k = [0.1] * head_dim
    v = [0.1] * head_dim
    n_run = min(steps, 100)
    t0 = time.perf_counter()
    for _ in range(n_run):
        eng.step(q, k, v)
    elapsed = max(time.perf_counter() - t0, 1e-9)
    return {
        "backend": "Pure Python Fallback",
        "steps": n_run,
        "elapsed_s": elapsed,
        "tokens_per_sec": n_run / elapsed,
        "us_per_token": (elapsed * 1e6) / n_run,
        "state_kb": state_bytes / 1024.0,
    }
