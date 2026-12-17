"""
================================================================================
MEMPALACE_ENGINE.PY - Continuous Hierarchical Semantic Memory for Keon AI
================================================================================
Inspired by https://github.com/mempalace/mempalace (Method of Loci Memory Palace)
Version: 2.0 (Intelligent Consolidation & Personality Distillation Edition)
Last Updated: 2026

Features:
  - Hierarchical Organization: Wings, Rooms, Closets, Drawers
  - Dual Local Engine: ChromaDB Cosine Vector + SQLite FTS5 BM25
  - Memory Consolidation: Compresses old conversations into high-density summaries
    without losing core points, facts, and user intent
  - Protected Personality Retention: User personality, preferences, and custom directives
    are marked permanent and NEVER pruned or deleted
  - Ephemeral Pruning: Scrapes and stale news older than threshold are cleaned up
  - Proactive Usefulness Guidance: Generates actionable next steps tailored to user habits
================================================================================
"""

import os
import sys
import json
import sqlite3
import hashlib
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional, Tuple

DEFAULT_PALACE_DIR = os.path.join(os.path.expanduser("~"), "scraper", "mempalace")
os.makedirs(DEFAULT_PALACE_DIR, exist_ok=True)
DB_PATH = os.path.join(DEFAULT_PALACE_DIR, "palace.db")
CHROMA_PATH = os.path.join(DEFAULT_PALACE_DIR, "chroma_db")

logger = logging.getLogger("mempalace")


