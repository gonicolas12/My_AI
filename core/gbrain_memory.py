#!/usr/bin/env python3
"""
GBrain Memory Engine v1 (general-purpose versioned memory store)
===============================================================
Modules: knowledge_hub | creative_canvas | personal_profile | project_context

Architecture ideas implemented:
  - Above the line: `memories` holds the CURRENT truth per (module, key).
  - Below the line: `memory_history` keeps every superseded version with
    timestamps + provenance (append-only timeline; nothing is lost).
  - Soft forget (is_active=0) instead of destructive deletes, plus restore().
  - Contextual links between memories across modules.
  - Hybrid ranking: BM25 (FTS5) fused with recency + module affinity (RRF).
  - context_pack(prompt, token_budget): compact, relevant block for the prompt
    tail so static prompt prefixes stay cache-warm.

Pure stdlib + SQLite. Safe to import many times (idempotent schema).
"""

import contextlib
import os
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

MODULES = ("knowledge_hub", "creative_canvas", "personal_profile", "project_context")

_STOP = set("""a an the and or but if then so to of in on at for with by from as is are was were be been
being do does did have has had i me my mine you your yours we us our it its this that these those
what which who whom how why when where can could would should will shall may might must just very
really tell say said about please hey hi hello now like want get give make much many some any all
more most up down out over again also too not no yes
le la les un une des et au aux dans sur pour avec par qui que ce cette ces il elle ils elles
nous vous je tu moi lui eux leur mon ma mes ton ta tes son sa ses notre votre vos du de en""".split())

_MODULE_WORDS = {
    "creative_canvas": (
        "image", "draw", "render", "design", "diagram", "chart", "art", "visual",
        "scene", "story", "poem", "svg", "css", "layout", "illustration", "palette",
    ),
    "personal_profile": (
        "preference", "prefer", "favorite", "favourite", "timezone", "language", "bio",
        "profile", "birthday", "schedule", "workflow", "habit", "allergy", "diet",
    ),
    "project_context": (
        "repo", "codebase", "branch", "commit", "api", "test", "pytest", "bug",
        "refactor", "endpoint", "database", "schema", "config", "deploy", "git",
    ),
    "knowledge_hub": (
        "gpu", "cpu", "ram", "vram", "disk", "linux", "windows", "macos", "python",
        "model", "ollama", "server", "docker", "network", "hardware", "fact",
        "research", "documentation", "how",
    ),
}


def _terms(text: str) -> List[str]:
    """Return lowercased, stopword-filtered search terms."""
    if not text:
        return []
    return [
        w for w in re.findall(r"[a-z0-9][a-z0-9_\-]{1,}", text.lower())
        if w not in _STOP
    ][:12]


def classify_module(text: str, category: str = "", key: str = "") -> str:
    """Classify a memory item into one of the structured GBrain modules."""
    k = (key or "").lower()
    cat = (category or "").lower()
    if k.startswith(("skill_", "curiosity_", "doc_", "fact_")):
        return "knowledge_hub"
    if k.startswith(("project_", "repo_", "code_")) or cat in ("technical", "procedure"):
        return "project_context"
    if k.startswith(("user_", "pref_", "profile_")) or cat in ("preference", "person"):
        return "personal_profile"
    t = f"{cat} {text}".lower()
    scores = {
        m: sum(1 for w in ws if re.search(rf"\b{re.escape(w)}\b", t))
        for m, ws in _MODULE_WORDS.items()
    }
    best = max(scores, key=lambda m: scores[m])
    return best if scores[best] > 0 else "knowledge_hub"


