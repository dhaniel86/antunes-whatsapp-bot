import os
import re
import sqlite3
from datetime import datetime
from typing import Any

from app.config import Config, get_brasilia_now

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None


VALID_STATUSES = {
    "nova": "Nova solicitação",
    "em_atendimento": "Em atendimento",
    "cotacao_enviada": "Cotação enviada",
    "concluida": "Concluída",
    "arquivada": "Arquivada",
}


def normalize_phone(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def now_iso() -> str:
    return get_brasilia_now().strftime("%Y-%m-%d %H:%M:%S")


class Database:
    """Camada de persistência compatível com PostgreSQL (Render) e SQLite (local)."""

    def __init__(self, database_url: str | None = None, sqlite_path: str | None = None):
        self.database_url = (database_url if database_url is not None else Config.DATABASE_URL).strip()
        self.sqlite_path = sqlite_path or Config.SQLITE_PATH
        self.is_postgres = bool(self.database_url and self.database_url.startswith(("postgres://", "postgresql://")))

        if self.is_postgres and psycopg is None:
            raise RuntimeError(
                "DATABASE_URL aponta para PostgreSQL, mas o pacote 'psycopg' não está instalado."
            )

        if not self.is_postgres:
            os.makedirs(os.path.dirname(self.sqlite_path), exist_ok=True)

        self.init_schema()

    def _connect(self):
        if self.is_postgres:
            url = self.database_url.replace("postgres://", "postgresql://", 1)
            return psycopg.connect(url, row_factory=dict_row)
        conn = sqlite3.connect(self.sqlite_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _adapt(self, sql: str) -> str:
        if self.is_postgres:
            return sql.replace("?", "%s")
        return sql

    def _execute(self, sql: str, params: tuple = (), fetch: str | None = None):
        query = self._adapt(sql)
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute(query, params)
            result = None
            if fetch == "one":
                row = cur.fetchone()
                result = dict(row) if row is not None else None
            elif fetch == "all":
                rows = cur.fetchall()
                result = [dict(r) for r in rows]
            conn.commit()
            return result
        finally:
            conn.close()

    def init_schema(self):
        id_col = "SERIAL PRIMARY KEY" if self.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        self._execute(
            f"""
            CREATE TABLE IF NOT EXISTS conversations (
                id {id_col},
                phone TEXT UNIQUE NOT NULL,
                contact_name TEXT DEFAULT '',
                mode TEXT NOT NULL DEFAULT 'ai',
                status TEXT NOT NULL DEFAULT 'nova',
                needs_attention INTEGER NOT NULL DEFAULT 0,
                handoff_reason TEXT DEFAULT '',
                alert_sent_at TEXT DEFAULT '',
                lead_nome TEXT DEFAULT '',
                lead_empresa TEXT DEFAULT '',
                lead_segmento TEXT DEFAULT '',
                lead_quantidade_ton TEXT DEFAULT '',
                lead_modalidade TEXT DEFAULT '',
                lead_cidade TEXT DEFAULT '',
                lead_prazo TEXT DEFAULT '',
                lead_observacoes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        self._execute(
            f"""
            CREATE TABLE IF NOT EXISTS messages (
                id {id_col},
                conversation_id INTEGER NOT NULL,
                wamid TEXT UNIQUE,
                direction TEXT NOT NULL,
                sender_type TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations (id)
            )
            """
        )

    def get_or_create_conversation(self, phone: str, contact_name: str = "") -> dict[str, Any]:
        clean_phone = normalize_phone(phone)
        existing = self._execute(
            "SELECT * FROM conversations WHERE phone = ?",
            (clean_phone,),
            fetch="one",
        )
        if existing:
            if contact_name and not existing.get("contact_name"):
                self._execute(
                    "UPDATE conversations SET contact_name = ?, updated_at = ? WHERE id = ?",
                    (contact_name, now_iso(), existing["id"]),
                )
                existing["contact_name"] = contact_name
            return existing

        ts = now_iso()
        self._execute(
            """
            INSERT INTO conversations (phone, contact_name, mode, status, needs_attention, created_at, updated_at)
            VALUES (?, ?, 'ai', 'nova', 0, ?, ?)
            """,
            (clean_phone, contact_name or "", ts, ts),
        )
        return self._execute(
            "SELECT * FROM conversations WHERE phone = ?",
            (clean_phone,),
            fetch="one",
        )

    def get_conversation_by_id(self, conversation_id: int) -> dict[str, Any] | None:
        return self._execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
            fetch="one",
        )

    def message_exists(self, wamid: str) -> bool:
        if not wamid:
            return False
        row = self._execute("SELECT id FROM messages WHERE wamid = ?", (wamid,), fetch="one")
        return row is not None

    def add_message(
        self,
        conversation_id: int,
        direction: str,
        sender_type: str,
        body: str,
        wamid: str | None = None,
    ) -> bool:
        """Salva mensagem; retorna False se wamid duplicado."""
        if wamid and self.message_exists(wamid):
            return False
        ts = now_iso()
        self._execute(
            """
            INSERT INTO messages (conversation_id, wamid, direction, sender_type, body, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (conversation_id, wamid, direction, sender_type, body, ts),
        )
        self._execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (ts, conversation_id),
        )
        return True

    def get_messages(self, conversation_id: int, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._execute(
            """
            SELECT * FROM messages
            WHERE conversation_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (conversation_id, limit),
            fetch="all",
        )
        return list(reversed(rows or []))

    def update_lead_fields(self, conversation_id: int, extracted: dict[str, Any]) -> dict[str, Any]:
        """Mescla dados extraídos pela IA sem apagar informações já coletadas anteriormente."""
        conv = self.get_conversation_by_id(conversation_id)
        if not conv or not extracted:
            return conv

        field_map = {
            "nome": "lead_nome",
            "empresa": "lead_empresa",
            "segmento": "lead_segmento",
            "quantidade_ton": "lead_quantidade_ton",
            "modalidade_frete": "lead_modalidade",
            "cidade_destino": "lead_cidade",
            "prazo": "lead_prazo",
            "observacoes": "lead_observacoes",
        }

        updates = {}
        for src_key, col in field_map.items():
            val = str(extracted.get(src_key) or "").strip()
            if val:
                updates[col] = val

        if not updates:
            return conv

        updates["updated_at"] = now_iso()
        set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
        params = tuple(updates.values()) + (conversation_id,)
        self._execute(f"UPDATE conversations SET {set_clause} WHERE id = ?", params)
        return self.get_conversation_by_id(conversation_id)

    def mark_handoff(self, conversation_id: int, reason: str, pause_ai: bool = False):
        ts = now_iso()
        if pause_ai:
            self._execute(
                """
                UPDATE conversations
                SET needs_attention = 1, handoff_reason = ?, mode = 'human', updated_at = ?
                WHERE id = ?
                """,
                (reason, ts, conversation_id),
            )
        else:
            self._execute(
                """
                UPDATE conversations
                SET needs_attention = 1, handoff_reason = ?, updated_at = ?
                WHERE id = ?
                """,
                (reason, ts, conversation_id),
            )

    def mark_alert_sent(self, conversation_id: int):
        self._execute(
            "UPDATE conversations SET alert_sent_at = ? WHERE id = ?",
            (now_iso(), conversation_id),
        )

    def set_mode(self, conversation_id: int, mode: str):
        if mode not in ("ai", "human"):
            return
        self._execute(
            "UPDATE conversations SET mode = ?, updated_at = ? WHERE id = ?",
            (mode, now_iso(), conversation_id),
        )

    def set_status(self, conversation_id: int, status: str, clear_attention: bool = False):
        if status not in VALID_STATUSES:
            return
        if clear_attention or status in ("cotacao_enviada", "concluida", "arquivada"):
            self._execute(
                "UPDATE conversations SET status = ?, needs_attention = 0, updated_at = ? WHERE id = ?",
                (status, now_iso(), conversation_id),
            )
        else:
            self._execute(
                "UPDATE conversations SET status = ?, updated_at = ? WHERE id = ?",
                (status, now_iso(), conversation_id),
            )

    def list_conversations(self, status_filter: str = "") -> list[dict[str, Any]]:
        if status_filter and status_filter in VALID_STATUSES:
            rows = self._execute(
                """
                SELECT c.*,
                  (SELECT body FROM messages m WHERE m.conversation_id = c.id ORDER BY m.id DESC LIMIT 1) AS last_message
                FROM conversations c
                WHERE c.status = ?
                ORDER BY c.needs_attention DESC, c.updated_at DESC
                """,
                (status_filter,),
                fetch="all",
            )
        else:
            rows = self._execute(
                """
                SELECT c.*,
                  (SELECT body FROM messages m WHERE m.conversation_id = c.id ORDER BY m.id DESC LIMIT 1) AS last_message
                FROM conversations c
                WHERE c.status != 'arquivada'
                ORDER BY c.needs_attention DESC, c.updated_at DESC
                """,
                fetch="all",
            )
        return rows or []

    def get_stats(self) -> dict[str, int]:
        today_prefix = get_brasilia_now().strftime("%Y-%m-%d") + "%"
        total_active = self._execute(
            "SELECT COUNT(*) AS n FROM conversations WHERE status != 'arquivada'",
            fetch="one",
        )["n"]
        pending_attention = self._execute(
            "SELECT COUNT(*) AS n FROM conversations WHERE needs_attention = 1 AND status != 'arquivada'",
            fetch="one",
        )["n"]
        new_requests = self._execute(
            "SELECT COUNT(*) AS n FROM conversations WHERE status = 'nova'",
            fetch="one",
        )["n"]
        today_convs = self._execute(
            "SELECT COUNT(*) AS n FROM conversations WHERE updated_at LIKE ?",
            (today_prefix,),
            fetch="one",
        )["n"]
        return {
            "total_active": int(total_active),
            "pending_attention": int(pending_attention),
            "new_requests": int(new_requests),
            "today_convs": int(today_convs),
        }
