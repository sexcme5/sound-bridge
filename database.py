from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import config
from demo_assets import generate_cover_png, generate_demo_wav
from qc_validator import inspect_audio_file, inspect_image_file, validate_release_qc


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        algo, salt, expected_hex = stored.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


class Database:
    def __init__(self, db_path: Path = config.DB_PATH, upload_dir: Path = config.UPLOAD_DIR) -> None:
        self.db_path = db_path
        self.upload_dir = upload_dir
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tenants (
                    instance_id TEXT PRIMARY KEY,
                    site_name TEXT NOT NULL DEFAULT 'My Wix Music Site',
                    plan_id TEXT NOT NULL DEFAULT 'label',
                    credits INTEGER NOT NULL DEFAULT 3,
                    dsp_adapter TEXT NOT NULL DEFAULT 'sandbox',
                    wix_access_token TEXT DEFAULT '',
                    wix_refresh_token TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS artists (
                    id TEXT PRIMARY KEY,
                    instance_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    genre TEXT NOT NULL DEFAULT 'Pop',
                    bio TEXT DEFAULT '',
                    spotify_url TEXT DEFAULT '',
                    apple_music_url TEXT DEFAULT '',
                    instagram_handle TEXT DEFAULT '',
                    avatar_color TEXT DEFAULT '#116DFF',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (instance_id) REFERENCES tenants(instance_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS releases (
                    id TEXT PRIMARY KEY,
                    instance_id TEXT NOT NULL,
                    artist_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    release_type TEXT NOT NULL DEFAULT 'single',
                    genre TEXT NOT NULL DEFAULT 'Pop',
                    subgenre TEXT DEFAULT '',
                    language TEXT NOT NULL DEFAULT 'en',
                    record_label TEXT DEFAULT 'Independent',
                    release_date TEXT NOT NULL,
                    upc TEXT DEFAULT '',
                    explicit INTEGER NOT NULL DEFAULT 0,
                    territories TEXT NOT NULL DEFAULT 'Worldwide',
                    status TEXT NOT NULL DEFAULT 'draft',
                    dsps_json TEXT NOT NULL DEFAULT '[]',
                    dsp_links_json TEXT NOT NULL DEFAULT '{}',
                    cover_filename TEXT DEFAULT '',
                    cover_url TEXT DEFAULT '',
                    artwork_meta_json TEXT NOT NULL DEFAULT '{}',
                    qc_report_json TEXT NOT NULL DEFAULT '{}',
                    adapter_used TEXT DEFAULT '',
                    external_delivery_id TEXT DEFAULT '',
                    review_notes TEXT DEFAULT '',
                    widget_slug TEXT DEFAULT '',
                    presave_enabled INTEGER NOT NULL DEFAULT 1,
                    presave_count INTEGER NOT NULL DEFAULT 0,
                    smartlink_clicks INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (instance_id) REFERENCES tenants(instance_id) ON DELETE CASCADE,
                    FOREIGN KEY (artist_id) REFERENCES artists(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS tracks (
                    id TEXT PRIMARY KEY,
                    release_id TEXT NOT NULL,
                    track_number INTEGER NOT NULL DEFAULT 1,
                    title TEXT NOT NULL,
                    artist_name TEXT DEFAULT '',
                    featured_artists TEXT DEFAULT '',
                    isrc TEXT DEFAULT '',
                    explicit INTEGER NOT NULL DEFAULT 0,
                    duration_sec REAL NOT NULL DEFAULT 0,
                    audio_filename TEXT DEFAULT '',
                    audio_url TEXT DEFAULT '',
                    audio_meta_json TEXT NOT NULL DEFAULT '{}',
                    preview_start_sec INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (release_id) REFERENCES releases(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS royalty_splits (
                    id TEXT PRIMARY KEY,
                    release_id TEXT NOT NULL,
                    collaborator_name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'Primary Artist',
                    percentage REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'accepted',
                    FOREIGN KEY (release_id) REFERENCES releases(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS royalty_entries (
                    id TEXT PRIMARY KEY,
                    instance_id TEXT NOT NULL,
                    release_id TEXT NOT NULL,
                    dsp TEXT NOT NULL,
                    period TEXT NOT NULL,
                    streams INTEGER NOT NULL DEFAULT 0,
                    gross_usd REAL NOT NULL DEFAULT 0,
                    commission_usd REAL NOT NULL DEFAULT 0,
                    net_usd REAL NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (instance_id) REFERENCES tenants(instance_id) ON DELETE CASCADE,
                    FOREIGN KEY (release_id) REFERENCES releases(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS payouts (
                    id TEXT PRIMARY KEY,
                    instance_id TEXT NOT NULL,
                    recipient_name TEXT NOT NULL,
                    recipient_email TEXT NOT NULL,
                    amount_usd REAL NOT NULL,
                    method TEXT NOT NULL DEFAULT 'Bank Transfer (ACH)',
                    status TEXT NOT NULL DEFAULT 'paid',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (instance_id) REFERENCES tenants(instance_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS presaves (
                    id TEXT PRIMARY KEY,
                    instance_id TEXT NOT NULL,
                    release_id TEXT NOT NULL,
                    fan_email TEXT NOT NULL,
                    fan_name TEXT DEFAULT '',
                    preferred_dsp TEXT NOT NULL DEFAULT 'spotify',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (instance_id) REFERENCES tenants(instance_id) ON DELETE CASCADE,
                    FOREIGN KEY (release_id) REFERENCES releases(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS widget_configs (
                    instance_id TEXT PRIMARY KEY,
                    release_id TEXT DEFAULT '',
                    theme TEXT NOT NULL DEFAULT 'dark',
                    accent_color TEXT NOT NULL DEFAULT '#116DFF',
                    layout TEXT NOT NULL DEFAULT 'card',
                    show_audio_preview INTEGER NOT NULL DEFAULT 1,
                    show_countdown INTEGER NOT NULL DEFAULT 1,
                    show_presave_form INTEGER NOT NULL DEFAULT 1,
                    cta_text TEXT NOT NULL DEFAULT 'Listen & Pre-Save Now',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (instance_id) REFERENCES tenants(instance_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS webhook_events (
                    id TEXT PRIMARY KEY,
                    instance_id TEXT DEFAULT '',
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    received_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS portal_accounts (
                    id TEXT PRIMARY KEY,
                    instance_id TEXT NOT NULL,
                    artist_id TEXT NOT NULL,
                    email TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(instance_id, email),
                    FOREIGN KEY (instance_id) REFERENCES tenants(instance_id) ON DELETE CASCADE,
                    FOREIGN KEY (artist_id) REFERENCES artists(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS portal_sessions (
                    token TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    instance_id TEXT NOT NULL,
                    artist_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (account_id) REFERENCES portal_accounts(id) ON DELETE CASCADE
                );
                """
            )

    # ---- Tenant management ----
    def ensure_tenant(self, instance_id: str, plan_id: Optional[str] = None) -> Dict[str, Any]:
        now = _now_iso()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM tenants WHERE instance_id = ?", (instance_id,)).fetchone()
            if not row:
                default_plan = plan_id or ("label" if instance_id == "demo-wix-site" else "free")
                conn.execute(
                    """
                    INSERT INTO tenants (instance_id, site_name, plan_id, credits, dsp_adapter, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (instance_id, "Nova Wave Records (Wix)", default_plan, 3, config.DEFAULT_DSP_ADAPTER, now, now),
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO widget_configs (instance_id, updated_at)
                    VALUES (?, ?)
                    """,
                    (instance_id, now),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM tenants WHERE instance_id = ?", (instance_id,)).fetchone()
            elif plan_id and row["plan_id"] != plan_id:
                conn.execute(
                    "UPDATE tenants SET plan_id = ?, updated_at = ? WHERE instance_id = ?",
                    (plan_id, now, instance_id),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM tenants WHERE instance_id = ?", (instance_id,)).fetchone()
            return dict(row)

    def update_tenant(self, instance_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        self.ensure_tenant(instance_id)
        allowed = {"site_name", "plan_id", "credits", "dsp_adapter", "wix_access_token", "wix_refresh_token"}
        fields = {k: v for k, v in updates.items() if k in allowed}
        if not fields:
            return self.ensure_tenant(instance_id)
        fields["updated_at"] = _now_iso()
        set_clause = ", ".join(f"{k} = ?" for k in fields)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE tenants SET {set_clause} WHERE instance_id = ?",
                (*fields.values(), instance_id),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM tenants WHERE instance_id = ?", (instance_id,)).fetchone()
            return dict(row)

    def delete_tenant(self, instance_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM tenants WHERE instance_id = ?", (instance_id,))
            conn.commit()
            return cur.rowcount > 0

    def delete_presaves_by_email(self, instance_id: str, email: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM presaves WHERE instance_id = ? AND LOWER(fan_email) = LOWER(?)",
                (instance_id, email.strip()),
            )
            conn.commit()
            return cur.rowcount

    # ---- Artists ----
    def list_artists(self, instance_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT a.*,
                       (SELECT COUNT(*) FROM releases r WHERE r.artist_id = a.id) AS release_count
                FROM artists a
                WHERE a.instance_id = ?
                ORDER BY a.created_at ASC
                """,
                (instance_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_artist(self, instance_id: str, artist_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM artists WHERE instance_id = ? AND id = ?",
                (instance_id, artist_id),
            ).fetchone()
            return dict(row) if row else None

    def create_artist(self, instance_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        artist_id = _new_id("art")
        now = _now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO artists (id, instance_id, name, genre, bio, spotify_url, apple_music_url, instagram_handle, avatar_color, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    artist_id,
                    instance_id,
                    (data.get("name") or "New Artist").strip(),
                    (data.get("genre") or "Pop").strip(),
                    (data.get("bio") or "").strip(),
                    (data.get("spotify_url") or "").strip(),
                    (data.get("apple_music_url") or "").strip(),
                    (data.get("instagram_handle") or "").strip(),
                    (data.get("avatar_color") or "#116DFF").strip(),
                    now,
                ),
            )
            conn.commit()
        return self.get_artist(instance_id, artist_id) or {}

    def delete_artist(self, instance_id: str, artist_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM artists WHERE instance_id = ? AND id = ?",
                (instance_id, artist_id),
            )
            conn.commit()
            return cur.rowcount > 0

    # ---- Releases ----
    def _hydrate_release(self, conn: sqlite3.Connection, row: sqlite3.Row) -> Dict[str, Any]:
        rel = dict(row)
        rel["explicit"] = bool(rel.get("explicit"))
        rel["presave_enabled"] = bool(rel.get("presave_enabled"))
        rel["dsps"] = json.loads(rel.pop("dsps_json", "[]") or "[]")
        rel["dsp_links"] = json.loads(rel.pop("dsp_links_json", "{}") or "{}")
        rel["artwork_meta"] = json.loads(rel.pop("artwork_meta_json", "{}") or "{}")
        rel["qc_report"] = json.loads(rel.pop("qc_report_json", "{}") or "{}")

        artist = conn.execute("SELECT name, genre, avatar_color FROM artists WHERE id = ?", (rel["artist_id"],)).fetchone()
        rel["artist_name"] = artist["name"] if artist else "Unknown Artist"
        rel["artist_color"] = artist["avatar_color"] if artist else "#116DFF"

        track_rows = conn.execute(
            "SELECT * FROM tracks WHERE release_id = ? ORDER BY track_number ASC",
            (rel["id"],),
        ).fetchall()
        tracks = []
        for tr in track_rows:
            td = dict(tr)
            td["explicit"] = bool(td.get("explicit"))
            td["audio_meta"] = json.loads(td.pop("audio_meta_json", "{}") or "{}")
            tracks.append(td)
        rel["tracks"] = tracks

        split_rows = conn.execute(
            "SELECT * FROM royalty_splits WHERE release_id = ?",
            (rel["id"],),
        ).fetchall()
        rel["splits"] = [dict(s) for s in split_rows]

        stats = conn.execute(
            "SELECT COALESCE(SUM(streams), 0) AS total_streams, COALESCE(SUM(net_usd), 0) AS total_net_usd FROM royalty_entries WHERE release_id = ?",
            (rel["id"],),
        ).fetchone()
        rel["total_streams"] = int(stats["total_streams"]) if stats else 0
        rel["total_net_usd"] = round(float(stats["total_net_usd"]), 2) if stats else 0.0
        return rel

    def list_releases(self, instance_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM releases WHERE instance_id = ? AND status = ? ORDER BY updated_at DESC",
                    (instance_id, status),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM releases WHERE instance_id = ? ORDER BY updated_at DESC",
                    (instance_id,),
                ).fetchall()
            return [self._hydrate_release(conn, r) for r in rows]

    def get_release(self, instance_id: str, release_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM releases WHERE instance_id = ? AND id = ?",
                (instance_id, release_id),
            ).fetchone()
            return self._hydrate_release(conn, row) if row else None

    def get_release_public(self, release_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM releases WHERE id = ?", (release_id,)).fetchone()
            return self._hydrate_release(conn, row) if row else None

    def create_or_update_release(
        self,
        instance_id: str,
        data: Dict[str, Any],
        release_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        now = _now_iso()
        rid = release_id or _new_id("rel")

        cover_filename = (data.get("cover_filename") or "").strip()
        cover_url = (data.get("cover_url") or "").strip()
        if cover_filename and not cover_url:
            cover_url = f"/uploads/{cover_filename}"

        artwork_meta = data.get("artwork_meta") or {}
        if cover_filename and (self.upload_dir / cover_filename).exists():
            artwork_meta = inspect_image_file(self.upload_dir / cover_filename)

        tracks_in = data.get("tracks") or []
        splits_in = data.get("splits") or []

        with self._connect() as conn:
            artist_id = (data.get("artist_id") or "").strip()
            if not artist_id:
                first_artist = conn.execute(
                    "SELECT id FROM artists WHERE instance_id = ? LIMIT 1", (instance_id,)
                ).fetchone()
                artist_id = first_artist["id"] if first_artist else ""

        if not artist_id:
            new_artist_name = (data.get("artist_name") or "My Artist").strip() or "My Artist"
            created_art = self.create_artist(
                instance_id,
                {"name": new_artist_name, "genre": (data.get("genre") or "Pop").strip()},
            )
            artist_id = created_art["id"]

        with self._connect() as conn:
            artist_row = conn.execute("SELECT name FROM artists WHERE id = ?", (artist_id,)).fetchone()
            artist_name = artist_row["name"] if artist_row else ""

            # Build normalized track objects for QC
            norm_tracks = []
            for idx, t in enumerate(tracks_in, start=1):
                afn = (t.get("audio_filename") or "").strip()
                aurl = (t.get("audio_url") or "").strip()
                if afn and not aurl:
                    aurl = f"/uploads/{afn}"
                ameta = t.get("audio_meta") or {}
                dur = float(t.get("duration_sec") or 0)
                if afn and (self.upload_dir / afn).exists():
                    ameta = inspect_audio_file(self.upload_dir / afn)
                    if ameta.get("duration_sec"):
                        dur = float(ameta["duration_sec"])
                norm_tracks.append(
                    {
                        "id": t.get("id") or _new_id("trk"),
                        "track_number": idx,
                        "title": (t.get("title") or "").strip(),
                        "artist_name": (t.get("artist_name") or artist_name).strip(),
                        "featured_artists": (t.get("featured_artists") or "").strip(),
                        "isrc": (t.get("isrc") or "").strip().upper(),
                        "explicit": bool(t.get("explicit")),
                        "duration_sec": dur,
                        "audio_filename": afn,
                        "audio_url": aurl,
                        "audio_meta": ameta,
                        "preview_start_sec": int(t.get("preview_start_sec") or 0),
                    }
                )

            norm_splits = [
                {
                    "id": s.get("id") or _new_id("spl"),
                    "collaborator_name": (s.get("collaborator_name") or "").strip(),
                    "email": (s.get("email") or "").strip(),
                    "role": (s.get("role") or "Collaborator").strip(),
                    "percentage": float(s.get("percentage") or 0),
                    "status": s.get("status") or "accepted",
                }
                for s in splits_in
                if (s.get("collaborator_name") or "").strip()
            ]

            release_payload = {
                "id": rid,
                "artist_id": artist_id,
                "artist_name": artist_name,
                "title": (data.get("title") or "").strip(),
                "release_type": (data.get("release_type") or "single").lower(),
                "genre": (data.get("genre") or "Pop").strip(),
                "subgenre": (data.get("subgenre") or "").strip(),
                "language": (data.get("language") or "en").strip(),
                "record_label": (data.get("record_label") or "Independent").strip(),
                "release_date": (data.get("release_date") or "").strip(),
                "upc": (data.get("upc") or "").strip(),
                "explicit": bool(data.get("explicit")),
                "territories": (data.get("territories") or "Worldwide").strip(),
                "dsps": data.get("dsps") or [],
                "cover_filename": cover_filename,
                "cover_url": cover_url,
                "artwork_meta": artwork_meta,
            }

            qc_report = validate_release_qc(release_payload, norm_tracks, norm_splits, self.upload_dir)

            existing = conn.execute(
                "SELECT id, status, dsp_links_json, adapter_used, external_delivery_id, review_notes, presave_count, smartlink_clicks FROM releases WHERE instance_id = ? AND id = ?",
                (instance_id, rid),
            ).fetchone()

            if existing:
                conn.execute(
                    """
                    UPDATE releases SET
                        artist_id = ?, title = ?, release_type = ?, genre = ?, subgenre = ?,
                        language = ?, record_label = ?, release_date = ?, upc = ?, explicit = ?,
                        territories = ?, dsps_json = ?, cover_filename = ?, cover_url = ?,
                        artwork_meta_json = ?, qc_report_json = ?, presave_enabled = ?, updated_at = ?
                    WHERE instance_id = ? AND id = ?
                    """,
                    (
                        artist_id,
                        release_payload["title"],
                        release_payload["release_type"],
                        release_payload["genre"],
                        release_payload["subgenre"],
                        release_payload["language"],
                        release_payload["record_label"],
                        release_payload["release_date"],
                        release_payload["upc"],
                        int(release_payload["explicit"]),
                        release_payload["territories"],
                        json.dumps(release_payload["dsps"]),
                        cover_filename,
                        cover_url,
                        json.dumps(artwork_meta),
                        json.dumps(qc_report),
                        int(data.get("presave_enabled", True)),
                        now,
                        instance_id,
                        rid,
                    ),
                )
                conn.execute("DELETE FROM tracks WHERE release_id = ?", (rid,))
                conn.execute("DELETE FROM royalty_splits WHERE release_id = ?", (rid,))
            else:
                conn.execute(
                    """
                    INSERT INTO releases (
                        id, instance_id, artist_id, title, release_type, genre, subgenre,
                        language, record_label, release_date, upc, explicit, territories,
                        status, dsps_json, dsp_links_json, cover_filename, cover_url,
                        artwork_meta_json, qc_report_json, widget_slug, presave_enabled,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, '{}', ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rid,
                        instance_id,
                        artist_id,
                        release_payload["title"],
                        release_payload["release_type"],
                        release_payload["genre"],
                        release_payload["subgenre"],
                        release_payload["language"],
                        release_payload["record_label"],
                        release_payload["release_date"],
                        release_payload["upc"],
                        int(release_payload["explicit"]),
                        release_payload["territories"],
                        json.dumps(release_payload["dsps"]),
                        cover_filename,
                        cover_url,
                        json.dumps(artwork_meta),
                        json.dumps(qc_report),
                        rid,
                        int(data.get("presave_enabled", True)),
                        now,
                        now,
                    ),
                )

            for tr in norm_tracks:
                conn.execute(
                    """
                    INSERT INTO tracks (
                        id, release_id, track_number, title, artist_name, featured_artists,
                        isrc, explicit, duration_sec, audio_filename, audio_url, audio_meta_json, preview_start_sec
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        tr["id"],
                        rid,
                        tr["track_number"],
                        tr["title"],
                        tr["artist_name"],
                        tr["featured_artists"],
                        tr["isrc"],
                        int(tr["explicit"]),
                        tr["duration_sec"],
                        tr["audio_filename"],
                        tr["audio_url"],
                        json.dumps(tr["audio_meta"]),
                        tr["preview_start_sec"],
                    ),
                )

            for sp in norm_splits:
                conn.execute(
                    """
                    INSERT INTO royalty_splits (id, release_id, collaborator_name, email, role, percentage, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (sp["id"], rid, sp["collaborator_name"], sp["email"], sp["role"], sp["percentage"], sp["status"]),
                )

            conn.commit()
        return self.get_release(instance_id, rid) or {}

    def update_release_delivery(
        self,
        instance_id: str,
        release_id: str,
        status: str,
        adapter_used: str = "",
        external_delivery_id: str = "",
        upc: str = "",
        dsp_links: Optional[Dict[str, str]] = None,
        track_isrcs: Optional[Dict[str, str]] = None,
        review_notes: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now = _now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM releases WHERE instance_id = ? AND id = ?",
                (instance_id, release_id),
            ).fetchone()
            if not existing:
                return None

            new_upc = upc or existing["upc"]
            new_links = json.dumps(dsp_links) if dsp_links is not None else existing["dsp_links_json"]
            new_adapter = adapter_used or existing["adapter_used"]
            new_ext_id = external_delivery_id or existing["external_delivery_id"]
            new_notes = review_notes if review_notes is not None else existing["review_notes"]

            conn.execute(
                """
                UPDATE releases
                SET status = ?, adapter_used = ?, external_delivery_id = ?, upc = ?,
                    dsp_links_json = ?, review_notes = ?, updated_at = ?
                WHERE instance_id = ? AND id = ?
                """,
                (status, new_adapter, new_ext_id, new_upc, new_links, new_notes, now, instance_id, release_id),
            )
            if track_isrcs:
                for t_id, isrc in track_isrcs.items():
                    conn.execute("UPDATE tracks SET isrc = ? WHERE id = ? AND release_id = ?", (isrc, t_id, release_id))
            conn.commit()
        return self.get_release(instance_id, release_id)

    def delete_release(self, instance_id: str, release_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM releases WHERE instance_id = ? AND id = ?",
                (instance_id, release_id),
            )
            conn.commit()
            return cur.rowcount > 0

    # ---- Royalties & Payouts ----
    def add_royalty_entry(
        self,
        instance_id: str,
        release_id: str,
        dsp: str,
        period: str,
        streams: int,
        gross_usd: float,
    ) -> Dict[str, Any]:
        tenant = self.ensure_tenant(instance_id)
        plan = config.BILLING_PLANS.get(tenant["plan_id"], config.BILLING_PLANS["free"])
        comm_pct = float(plan.get("royalty_commission_pct", 0)) / 100.0
        commission = round(gross_usd * comm_pct, 2)
        net = round(gross_usd - commission, 2)
        eid = _new_id("roy")
        now = _now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO royalty_entries (id, instance_id, release_id, dsp, period, streams, gross_usd, commission_usd, net_usd, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (eid, instance_id, release_id, dsp, period, streams, round(gross_usd, 2), commission, net, now),
            )
            conn.commit()
        return {"id": eid, "streams": streams, "gross_usd": round(gross_usd, 2), "commission_usd": commission, "net_usd": net}

    def get_royalties_summary(self, instance_id: str) -> Dict[str, Any]:
        with self._connect() as conn:
            entries = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT re.*, rel.title AS release_title, a.name AS artist_name
                    FROM royalty_entries re
                    JOIN releases rel ON rel.id = re.release_id
                    JOIN artists a ON a.id = rel.artist_id
                    WHERE re.instance_id = ?
                    ORDER BY re.period DESC, re.streams DESC
                    """,
                    (instance_id,),
                ).fetchall()
            ]
            payouts = [
                dict(p)
                for p in conn.execute(
                    "SELECT * FROM payouts WHERE instance_id = ? ORDER BY created_at DESC",
                    (instance_id,),
                ).fetchall()
            ]

            by_dsp: Dict[str, Dict[str, Any]] = {}
            total_streams = 0
            total_gross = 0.0
            total_commission = 0.0
            total_net = 0.0
            for e in entries:
                total_streams += int(e["streams"])
                total_gross += float(e["gross_usd"])
                total_commission += float(e["commission_usd"])
                total_net += float(e["net_usd"])
                d = by_dsp.setdefault(e["dsp"], {"dsp": e["dsp"], "streams": 0, "net_usd": 0.0})
                d["streams"] += int(e["streams"])
                d["net_usd"] = round(d["net_usd"] + float(e["net_usd"]), 2)

            total_paid = sum(float(p["amount_usd"]) for p in payouts if p["status"] in ("paid", "processing"))
            available_balance = round(max(0.0, total_net - total_paid), 2)

            # Calculate collaborator earnings breakdown across releases
            collab_map: Dict[str, Dict[str, Any]] = {}
            rel_totals: Dict[str, float] = {}
            for e in entries:
                rel_totals[e["release_id"]] = rel_totals.get(e["release_id"], 0.0) + float(e["net_usd"])

            for rel_id, rel_net in rel_totals.items():
                splits = conn.execute("SELECT * FROM royalty_splits WHERE release_id = ?", (rel_id,)).fetchall()
                for sp in splits:
                    key = sp["email"] or sp["collaborator_name"]
                    share = round(rel_net * (float(sp["percentage"]) / 100.0), 2)
                    entry = collab_map.setdefault(
                        key,
                        {
                            "collaborator_name": sp["collaborator_name"],
                            "email": sp["email"],
                            "role": sp["role"],
                            "earned_usd": 0.0,
                        },
                    )
                    entry["earned_usd"] = round(entry["earned_usd"] + share, 2)

            return {
                "total_streams": total_streams,
                "total_gross_usd": round(total_gross, 2),
                "total_commission_usd": round(total_commission, 2),
                "total_net_usd": round(total_net, 2),
                "total_paid_usd": round(total_paid, 2),
                "available_balance_usd": available_balance,
                "by_dsp": sorted(by_dsp.values(), key=lambda x: x["streams"], reverse=True),
                "collaborator_earnings": sorted(collab_map.values(), key=lambda x: x["earned_usd"], reverse=True),
                "entries": entries,
                "payouts": payouts,
            }

    def create_payout(self, instance_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        pid = _new_id("pay")
        now = _now_iso()
        amount = round(float(data.get("amount_usd") or 0), 2)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO payouts (id, instance_id, recipient_name, recipient_email, amount_usd, method, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'processing', ?)
                """,
                (
                    pid,
                    instance_id,
                    (data.get("recipient_name") or "Primary Rights Holder").strip(),
                    (data.get("recipient_email") or "payouts@example.com").strip(),
                    amount,
                    (data.get("method") or "Bank Transfer (ACH)").strip(),
                    now,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM payouts WHERE id = ?", (pid,)).fetchone()
            return dict(row)

    # ---- Pre-Saves & Smart Link Analytics ----
    def record_presave(self, release_id: str, fan_email: str, fan_name: str = "", preferred_dsp: str = "spotify") -> Optional[Dict[str, Any]]:
        now = _now_iso()
        with self._connect() as conn:
            rel = conn.execute("SELECT instance_id FROM releases WHERE id = ?", (release_id,)).fetchone()
            if not rel:
                return None
            ps_id = _new_id("pre")
            conn.execute(
                """
                INSERT INTO presaves (id, instance_id, release_id, fan_email, fan_name, preferred_dsp, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (ps_id, rel["instance_id"], release_id, fan_email.strip().lower(), fan_name.strip(), preferred_dsp, now),
            )
            conn.execute("UPDATE releases SET presave_count = presave_count + 1 WHERE id = ?", (release_id,))
            conn.commit()
            return {"id": ps_id, "release_id": release_id, "fan_email": fan_email.strip().lower(), "preferred_dsp": preferred_dsp}

    def record_smartlink_click(self, release_id: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE releases SET smartlink_clicks = smartlink_clicks + 1 WHERE id = ?", (release_id,))
            conn.commit()

    def list_presaves(self, instance_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT p.*, r.title AS release_title
                FROM presaves p
                JOIN releases r ON r.id = p.release_id
                WHERE p.instance_id = ?
                ORDER BY p.created_at DESC
                LIMIT 200
                """,
                (instance_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- Widget Config ----
    def get_widget_config(self, instance_id: str) -> Dict[str, Any]:
        self.ensure_tenant(instance_id)
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM widget_configs WHERE instance_id = ?", (instance_id,)).fetchone()
            if not row:
                return {
                    "instance_id": instance_id,
                    "release_id": "",
                    "theme": "dark",
                    "accent_color": "#116DFF",
                    "layout": "card",
                    "show_audio_preview": True,
                    "show_countdown": True,
                    "show_presave_form": True,
                    "cta_text": "Listen & Pre-Save Now",
                }
            cfg = dict(row)
            cfg["show_audio_preview"] = bool(cfg["show_audio_preview"])
            cfg["show_countdown"] = bool(cfg["show_countdown"])
            cfg["show_presave_form"] = bool(cfg["show_presave_form"])
            return cfg

    def update_widget_config(self, instance_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        self.ensure_tenant(instance_id)
        now = _now_iso()
        cur = self.get_widget_config(instance_id)
        merged = {
            "release_id": data.get("release_id", cur["release_id"]),
            "theme": data.get("theme", cur["theme"]),
            "accent_color": data.get("accent_color", cur["accent_color"]),
            "layout": data.get("layout", cur["layout"]),
            "show_audio_preview": int(bool(data.get("show_audio_preview", cur["show_audio_preview"]))),
            "show_countdown": int(bool(data.get("show_countdown", cur["show_countdown"]))),
            "show_presave_form": int(bool(data.get("show_presave_form", cur["show_presave_form"]))),
            "cta_text": data.get("cta_text", cur["cta_text"]),
            "updated_at": now,
        }
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE widget_configs SET
                    release_id = ?, theme = ?, accent_color = ?, layout = ?,
                    show_audio_preview = ?, show_countdown = ?, show_presave_form = ?,
                    cta_text = ?, updated_at = ?
                WHERE instance_id = ?
                """,
                (
                    merged["release_id"],
                    merged["theme"],
                    merged["accent_color"],
                    merged["layout"],
                    merged["show_audio_preview"],
                    merged["show_countdown"],
                    merged["show_presave_form"],
                    merged["cta_text"],
                    merged["updated_at"],
                    instance_id,
                ),
            )
            conn.commit()
        return self.get_widget_config(instance_id)

    # ---- Webhooks Log ----
    def log_webhook(self, instance_id: str, event_type: str, payload: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO webhook_events (id, instance_id, event_type, payload_json, received_at) VALUES (?, ?, ?, ?, ?)",
                (_new_id("wh"), instance_id, event_type, json.dumps(payload), _now_iso()),
            )
            conn.commit()

    # ---- Seed Demo Data ----
    def seed_demo_data(self, instance_id: str = "demo-wix-site") -> None:
        self.ensure_tenant(instance_id)
        if self.list_artists(instance_id):
            return

        # Generate real 3000x3000 PNG cover art & 44.1kHz 16-bit WAV audio previews
        cover1 = generate_cover_png(
            self.upload_dir / "demo_cover_midnight.png",
            size=3000,
            top_rgb=(17, 24, 68),
            bottom_rgb=(124, 58, 237),
            accent_rgb=(56, 189, 248),
        )
        cover2 = generate_cover_png(
            self.upload_dir / "demo_cover_solar.png",
            size=3000,
            top_rgb=(153, 27, 27),
            bottom_rgb=(245, 158, 11),
            accent_rgb=(254, 243, 199),
        )
        cover3 = generate_cover_png(
            self.upload_dir / "demo_cover_velvet.png",
            size=3000,
            top_rgb=(15, 118, 110),
            bottom_rgb=(30, 41, 59),
            accent_rgb=(52, 211, 153),
        )

        wav1 = generate_demo_wav(self.upload_dir / "demo_midnight_echoes.wav", (220.0, 277.18, 329.63, 415.30), 4.0)
        wav2 = generate_demo_wav(self.upload_dir / "demo_neon_horizon.wav", (261.63, 329.63, 392.00, 493.88), 4.0)
        wav3 = generate_demo_wav(self.upload_dir / "demo_velvet_static.wav", (196.0, 246.94, 293.66, 369.99), 4.0)

        a1 = self.create_artist(
            instance_id,
            {
                "name": "Maya Solis",
                "genre": "Alternative / Indie",
                "bio": "Dream-pop & alt-R&B vocalist based in Los Angeles.",
                "spotify_url": "https://open.spotify.com/artist/mayasolis",
                "apple_music_url": "https://music.apple.com/artist/mayasolis",
                "instagram_handle": "@mayasolismusic",
                "avatar_color": "#7C3AED",
            },
        )
        a2 = self.create_artist(
            instance_id,
            {
                "name": "Kairo & The Echoes",
                "genre": "Electronic / Dance",
                "bio": "Analog synth duo crafting late-night melodic house.",
                "spotify_url": "https://open.spotify.com/artist/kairoechoes",
                "instagram_handle": "@kairoechoes",
                "avatar_color": "#EA580C",
            },
        )

        # 1. Live release with real royalties & Smart Links
        past_date = (date.today() - timedelta(days=45)).isoformat()
        rel1 = self.create_or_update_release(
            instance_id,
            {
                "artist_id": a1["id"],
                "title": "Midnight Echoes",
                "release_type": "single",
                "genre": "Alternative / Indie",
                "record_label": "Nova Wave Records",
                "release_date": past_date,
                "upc": "198045219801",
                "explicit": False,
                "dsps": ["spotify", "apple_music", "tiktok", "youtube_music", "amazon_music", "tidal"],
                "cover_filename": cover1.name,
                "tracks": [
                    {
                        "title": "Midnight Echoes",
                        "isrc": "US-SB1-26-00101",
                        "explicit": False,
                        "audio_filename": wav1.name,
                    }
                ],
                "splits": [
                    {"collaborator_name": "Maya Solis", "email": "maya@novawave.io", "role": "Primary Artist", "percentage": 70},
                    {"collaborator_name": "Devon Cruz", "email": "devon@novawave.io", "role": "Producer", "percentage": 30},
                ],
            },
        )
        self.update_release_delivery(
            instance_id,
            rel1["id"],
            status="live",
            adapter_used="sandbox",
            external_delivery_id="SBX-MIDNIGHT01",
            dsp_links={
                "spotify": "https://open.spotify.com/album/demoMidnightEchoes01",
                "apple_music": "https://music.apple.com/us/album/midnight-echoes/1748291001",
                "tiktok": "https://www.tiktok.com/music/midnight-echoes-738291001",
                "youtube_music": "https://music.youtube.com/playlist?list=OLAK5uy_demoMidnight01",
                "amazon_music": "https://music.amazon.com/albums/B0DEMO0001",
                "tidal": "https://tidal.com/browse/album/384920111",
            },
        )

        # 2. Upcoming Pre-Save release (Live/Delivered for Pre-Save countdown!)
        future_date = (date.today() + timedelta(days=18)).isoformat()
        rel2 = self.create_or_update_release(
            instance_id,
            {
                "artist_id": a2["id"],
                "title": "Neon Horizon (EP)",
                "release_type": "ep",
                "genre": "Electronic / Dance",
                "record_label": "Nova Wave Records",
                "release_date": future_date,
                "upc": "198045219802",
                "explicit": False,
                "dsps": ["spotify", "apple_music", "tiktok", "youtube_music", "deezer", "instagram"],
                "cover_filename": cover2.name,
                "tracks": [
                    {"title": "Neon Horizon", "isrc": "US-SB1-26-00201", "explicit": False, "audio_filename": wav2.name},
                    {"title": "Afterglow Drive", "isrc": "US-SB1-26-00202", "explicit": False, "audio_filename": wav1.name},
                ],
                "splits": [
                    {"collaborator_name": "Kairo Vance", "email": "kairo@novawave.io", "role": "Primary Artist", "percentage": 50},
                    {"collaborator_name": "Sora Lin", "email": "sora@novawave.io", "role": "Co-Producer", "percentage": 50},
                ],
            },
        )
        self.update_release_delivery(
            instance_id,
            rel2["id"],
            status="delivered",
            adapter_used="sandbox",
            external_delivery_id="SBX-NEONHORIZ2",
            dsp_links={
                "spotify": "https://open.spotify.com/prerelease/demoNeonHorizon02",
                "apple_music": "https://music.apple.com/us/album/neon-horizon/1748291002",
                "deezer": "https://www.deezer.com/album/584920112",
            },
        )

        # 3. Release queued in Concierge Review Queue so user can test approving/rejecting/DDEX export
        future_date_3 = (date.today() + timedelta(days=25)).isoformat()
        rel3 = self.create_or_update_release(
            instance_id,
            {
                "artist_id": a1["id"],
                "title": "Velvet Static",
                "release_type": "single",
                "genre": "R&B / Soul",
                "record_label": "Nova Wave Records",
                "release_date": future_date_3,
                "explicit": True,
                "dsps": ["spotify", "apple_music", "tiktok", "amazon_music"],
                "cover_filename": cover3.name,
                "tracks": [
                    {"title": "Velvet Static", "isrc": "US-SB1-26-00301", "explicit": True, "audio_filename": wav3.name}
                ],
                "splits": [
                    {"collaborator_name": "Maya Solis", "email": "maya@novawave.io", "role": "Primary Artist", "percentage": 80},
                    {"collaborator_name": "Nova Wave Publishing", "email": "pub@novawave.io", "role": "Label / Publisher", "percentage": 20},
                ],
            },
        )
        self.update_release_delivery(
            instance_id,
            rel3["id"],
            status="in_review",
            adapter_used="concierge",
            external_delivery_id="QUEUE-VELVET03",
            review_notes="Awaiting label QC sign-off & DDEX delivery.",
        )

        # Seed realistic royalty statements
        self.add_royalty_entry(instance_id, rel1["id"], "spotify", "2026-11", 184200, 718.38)
        self.add_royalty_entry(instance_id, rel1["id"], "apple_music", "2026-11", 62400, 468.00)
        self.add_royalty_entry(instance_id, rel1["id"], "tiktok", "2026-11", 94100, 141.15)
        self.add_royalty_entry(instance_id, rel1["id"], "youtube_music", "2026-11", 41800, 112.86)
        self.add_royalty_entry(instance_id, rel1["id"], "amazon_music", "2026-11", 18900, 79.38)

        # Seed one completed payout
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO payouts (id, instance_id, recipient_name, recipient_email, amount_usd, method, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'paid', ?)
                """,
                (_new_id("pay"), instance_id, "Maya Solis", "maya@novawave.io", 450.00, "Bank Transfer (ACH)", _now_iso()),
            )
            conn.commit()

        # Seed sample pre-saves for Neon Horizon
        self.record_presave(rel2["id"], "alex.rivera@example.com", "Alex Rivera", "spotify")
        self.record_presave(rel2["id"], "jordan.kim@example.com", "Jordan Kim", "apple_music")
        self.record_presave(rel2["id"], "samira.patel@example.com", "Samira Patel", "spotify")

        # Point default Wix site widget to the live release (or upcoming pre-save)
        self.update_widget_config(
            instance_id,
            {
                "release_id": rel1["id"],
                "theme": "dark",
                "accent_color": "#7C3AED",
                "layout": "card",
                "show_audio_preview": True,
                "show_countdown": True,
                "show_presave_form": True,
                "cta_text": "Stream Midnight Echoes Everywhere",
            },
        )

        # Seed demo Artist Portal account for Maya Solis (maya@novawave.io / demo1234)
        self.ensure_portal_account_for_artist(
            instance_id,
            artist_id=a1["id"],
            email="maya@novawave.io",
            password="demo1234",
            display_name="Maya Solis",
        )

    # ---- Artist Portal Accounts, Sessions & Scoped Queries ----
    def ensure_portal_account_for_artist(
        self,
        instance_id: str,
        artist_id: str,
        email: str,
        password: str,
        display_name: str,
    ) -> Dict[str, Any]:
        norm_email = email.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM portal_accounts WHERE instance_id = ? AND email = ?",
                (instance_id, norm_email),
            ).fetchone()
            if row:
                return dict(row)
            acc_id = _new_id("usr")
            conn.execute(
                """
                INSERT INTO portal_accounts (id, instance_id, artist_id, email, password_hash, display_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (acc_id, instance_id, artist_id, norm_email, _hash_password(password), display_name.strip(), _now_iso()),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM portal_accounts WHERE id = ?", (acc_id,)).fetchone()
            return dict(row)

    def _create_portal_session(self, account: Dict[str, Any]) -> str:
        token = f"sb_art_{secrets.token_urlsafe(32)}"
        now = datetime.now(timezone.utc)
        expires = (now + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO portal_sessions (token, account_id, instance_id, artist_id, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (token, account["id"], account["instance_id"], account["artist_id"], now.strftime("%Y-%m-%dT%H:%M:%SZ"), expires),
            )
            conn.commit()
        return token

    def register_portal_account(
        self,
        instance_id: str,
        email: str,
        password: str,
        artist_name: str,
        genre: str = "Pop",
        instagram_handle: str = "",
    ) -> Dict[str, Any]:
        self.ensure_tenant(instance_id)
        norm_email = email.strip().lower()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM portal_accounts WHERE instance_id = ? AND email = ?",
                (instance_id, norm_email),
            ).fetchone()
            if existing:
                raise ValueError("An artist account with this email already exists.")

        colors = ["#116DFF", "#7C3AED", "#0D9488", "#EA580C", "#DB2777"]
        color = colors[abs(hash(norm_email)) % len(colors)]
        artist = self.create_artist(
            instance_id,
            {
                "name": artist_name.strip(),
                "genre": genre.strip() or "Pop",
                "instagram_handle": instagram_handle.strip(),
                "avatar_color": color,
            },
        )
        acc = self.ensure_portal_account_for_artist(
            instance_id,
            artist_id=artist["id"],
            email=norm_email,
            password=password,
            display_name=artist_name.strip(),
        )
        token = self._create_portal_session(acc)
        return {
            "token": token,
            "account": {"id": acc["id"], "email": acc["email"], "display_name": acc["display_name"], "artist_id": acc["artist_id"]},
            "artist": artist,
        }

    def login_portal_account(self, instance_id: str, email: str, password: str) -> Optional[Dict[str, Any]]:
        norm_email = email.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM portal_accounts WHERE instance_id = ? AND email = ?",
                (instance_id, norm_email),
            ).fetchone()
            if not row or not _verify_password(password, row["password_hash"]):
                return None
            acc = dict(row)
        token = self._create_portal_session(acc)
        artist = self.get_artist(instance_id, acc["artist_id"])
        return {
            "token": token,
            "account": {"id": acc["id"], "email": acc["email"], "display_name": acc["display_name"], "artist_id": acc["artist_id"]},
            "artist": artist,
        }

    def get_portal_session(self, token: str) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        now_iso = _now_iso()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT s.token, s.instance_id, s.artist_id, s.expires_at,
                       a.id AS account_id, a.email, a.display_name
                FROM portal_sessions s
                JOIN portal_accounts a ON a.id = s.account_id
                WHERE s.token = ? AND s.expires_at > ?
                """,
                (token, now_iso),
            ).fetchone()
            if not row:
                return None
            sess = dict(row)
        artist = self.get_artist(sess["instance_id"], sess["artist_id"])
        if not artist:
            return None
        sess["artist"] = artist
        return sess

    def logout_portal_session(self, token: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM portal_sessions WHERE token = ?", (token,))
            conn.commit()

    def update_artist_profile(self, instance_id: str, artist_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        allowed = {"name", "genre", "bio", "spotify_url", "apple_music_url", "instagram_handle"}
        fields = {k: str(v).strip() for k, v in updates.items() if k in allowed}
        if not fields:
            return self.get_artist(instance_id, artist_id)
        set_clause = ", ".join(f"{k} = ?" for k in fields)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE artists SET {set_clause} WHERE instance_id = ? AND id = ?",
                (*fields.values(), instance_id, artist_id),
            )
            if "name" in fields:
                conn.execute(
                    "UPDATE portal_accounts SET display_name = ? WHERE instance_id = ? AND artist_id = ?",
                    (fields["name"], instance_id, artist_id),
                )
            conn.commit()
        return self.get_artist(instance_id, artist_id)

    def list_releases_for_artist(self, instance_id: str, artist_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM releases WHERE instance_id = ? AND artist_id = ? ORDER BY updated_at DESC",
                (instance_id, artist_id),
            ).fetchall()
            return [self._hydrate_release(conn, r) for r in rows]

    def list_presaves_for_artist(self, instance_id: str, artist_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT p.*, r.title AS release_title
                FROM presaves p
                JOIN releases r ON r.id = p.release_id
                WHERE p.instance_id = ? AND r.artist_id = ?
                ORDER BY p.created_at DESC
                LIMIT 200
                """,
                (instance_id, artist_id),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_artist_royalties_summary(self, instance_id: str, artist_id: str, artist_email: str) -> Dict[str, Any]:
        with self._connect() as conn:
            entries = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT re.*, rel.title AS release_title, a.name AS artist_name
                    FROM royalty_entries re
                    JOIN releases rel ON rel.id = re.release_id
                    JOIN artists a ON a.id = rel.artist_id
                    WHERE re.instance_id = ? AND rel.artist_id = ?
                    ORDER BY re.period DESC, re.streams DESC
                    """,
                    (instance_id, artist_id),
                ).fetchall()
            ]
            payouts = [
                dict(p)
                for p in conn.execute(
                    "SELECT * FROM payouts WHERE instance_id = ? AND LOWER(recipient_email) = LOWER(?) ORDER BY created_at DESC",
                    (instance_id, artist_email),
                ).fetchall()
            ]

            by_dsp: Dict[str, Dict[str, Any]] = {}
            total_streams = 0
            total_gross = 0.0
            total_net = 0.0
            for e in entries:
                total_streams += int(e["streams"])
                total_gross += float(e["gross_usd"])
                total_net += float(e["net_usd"])
                d = by_dsp.setdefault(e["dsp"], {"dsp": e["dsp"], "streams": 0, "net_usd": 0.0})
                d["streams"] += int(e["streams"])
                d["net_usd"] = round(d["net_usd"] + float(e["net_usd"]), 2)

            total_paid = sum(float(p["amount_usd"]) for p in payouts if p["status"] in ("paid", "processing"))
            available_balance = round(max(0.0, total_net - total_paid), 2)

            return {
                "total_streams": total_streams,
                "total_gross_usd": round(total_gross, 2),
                "total_net_usd": round(total_net, 2),
                "total_paid_usd": round(total_paid, 2),
                "available_balance_usd": available_balance,
                "by_dsp": sorted(by_dsp.values(), key=lambda x: x["streams"], reverse=True),
                "entries": entries,
                "payouts": payouts,
            }

    # ---- Global Platform Admin Queries (Founder Console) ----
    def list_all_tenants_overview(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT t.instance_id, t.site_name, t.plan_id, t.credits, t.dsp_adapter,
                       t.created_at, t.updated_at,
                       (SELECT COUNT(*) FROM artists a WHERE a.instance_id = t.instance_id) AS artist_count,
                       (SELECT COUNT(*) FROM releases r WHERE r.instance_id = t.instance_id) AS release_count,
                       (SELECT COUNT(*) FROM releases r WHERE r.instance_id = t.instance_id AND r.status = 'in_review') AS pending_review_count,
                       (SELECT COUNT(*) FROM presaves p WHERE p.instance_id = t.instance_id) AS presave_count
                FROM tenants t
                ORDER BY t.created_at DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def list_all_releases_global(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    """
                    SELECT r.*, t.site_name AS tenant_site_name, t.plan_id AS tenant_plan_id
                    FROM releases r
                    JOIN tenants t ON t.instance_id = r.instance_id
                    WHERE r.status = ?
                    ORDER BY r.updated_at DESC
                    """,
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT r.*, t.site_name AS tenant_site_name, t.plan_id AS tenant_plan_id
                    FROM releases r
                    JOIN tenants t ON t.instance_id = r.instance_id
                    ORDER BY CASE WHEN r.status = 'in_review' THEN 0 ELSE 1 END, r.updated_at DESC
                    """
                ).fetchall()
            out = []
            for row in rows:
                rel = self._hydrate_release(conn, row)
                rel["tenant_site_name"] = row["tenant_site_name"]
                rel["tenant_plan_id"] = row["tenant_plan_id"]
                out.append(rel)
            return out

    def list_recent_webhooks(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM webhook_events ORDER BY received_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["payload"] = json.loads(d.pop("payload_json", "{}") or "{}")
                except Exception:
                    d["payload"] = {}
                out.append(d)
            return out