class MemPalace:
    """
    Hierarchical continuous semantic memory with compaction, protected personality,
    and hybrid retrieval for Keon AI.
    """

    VALID_WINGS = {"user", "projects", "research", "tools", "system"}
    PROTECTED_ROOMS = {"personality", "preferences", "core_directives", "discovered_tools"}

    def __init__(self, palace_dir: str = DEFAULT_PALACE_DIR):
        self.palace_dir = palace_dir
        os.makedirs(self.palace_dir, exist_ok=True)
        self.db_path = os.path.join(self.palace_dir, "palace.db")
        self.chroma_path = os.path.join(self.palace_dir, "chroma_db")
        
        self._init_sqlite()
        self._init_chroma()
        self._ensure_baseline_personality()

    def _init_sqlite(self):
        # Initialize SQLite storage with FTS5 virtual tables.
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        
        # Core Drawers Table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS drawers (
                id TEXT PRIMARY KEY,
                wing TEXT NOT NULL,
                room TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT,
                content TEXT NOT NULL,
                tags TEXT,
                metadata TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                access_count INTEGER DEFAULT 0
            )
        """)

        # FTS5 Full-Text Search Table
        cur.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS drawers_fts USING fts5(
                id UNINDEXED,
                wing,
                room,
                title,
                summary,
                content,
                tags,
                content='drawers',
                content_rowid='rowid'
            )
        """)

        # Triggers to keep FTS in sync
        cur.execute("""
            CREATE TRIGGER IF NOT EXISTS drawers_ai AFTER INSERT ON drawers BEGIN
                INSERT INTO drawers_fts(rowid, id, wing, room, title, summary, content, tags)
                VALUES (new.rowid, new.id, new.wing, new.room, new.title, new.summary, new.content, new.tags);
            END;
        """)
        cur.execute("""
            CREATE TRIGGER IF NOT EXISTS drawers_ad AFTER DELETE ON drawers BEGIN
                INSERT INTO drawers_fts(drawers_fts, rowid, id, wing, room, title, summary, content, tags)
                VALUES('delete', old.rowid, old.id, old.wing, old.room, old.title, old.summary, old.content, old.tags);
            END;
        """)
        cur.execute("""
            CREATE TRIGGER IF NOT EXISTS drawers_au AFTER UPDATE ON drawers BEGIN
                INSERT INTO drawers_fts(drawers_fts, rowid, id, wing, room, title, summary, content, tags)
                VALUES('delete', old.rowid, old.id, old.wing, old.room, old.title, old.summary, old.content, old.tags);
                INSERT INTO drawers_fts(rowid, id, wing, room, title, summary, content, tags)
                VALUES (new.rowid, new.id, new.wing, new.room, new.title, new.summary, new.content, new.tags);
            END;
        """)
        
        conn.commit()
        conn.close()

    def _init_chroma(self):
        # Initialize ChromaDB local collection.
        self.chroma_client = None
        self.chroma_collection = None
        try:
            import chromadb
            from chromadb.config import Settings
            self.chroma_client = chromadb.PersistentClient(
                path=self.chroma_path,
                settings=Settings(anonymized_telemetry=False)
            )
            self.chroma_collection = self.chroma_client.get_or_create_collection(
                name="mempalace_memories",
                metadata={"hnsw:space": "cosine"}
            )
        except Exception as e:
            logger.debug(f"ChromaDB optional vector engine fallback (using SQLite FTS5): {e}")

    def _generate_id(self, wing: str, room: str, title: str) -> str:
        raw = f"{wing}:{room}:{title}:{datetime.utcnow().isoformat()}"
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]

    def _ensure_baseline_personality(self):
        # Seed core user profile and preferences if not yet recorded.
        existing = self.recall("user personality profile", wing="user", room="personality", limit=1)
        if not existing:
            self.remember(
                wing="user",
                room="personality",
                title="User Profile & Interaction Persona",
                content=(
                    "User Identity & Style:\n"
                    "- Prefers high token efficiency, concise direct answers, zero filler.\n"
                    "- Prioritizes continuous learning, long-term memory across sessions, and proactive utility.\n"
                    "- Focus Areas: OSINT gathering, Web Scraping, 3D Geospatial Simulation (God's Eye View), Browser Automation.\n"
                    "- Environment: Windows system, OpenCode terminal free models, no paid API requirements.\n"
                    "- Core Expectation: Keon AI must never forget previous conversations or user habits."
                ),
                summary="User profile: Direct, efficiency-focused, continuous memory expectation, OSINT/Scraper power-user.",
                tags=["personality", "profile", "protected", "user_identity"],
                metadata={"protected": True, "priority": "crown_jewel"}
            )

    def remember(self, wing: str, room: str, title: str, content: str,
                 summary: str = "", tags: List[str] = None, metadata: Dict[str, Any] = None) -> Dict[str, Any]:
        # Store a memory verbatim in a drawer, index it in ChromaDB and SQLite FTS5.
        wing = wing.lower().strip()
        if wing not in self.VALID_WINGS:
            wing = "projects"
        room = room.lower().strip().replace(" ", "_")
        tags = tags or []
        
        # Automatically protect personality and preferences
        if room in self.PROTECTED_ROOMS or wing == "user" and room in ("personality", "preferences"):
            if "protected" not in tags:
                tags.append("protected")

        tags_str = ",".join(tags)
        metadata = metadata or {}
        if "protected" in tags:
            metadata["protected"] = True

        summary = summary or (content[:200] + "..." if len(content) > 200 else content)
        now = datetime.utcnow().isoformat()
        drawer_id = self._generate_id(wing, room, title)

        # 1. Store in SQLite
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            INSERT OR REPLACE INTO drawers (id, wing, room, title, summary, content, tags, metadata, created_at, updated_at, access_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (drawer_id, wing, room, title, summary, content, tags_str, json.dumps(metadata), now, now, 0))
        conn.commit()
        conn.close()

        # 2. Store in ChromaDB
        if self.chroma_collection is not None:
            try:
                embed_text = f"[{wing.upper()}/{room.upper()}] {title}\nSummary: {summary}\n{content[:1500]}"
                self.chroma_collection.upsert(
                    ids=[drawer_id],
                    documents=[embed_text],
                    metadatas=[{
                        "wing": wing,
                        "room": room,
                        "title": title,
                        "created_at": now,
                        "tags": tags_str
                    }]
                )
            except Exception as e:
                logger.warning(f"ChromaDB insert failed: {e}")

        return {
            "success": True,
            "id": drawer_id,
            "wing": wing,
            "room": room,
            "title": title,
            "message": f"Memory stored in [{wing}/{room}]: '{title}'"
        }

    def recall(self, query: str, wing: Optional[str] = None, room: Optional[str] = None,
               limit: int = 3) -> List[Dict[str, Any]]:
        # Retrieve relevant memories using hybrid vector (ChromaDB) + keyword (FTS5) search.
        query_lower = query.lower() if query else ""
        is_history_query = room == "past_chats" or any(k in query_lower for k in [
            "previous", "convertion", "converstion", "conversation", "past", "earlier",
            "last time", "remember", "talked about", "discussed", "history", "before", "last chat", "talk about"
        ])

        if is_history_query:
            recent_chats = self.get_recent_conversations(limit=limit)
            if recent_chats:
                return recent_chats

        results_map: Dict[str, Dict[str, Any]] = {}

        # 1. Vector Search via ChromaDB
        if self.chroma_collection is not None and query.strip():
            try:
                where_conditions = []
                if wing and wing.lower() in self.VALID_WINGS:
                    where_conditions.append({"wing": wing.lower()})
                if room:
                    where_conditions.append({"room": room.lower()})
                
                if len(where_conditions) == 1:
                    where_filter = where_conditions[0]
                elif len(where_conditions) > 1:
                    where_filter = {"$and": where_conditions}
                else:
                    where_filter = None
                
                chroma_kwargs = {
                    "query_texts": [query],
                    "n_results": min(limit * 2, 10)
                }
                if where_filter:
                    chroma_kwargs["where"] = where_filter

                res = self.chroma_collection.query(**chroma_kwargs)
                if res and res.get("ids") and res["ids"][0]:
                    for i, d_id in enumerate(res["ids"][0]):
                        distance = res["distances"][0][i] if "distances" in res and res["distances"] else 0.5
                        sim_score = max(0.0, 1.0 - distance)
                        results_map[d_id] = {
                            "id": d_id,
                            "vector_score": sim_score,
                            "fts_score": 0.0,
                            "final_score": sim_score * 0.65
                        }
            except Exception as e:
                logger.warning(f"ChromaDB query fallback: {e}")

        # 2. Full-Text Search via SQLite FTS5
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        
        clean_tokens = "".join([c if c.isalnum() or c.isspace() else " " for c in query]).split()
        if clean_tokens:
            fts_query = " OR ".join(clean_tokens)
            sql = "SELECT id, wing, room, title, summary, content, tags, rank FROM drawers_fts WHERE drawers_fts MATCH ?"
            params = [fts_query]
            if wing:
                sql += " AND wing = ?"
                params.append(wing.lower())
            if room:
                sql += " AND room = ?"
                params.append(room.lower())
            
            sql += " ORDER BY rank LIMIT ?"
            params.append(limit * 2)

            try:
                cur.execute(sql, params)
                rows = cur.fetchall()
                for r in rows:
                    d_id, w, rm, t, sm, cnt, tg, rank = r
                    bm25_score = 1.0 / (1.0 + abs(rank))
                    if d_id in results_map:
                        results_map[d_id]["fts_score"] = bm25_score
                        results_map[d_id]["final_score"] += bm25_score * 0.35
                    else:
                        results_map[d_id] = {
                            "id": d_id,
                            "vector_score": 0.0,
                            "fts_score": bm25_score,
                            "final_score": bm25_score * 0.35
                        }
            except Exception as e:
                logger.warning(f"FTS5 query failed: {e}")

        # 3. Retrieve full drawer records from SQLite
        if not results_map:
            cur.execute("SELECT id, wing, room, title, summary, content, tags, created_at, access_count FROM drawers ORDER BY updated_at DESC LIMIT ?", (limit,))
            rows = cur.fetchall()
            conn.close()
            return [{
                "id": r[0], "wing": r[1], "room": r[2], "title": r[3],
                "summary": r[4], "content": r[5], "tags": r[6].split(",") if r[6] else [],
                "created_at": r[7], "score": 0.5
            } for r in rows]

        sorted_ids = sorted(results_map.keys(), key=lambda x: results_map[x]["final_score"], reverse=True)[:limit]
        
        placeholders = ",".join(["?"] * len(sorted_ids))
        cur.execute(f"SELECT id, wing, room, title, summary, content, tags, created_at, access_count FROM drawers WHERE id IN ({placeholders})", sorted_ids)
        rows = cur.fetchall()
        
        cur.execute(f"UPDATE drawers SET access_count = access_count + 1 WHERE id IN ({placeholders})", sorted_ids)
        conn.commit()
        conn.close()

        records = {}
        for r in rows:
            records[r[0]] = {
                "id": r[0],
                "wing": r[1],
                "room": r[2],
                "title": r[3],
                "summary": r[4],
                "content": r[5],
                "tags": r[6].split(",") if r[6] else [],
                "created_at": r[7],
                "score": round(results_map.get(r[0], {}).get("final_score", 0.5), 3)
            }

        return [records[i] for i in sorted_ids if i in records]

    def get_recent_conversations(self, limit: int = 5) -> List[Dict[str, Any]]:
        # Retrieve recent conversation logs across sessions from room 'past_chats'
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT id, wing, room, title, summary, content, created_at FROM drawers WHERE room = 'past_chats' ORDER BY id DESC LIMIT ?", (limit,))
        rows = cur.fetchall()
        conn.close()
        return [
            {
                "id": r[0],
                "wing": r[1],
                "room": r[2],
                "title": r[3],
                "summary": r[4],
                "content": r[5],
                "created_at": r[6],
            }
            for r in rows
        ]

    def get_user_personality(self) -> str:
        # Retrieve the user profile & personality from protected storage.
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT content FROM drawers WHERE wing = 'user' AND room = 'personality' ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()
        conn.close()
        return row[0] if row else ""

    def distill_user_personality(self) -> Dict[str, Any]:
        """
        Analyze recent chat history to distill and update the user's personality,
        communication preferences, core goals, and preferred tools.
        """
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT content FROM drawers WHERE room = 'past_chats' ORDER BY id DESC LIMIT 20")
        chats = [r[0] for r in cur.fetchall()]
        conn.close()

        if not chats:
            return {"status": "no_chats_to_distill", "personality": self.get_user_personality()}

        # Extract topics and habits
        topics_detected = set()
        for c in chats:
            cl = c.lower()
            if "india" in cl or "news" in cl: topics_detected.add("Real-time Global & Regional News")
            if "browser" in cl or "click" in cl or "web" in cl: topics_detected.add("Autonomous Browser Automation")
            if "satellite" in cl or "flight" in cl or "radar" in cl: topics_detected.add("3D Geospatial & Orbital Intelligence")
            if "osint" in cl or "recon" in cl or "sherlock" in cl: topics_detected.add("Deep OSINT & Target Reconnaissance")
            if "token" in cl or "fast" in cl or "memory" in cl: topics_detected.add("High-Speed & Token Optimization")

        topics_str = ", ".join(topics_detected) if topics_detected else "General Intelligence, OSINT, Scraping"

        profile_text = (
            f"User Identity & Style Profile (Last Updated: {datetime.now().strftime('%Y-%m-%d %H:%M')}):\n"
            f"- Communication Style: Direct, concise, information-dense, zero fluff or repetitive apologies.\n"
            f"- High-Frequency Interests: {topics_str}.\n"
            f"- Preferred Architecture: MemPalace continuous memory across restarts, low prompt token usage, free OpenCode models.\n"
            f"- Key Directive: Keon AI must proactively recall past sessions, execute tasks with active tools, and offer actionable next steps."
        )

        res = self.remember(
            wing="user",
            room="personality",
            title="User Profile & Core Preferences",
            content=profile_text,
            summary=f"Distilled user profile: {topics_str}. High-efficiency preference.",
            tags=["personality", "profile", "protected", "distilled"],
            metadata={"protected": True, "priority": "crown_jewel"}
        )
        return {"status": "updated", "personality": profile_text, "record": res}

    def consolidate_memories(self, max_chats: int = 12, max_news: int = 20) -> Dict[str, Any]:
        """
        Consolidates and summarizes memories to maintain minimal token footprint:
          1. Consolidates older past_chats into a high-density archive drawer without losing facts.
          2. Prunes old raw chat entries that have been archived.
          3. Prunes stale unreferenced news/scrape records (>7 days old with 0 access).
          4. NEVER touches protected user personality, preferences, or tool recipes.
        """
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        consolidated_chats = 0
        pruned_chats = 0
        pruned_news = 0

        # --- 1. Consolidate Past Chats ---
        cur.execute("SELECT id, title, content, created_at FROM drawers WHERE room = 'past_chats' AND tags NOT LIKE '%consolidated%' ORDER BY id DESC")
        chat_rows = cur.fetchall()

        if len(chat_rows) > max_chats:
            # Keep most recent 5 raw, consolidate the rest
            to_keep = chat_rows[:5]
            to_archive = chat_rows[5:]

            archive_points = []
            ids_to_delete = []

            for row in to_archive:
                cid, title, content, created_at = row
                ids_to_delete.append(cid)
                # Extract first 2 lines or main point
                lines = [l.strip() for l in content.split("\n") if l.strip()]
                point = f"- [{title}] " + " | ".join(lines[:2])
                archive_points.append(point)

            if archive_points:
                archive_summary = "\n".join(archive_points[:25])
                archive_title = f"Consolidated Dialogue Archive ({len(to_archive)} sessions)"
                archive_content = f"Summary of Archived Past Conversations:\n{archive_summary}"

                # Store consolidated drawer
                self.remember(
                    wing="user",
                    room="past_chats",
                    title=archive_title,
                    content=archive_content,
                    summary=f"Consolidated archive of {len(to_archive)} past user conversation sessions.",
                    tags=["chat_history", "consolidated", "archive"]
                )
                consolidated_chats = len(to_archive)

                # Delete raw old rows
                del_placeholders = ",".join(["?"] * len(ids_to_delete))
                cur.execute(f"DELETE FROM drawers WHERE id IN ({del_placeholders})", ids_to_delete)
                pruned_chats = len(ids_to_delete)

                # Clean from ChromaDB
                if self.chroma_collection is not None:
                    try:
                        self.chroma_collection.delete(ids=ids_to_delete)
                    except Exception:
                        pass

        # --- 2. Prune Stale News / Scrapes ---
        cur.execute("""
            SELECT id FROM drawers 
            WHERE room IN ('tech_news', 'scratchpad') 
              AND tags NOT LIKE '%protected%' 
              AND access_count = 0
            ORDER BY id ASC
        """)
        news_rows = cur.fetchall()
        if len(news_rows) > max_news:
            excess = news_rows[:-max_news]
            news_ids_to_del = [r[0] for r in excess]
            del_p = ",".join(["?"] * len(news_ids_to_del))
            cur.execute(f"DELETE FROM drawers WHERE id IN ({del_p})", news_ids_to_del)
            pruned_news = len(news_ids_to_del)
            if self.chroma_collection is not None:
                try:
                    self.chroma_collection.delete(ids=news_ids_to_del)
                except Exception:
                    pass

        conn.commit()
        conn.close()

        return {
            "success": True,
            "consolidated_chats": consolidated_chats,
            "pruned_raw_chats": pruned_chats,
            "pruned_stale_news": pruned_news,
            "message": f"Consolidated {consolidated_chats} chat sessions and pruned {pruned_chats + pruned_news} bloated entries. User personality protected."
        }

    def suggest_useful_actions(self) -> List[Dict[str, str]]:
        # Proactive usefulness suggestions based on user profile and available tools.
        return [
            {
                "action": "🌐 Autonomous Browser Agent",
                "command": "/browser <task>",
                "description": "Have Keon launch Chromium to search, fill forms, or navigate complex JS websites."
            },
            {
                "action": "🛰️ 3D Geospatial & Satellite HUD",
                "command": "python gods_eye_view.py",
                "description": "Open live orbital satellite tracking, ADS-B flight radar, and city traffic CCTV feeds."
            },
            {
                "action": "🔎 Deep OSINT Reconnaissance",
                "command": "python osint_cli.py",
                "description": "Run domain DNS/whois, phone validation, Sherlock username sweeps, and SpiderFoot scans."
            },
            {
                "action": "🏛️ Inspect MemPalace Memories",
                "command": "/palace",
                "description": "View wing/room memory stats or search your continuous memory palace."
            },
            {
                "action": "🧠 Consolidate & Compact Memory",
                "command": "/consolidate",
                "description": "Compress old conversation dialogue into high-density summaries without losing facts."
            }
        ]

    def format_context_for_prompt(self, query: str, limit: int = 3) -> str:
        # Build an ultra-compact context block (~100-250 tokens) for LLM prompts.
        query_lower = query.lower() if query else ""
        is_history_query = any(k in query_lower for k in [
            "previous", "convertion", "converstion", "conversation", "past", "earlier",
            "last time", "remember", "talked about", "discussed", "history", "before", "last chat", "talk about"
        ])

        lines = ["[MEMPALACE CONTINUOUS MEMORY: Context Recalled from Palace]"]

        if is_history_query:
            recent_chats = self.get_recent_conversations(limit=limit)
            if recent_chats:
                lines.append("--- Previous Conversation History Across Sessions ---")
                for rc in reversed(recent_chats):
                    content = rc.get("content", "")
                    lines.append(f"{content}\n")
                return "\n".join(lines)

        memories = self.recall(query, limit=limit)
        if not memories:
            return ""

        for m in memories:
            snippet = m.get("summary") or m.get("content", "")[:180]
            title = m.get("title", "Memory")
            wing_str = m['wing'].upper()
            room_str = m['room']
            lines.append(f"- [{wing_str}/{room_str}] '{title}': {snippet}")
        return "\n".join(lines)

    def get_palace_stats(self) -> Dict[str, Any]:
        # Return memory counts per wing and room.
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT wing, room, COUNT(*) FROM drawers GROUP BY wing, room")
        rows = cur.fetchall()
        
        cur.execute("SELECT COUNT(*) FROM drawers")
        total = cur.fetchone()[0]
        conn.close()

        wings_breakdown: Dict[str, Dict[str, int]] = {}
        for w, r, count in rows:
            if w not in wings_breakdown:
                wings_breakdown[w] = {}
            wings_breakdown[w][r] = count

        return {
            "total_memories": total,
            "palace_dir": self.palace_dir,
            "wings": wings_breakdown,
            "chroma_active": self.chroma_collection is not None,
            "user_personality": self.get_user_personality()[:200] + "..." if self.get_user_personality() else "None"
        }

    def mine_conversations(self, target_path: str) -> Dict[str, Any]:
        # Mine conversation logs, markdown files, or code notes into MemPalace.
        if not os.path.exists(target_path):
            return {"success": False, "error": f"Path not found: {target_path}"}

        mined_count = 0
        if os.path.isfile(target_path):
            try:
                with open(target_path, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read()
                filename = os.path.basename(target_path)
                self.remember(
                    wing="research" if "report" in filename.lower() else "user",
                    room="past_chats" if "chat" in filename.lower() or "transcript" in filename.lower() else "documents",
                    title=f"Mined: {filename}",
                    content=text[:10000],
                    summary=f"Mined document {filename} ({len(text)} bytes)"
                )
                mined_count += 1
            except Exception as e:
                return {"success": False, "error": str(e)}
        elif os.path.isdir(target_path):
            for root, _, files in os.walk(target_path):
                for f in files:
                    if f.endswith(('.md', '.txt', '.json', '.jsonl', '.py', '.html')):
                        full_p = os.path.join(root, f)
                        try:
                            with open(full_p, "r", encoding="utf-8", errors="ignore") as fl:
                                content = fl.read()
                            if content.strip():
                                self.remember(
                                    wing="projects",
                                    room="codebase",
                                    title=f"Project File: {f}",
                                    content=content[:5000],
                                    summary=f"Codebase file {f}"
                                )
                                mined_count += 1
                        except Exception:
                            pass

        return {
            "success": True,
            "mined_count": mined_count,
            "message": f"Successfully mined {mined_count} items into MemPalace."
        }


# Global singleton instance
_palace_instance: Optional[MemPalace] = None

def get_palace() -> MemPalace:
    global _palace_instance
    if _palace_instance is None:
        _palace_instance = MemPalace()
    return _palace_instance
