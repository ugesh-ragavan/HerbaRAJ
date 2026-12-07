"""SQLite database connection and schema management for HerbaRAJ."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from herbaraj.runtime_paths import get_data_dir, seed_user_data_if_needed

DEFAULT_DB_PATH = get_data_dir() / "config" / "herbaraj.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS coach (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL DEFAULT 'Coach',
    email TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    business_name TEXT DEFAULT '',
    preferred_language TEXT DEFAULT 'en',
    preferred_units TEXT DEFAULT 'metric',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    age INTEGER,
    date_of_birth TEXT DEFAULT '',
    gender TEXT DEFAULT '',
    height_cm REAL,
    goal TEXT DEFAULT '',
    secondary_goals TEXT DEFAULT '',
    program_start_date TEXT DEFAULT '',
    starting_weight_kg REAL,
    current_weight_kg REAL,
    latest_feeling TEXT DEFAULT '',
    customer_words TEXT DEFAULT '',
    intake_source TEXT DEFAULT 'coach',
    status TEXT NOT NULL DEFAULT 'active',
    consent_status TEXT NOT NULL DEFAULT 'pending',
    consent_date TEXT DEFAULT '',
    consent_source TEXT DEFAULT '',
    consent_note TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    next_follow_up_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS body_composition_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    measured_at TEXT NOT NULL,
    source_type TEXT NOT NULL DEFAULT 'manual',
    body_weight_kg REAL,
    bmi REAL,
    body_fat_percent REAL,
    muscle_rate_percent REAL,
    body_water_percent REAL,
    bone_mass_kg REAL,
    bmr_kcal REAL,
    metabolic_age INTEGER,
    visceral_fat REAL,
    subcutaneous_fat_percent REAL,
    protein_mass_kg REAL,
    muscle_mass_kg REAL,
    weight_without_fat_kg REAL,
    obesity_level TEXT DEFAULT '',
    skeletal_muscle_mass_kg REAL,
    obesity_grade TEXT DEFAULT '',
    status_labels_json TEXT DEFAULT '{}',
    source_notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS customer_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    note_text TEXT NOT NULL,
    note_type TEXT NOT NULL DEFAULT 'general',
    created_at TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS follow_ups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    due_at TEXT NOT NULL,
    completed_at TEXT DEFAULT '',
    summary TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    category TEXT DEFAULT '',
    short_description TEXT DEFAULT '',
    detailed_description TEXT DEFAULT '',
    ingredients TEXT DEFAULT '',
    preparation TEXT DEFAULT '',
    usage_guidance TEXT DEFAULT '',
    allergen_information TEXT DEFAULT '',
    storage_information TEXT DEFAULT '',
    faqs_json TEXT DEFAULT '[]',
    source_reference TEXT DEFAULT '',
    last_reviewed_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS communication_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    channel TEXT NOT NULL DEFAULT 'email',
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    attachment_paths TEXT DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL,
    sent_or_opened_at TEXT DEFAULT '',
    FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS report_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    report_type TEXT NOT NULL,
    snapshot_label TEXT DEFAULT '',
    pdf_path TEXT DEFAULT '',
    image_path TEXT DEFAULT '',
    email_status TEXT NOT NULL DEFAULT 'not_sent',
    created_at TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS artifact_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    file_path TEXT NOT NULL UNIQUE,
    file_ext TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    modified_at TEXT NOT NULL,
    page_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'indexed',
    status_note TEXT DEFAULT '',
    indexed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artifact_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER NOT NULL,
    filename TEXT NOT NULL,
    page_number INTEGER NOT NULL DEFAULT 1,
    heading TEXT DEFAULT '',
    content TEXT NOT NULL,
    FOREIGN KEY (doc_id) REFERENCES artifact_documents(id) ON DELETE CASCADE
);

CREATE VIRTUAL TABLE IF NOT EXISTS artifact_chunks_fts USING fts5(
    filename,
    heading,
    content,
    content='artifact_chunks',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS artifact_chunks_ai AFTER INSERT ON artifact_chunks BEGIN
    INSERT INTO artifact_chunks_fts(rowid, filename, heading, content)
    VALUES (new.id, new.filename, new.heading, new.content);
END;

CREATE TRIGGER IF NOT EXISTS artifact_chunks_ad AFTER DELETE ON artifact_chunks BEGIN
    INSERT INTO artifact_chunks_fts(artifact_chunks_fts, rowid, filename, heading, content)
    VALUES('delete', old.id, old.filename, old.heading, old.content);
END;
"""


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Return a SQLite connection with row_factory and foreign keys enabled."""
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


_CUSTOMER_EXTRA_COLUMNS = [
    ("secondary_goals", "TEXT DEFAULT ''"),
    ("program_start_date", "TEXT DEFAULT ''"),
    ("starting_weight_kg", "REAL"),
    ("current_weight_kg", "REAL"),
    ("latest_feeling", "TEXT DEFAULT ''"),
    ("customer_words", "TEXT DEFAULT ''"),
    ("intake_source", "TEXT DEFAULT 'coach'"),
    ("consent_source", "TEXT DEFAULT ''"),
    ("consent_note", "TEXT DEFAULT ''"),
]


def init_db(db_path: Optional[Path] = None) -> Path:
    """Initialize the HerbaRAJ SQLite schema if not already present and run lightweight migrations."""
    if db_path is None:
        seed_user_data_if_needed()
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    with get_connection(path) as conn:
        conn.executescript(SCHEMA_SQL)
        existing = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(customers)").fetchall()
        }
        for col_name, col_def in _CUSTOMER_EXTRA_COLUMNS:
            if col_name not in existing:
                conn.execute(f"ALTER TABLE customers ADD COLUMN {col_name} {col_def}")
        conn.commit()
    return path