class GBrainMemory:
    """Versioned, soft-forget, link-aware SQLite FTS5 memory engine."""

    VALID_MODULES = MODULES

    def __init__(self, db_path: str = "data/knowledge_base/gbrain_memory.sqlite"):
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        self._mem_conn: Optional[sqlite3.Connection] = None
        if self.db_path == ":memory:":
            self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._mem_conn.row_factory = sqlite3.Row
            self._mem_conn.execute("PRAGMA foreign_keys=ON")
        else:
            parent = os.path.dirname(self.db_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
        self._init_db()

    def _conn(self):
        @contextlib.contextmanager
        def _cm():
            if self._mem_conn is not None:
                try:
                    yield self._mem_conn
                    self._mem_conn.commit()
                except Exception:
                    try:
                        self._mem_conn.rollback()
                    except Exception:
                        pass
                    raise
                return

            c = sqlite3.connect(self.db_path, timeout=10)
            c.row_factory = sqlite3.Row
            try:
                c.execute("PRAGMA journal_mode=WAL")
            except sqlite3.OperationalError:
                pass
            try:
                c.execute("PRAGMA foreign_keys=ON")
            except sqlite3.OperationalError:
                pass
            try:
                yield c
                c.commit()
            except Exception:
                try:
                    c.rollback()
                except Exception:
                    pass
                raise
            finally:
                try:
                    c.close()
                except Exception:
                    pass

        return _cm()

    def _init_db(self) -> None:
        with self._lock, self._conn() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                module TEXT NOT NULL,
                topic TEXT NOT NULL,
                key TEXT NOT NULL,
                content TEXT NOT NULL,
                provenance TEXT NOT NULL,
                trust_tier TEXT DEFAULT 'user_stated',
                is_active INTEGER DEFAULT 1,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS memory_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                provenance TEXT,
                valid_from REAL,
                valid_to REAL NOT NULL,
                reason TEXT DEFAULT 'superseded'
            );
            CREATE TABLE IF NOT EXISTS contextual_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_memory_id INTEGER NOT NULL,
                target_memory_id INTEGER NOT NULL,
                relationship TEXT NOT NULL,
                created_at REAL NOT NULL,
                UNIQUE(source_memory_id, target_memory_id, relationship)
            );
            CREATE INDEX IF NOT EXISTS idx_mem_mod_key ON memories(module, key, is_active);
            CREATE INDEX IF NOT EXISTS idx_mem_key ON memories(key, is_active);
            CREATE INDEX IF NOT EXISTS idx_mem_updated ON memories(updated_at);
            """)
            ver = c.execute("PRAGMA user_version").fetchone()[0]
            if ver < 2:
                c.executescript("""
                DROP TABLE IF EXISTS memories_fts;
                CREATE VIRTUAL TABLE memories_fts USING fts5(
                    topic, key, content, content='memories', content_rowid='id',
                    tokenize='porter unicode61'
                );
                CREATE TRIGGER IF NOT EXISTS mem_ai AFTER INSERT ON memories BEGIN
                    INSERT INTO memories_fts(rowid, topic, key, content)
                    VALUES (new.id, new.topic, new.key, new.content);
                END;
                CREATE TRIGGER IF NOT EXISTS mem_ad AFTER DELETE ON memories BEGIN
                    INSERT INTO memories_fts(memories_fts, rowid, topic, key, content)
                    VALUES('delete', old.id, old.topic, old.key, old.content);
                END;
                CREATE TRIGGER IF NOT EXISTS mem_au AFTER UPDATE ON memories BEGIN
                    INSERT INTO memories_fts(memories_fts, rowid, topic, key, content)
                    VALUES('delete', old.id, old.topic, old.key, old.content);
                    INSERT INTO memories_fts(rowid, topic, key, content)
                    VALUES (new.id, new.topic, new.key, new.content);
                END;
                INSERT INTO memories_fts(memories_fts) VALUES('rebuild');
                PRAGMA user_version = 2;
                """)

    def remember(
        self,
        module: str,
        topic: str,
        key: str,
        content: str,
        provenance: str = "chat",
        trust_tier: str = "user_stated",
    ) -> Dict[str, Any]:
        """Record or update an Above-the-Line fact, archiving prior versions."""
        mod = (module or "").strip().lower()
        if mod not in MODULES:
            mod = classify_module(f"{key} {content}", topic, key)
        k = (key or "").strip()[:120] or f"note_{int(time.time())}"
        c_txt = (content or "").strip()
        t = (topic or "General").strip()[:80]
        now = time.time()
        with self._lock, self._conn() as c:
            row = c.execute(
                "SELECT id, content, provenance, updated_at FROM memories "
                "WHERE module=? AND key=? AND is_active=1",
                (mod, k),
            ).fetchone()
            if row:
                if row["content"] == c_txt:
                    return {"status": "UNCHANGED", "id": row["id"], "module": mod, "key": k}
                c.execute(
                    "INSERT INTO memory_history(memory_id, content, provenance, valid_from, valid_to, reason) "
                    "VALUES (?,?,?,?,?,?)",
                    (row["id"], row["content"], row["provenance"], row["updated_at"], now, "superseded"),
                )
                c.execute(
                    "UPDATE memories SET content=?, topic=?, provenance=?, trust_tier=?, updated_at=? "
                    "WHERE id=?",
                    (c_txt, t, provenance, trust_tier, now, row["id"]),
                )
                return {
                    "status": "UPDATED",
                    "id": row["id"],
                    "module": mod,
                    "key": k,
                    "previous": row["content"][:200],
                }
            cur = c.execute(
                "INSERT INTO memories(module, topic, key, content, provenance, trust_tier, is_active, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,1,?,?)",
                (mod, t, k, c_txt, provenance, trust_tier, now, now),
            )
            return {"status": "RECORDED", "id": cur.lastrowid, "module": mod, "key": k}

    def forget(self, key: str, module: Optional[str] = None) -> Dict[str, Any]:
        """Soft-forget active memory entries for *key*, archiving them in history."""
        k = (key or "").strip()
        now = time.time()
        with self._lock, self._conn() as c:
            q = "SELECT id, content, provenance, updated_at FROM memories WHERE key=? AND is_active=1"
            p: List[Any] = [k]
            if module in MODULES:
                q += " AND module=?"
                p.append(module)
            rows = c.execute(q, p).fetchall()
            for r in rows:
                c.execute(
                    "INSERT INTO memory_history(memory_id, content, provenance, valid_from, valid_to, reason) "
                    "VALUES (?,?,?,?,?,'forgotten')",
                    (r["id"], r["content"], r["provenance"], r["updated_at"], now),
                )
                c.execute("UPDATE memories SET is_active=0, updated_at=? WHERE id=?", (now, r["id"]))
        return {"status": "FORGOTTEN", "count": len(rows), "key": k}

    def restore(self, key: str, module: Optional[str] = None) -> Dict[str, Any]:
        """Reactivate the most recently soft-forgotten memory for *key*."""
        k = (key or "").strip()
        now = time.time()
        with self._lock, self._conn() as c:
            q = (
                "SELECT id, content, provenance, updated_at FROM memories "
                "WHERE key=? AND is_active=0"
            )
            p: List[Any] = [k]
            if module in MODULES:
                q += " AND module=?"
                p.append(module)
            q += " ORDER BY updated_at DESC LIMIT 1"
            row = c.execute(q, p).fetchone()
            if not row:
                return {"status": "NOT_FOUND", "count": 0, "key": k}
            c.execute(
                "INSERT INTO memory_history(memory_id, content, provenance, valid_from, valid_to, reason) "
                "VALUES (?,?,?,?,?,'restored')",
                (row["id"], row["content"], row["provenance"], row["updated_at"], now),
            )
            c.execute("UPDATE memories SET is_active=1, updated_at=? WHERE id=?", (now, row["id"]))
        return {"status": "RESTORED", "count": 1, "id": row["id"], "key": k}

    def get_by_key(
        self, key: str, module: Optional[str] = None, active_only: bool = True
    ) -> Optional[Dict[str, Any]]:
        """Fetch a single memory row by key."""
        k = (key or "").strip()
        with self._lock, self._conn() as c:
            q = "SELECT * FROM memories WHERE key=?"
            p: List[Any] = [k]
            if active_only:
                q += " AND is_active=1"
            if module in MODULES:
                q += " AND module=?"
                p.append(module)
            q += " ORDER BY updated_at DESC LIMIT 1"
            row = c.execute(q, p).fetchone()
        return dict(row) if row else None

    def link(self, source_id: int, target_id: int, relationship: str = "relates_to") -> Dict[str, Any]:
        """Create a typed directional link between two memory IDs."""
        rel = (relationship or "relates_to").strip()[:60] or "relates_to"
        with self._lock, self._conn() as c:
            c.execute(
                "INSERT OR IGNORE INTO contextual_links(source_memory_id, target_memory_id, relationship, created_at) "
                "VALUES (?,?,?,?)",
                (int(source_id), int(target_id), rel, time.time()),
            )
        return {"status": "LINKED", "source": int(source_id), "target": int(target_id), "relationship": rel}

    def link_by_keys(
        self, source_key: str, target_key: str, relationship: str = "relates_to"
    ) -> Dict[str, Any]:
        """Resolve active memories by key and link them."""
        src = self.get_by_key(source_key, active_only=True)
        tgt = self.get_by_key(target_key, active_only=True)
        if not src or not tgt:
            return {"status": "NOT_FOUND", "source_key": source_key, "target_key": target_key}
        res = self.link(src["id"], tgt["id"], relationship=relationship)
        res["source_key"] = source_key
        res["target_key"] = target_key
        return res

    def neighbors(self, memory_id: int) -> List[Dict[str, Any]]:
        """Return active memories linked to *memory_id* (outgoing and incoming)."""
        mid = int(memory_id)
        with self._lock, self._conn() as c:
            out_rows = c.execute(
                "SELECT m.*, l.relationship, 'outgoing' AS direction "
                "FROM contextual_links l JOIN memories m ON m.id = l.target_memory_id "
                "WHERE l.source_memory_id=? AND m.is_active=1",
                (mid,),
            ).fetchall()
            in_rows = c.execute(
                "SELECT m.*, l.relationship, 'incoming' AS direction "
                "FROM contextual_links l JOIN memories m ON m.id = l.source_memory_id "
                "WHERE l.target_memory_id=? AND m.is_active=1",
                (mid,),
            ).fetchall()
        return [dict(r) for r in out_rows] + [dict(r) for r in in_rows]

    def history(self, key: str) -> List[Dict[str, Any]]:
        """Return chronological Below-the-Line history for *key*."""
        with self._lock, self._conn() as c:
            rows = c.execute(
                "SELECT h.content, h.provenance, h.valid_from, h.valid_to, h.reason, m.module "
                "FROM memory_history h JOIN memories m ON m.id=h.memory_id "
                "WHERE m.key=? ORDER BY h.valid_to ASC, h.id ASC",
                ((key or "").strip(),),
            ).fetchall()
        return [dict(r) for r in rows]

    def recall(self, query: str = "", module: Optional[str] = None, limit: int = 8) -> List[Dict[str, Any]]:
        """Hybrid BM25 (FTS5) + recency Reciprocal Rank Fusion recall."""
        terms = _terms(query)
        mod = module if module in MODULES else None
        with self._lock, self._conn() as c:
            if not terms:
                q = "SELECT * FROM memories WHERE is_active=1" + (" AND module=?" if mod else "") + " ORDER BY updated_at DESC LIMIT ?"
                params: List[Any] = ([mod] if mod else []) + [limit]
                return [dict(r) for r in c.execute(q, params).fetchall()]
            fts_q = " OR ".join(f'"{w}"*' for w in terms)
            try:
                rows = c.execute(
                    "SELECT m.*, bm25(memories_fts, 2.0, 3.0, 1.0) AS rank "
                    "FROM memories_fts JOIN memories m ON m.id = memories_fts.rowid "
                    "WHERE memories_fts MATCH ? AND m.is_active=1 ORDER BY rank LIMIT 40",
                    (fts_q,),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
        if not rows:
            return []
        by_recency = sorted(rows, key=lambda r: -r["updated_at"])
        rec_rank = {r["id"]: i for i, r in enumerate(by_recency)}
        scored = []
        for i, r in enumerate(rows):
            s = 1.0 / (60 + i) + 0.5 / (60 + rec_rank[r["id"]])
            if mod and r["module"] == mod:
                s *= 1.35
            tier = r["trust_tier"] or ""
            if tier in ("core", "user_stated"):
                s *= 1.25
            elif r["key"].startswith("curiosity_"):
                s *= 0.75
            scored.append((s, dict(r)))
        scored.sort(key=lambda x: -x[0])
        return [d for _, d in scored[:limit]]

    def context_pack(self, prompt: str, token_budget: int = 400, max_items: int = 6) -> str:
        """Build a compact, token-budgeted (~4 chars/token) memory tail block."""
        mod = classify_module(prompt) if _terms(prompt) else None
        wants_skills = bool(re.search(r"\bskills?\b|\bable to\b|\bcapabilit", (prompt or "").lower()))
        hits = []
        for h in self.recall(prompt, module=mod, limit=max_items * 3):
            if h["key"].startswith("skill_") and not wants_skills:
                continue
            hits.append(h)
        hits = hits[:max_items]
        with self._lock, self._conn() as c:
            core = [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM memories WHERE is_active=1 AND trust_tier='core' "
                    "ORDER BY updated_at DESC LIMIT 2"
                )
            ]
        seen = {h["id"] for h in core}
        hits = core + [h for h in hits if h["id"] not in seen][: max(0, max_items - len(core))]
        if not hits:
            return ""
        out, budget = [], max(32, int(token_budget)) * 4
        for h in hits:
            txt = str(h["content"]).replace("\n", " ").strip()
            line = f"- [{h['module']}] {h['key']}: {txt[:200]}"
            if budget - len(line) < 0:
                break
            out.append(line)
            budget -= len(line) + 1
        return "\n".join(out)

    def stats(self) -> Dict[str, Any]:
        """Return counts of active/inactive memories, history entries, and links."""
        with self._lock, self._conn() as c:
            mods = dict(
                c.execute(
                    "SELECT module, COUNT(*) FROM memories WHERE is_active=1 GROUP BY module"
                ).fetchall()
            )
            active_count = c.execute("SELECT COUNT(*) FROM memories WHERE is_active=1").fetchone()[0]
            inactive_count = c.execute("SELECT COUNT(*) FROM memories WHERE is_active=0").fetchone()[0]
            hist = c.execute("SELECT COUNT(*) FROM memory_history").fetchone()[0]
            links = c.execute("SELECT COUNT(*) FROM contextual_links").fetchone()[0]
        return {
            "modules": mods,
            "active_count": active_count,
            "inactive_count": inactive_count,
            "history_entries": hist,
            "links": links,
        }

    def close(self) -> None:
        """Close the persistent in-memory SQLite connection if opened."""
        if self._mem_conn is not None:
            try:
                self._mem_conn.close()
            except Exception:
                pass
            self._mem_conn = None
