import sqlite3
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "lfi_bot.sqlite3"

def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection

def initialize_database():
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                role TEXT DEFAULT 'user',
                added_at TEXT DEFAULT CURRENT_TIMESTAMP,
                is_premium INTEGER DEFAULT 0,
                premium_expires_at TEXT
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS teams (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE);
            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT, provider_id TEXT UNIQUE, competition TEXT,
                home_team TEXT NOT NULL, away_team TEXT NOT NULL, kickoff TEXT, status TEXT,
                home_score INTEGER, away_score INTEGER
            );
            CREATE TABLE IF NOT EXISTS live_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER NOT NULL, minute INTEGER,
                home_score INTEGER, away_score INTEGER, statistics_json TEXT,
                recorded_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY (match_id) REFERENCES matches(id)
            );
            CREATE TABLE IF NOT EXISTS match_statistics (
                id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER NOT NULL, participant_id INTEGER,
                statistic_type_id INTEGER, statistic_name TEXT, statistic_value TEXT, raw_json TEXT,
                FOREIGN KEY (match_id) REFERENCES matches(id), UNIQUE(match_id, participant_id, statistic_type_id)
            );
            CREATE TABLE IF NOT EXISTS match_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, provider_event_id TEXT UNIQUE, match_id INTEGER NOT NULL,
                minute INTEGER, extra_minute INTEGER, participant_id INTEGER, event_type_id INTEGER,
                event_type TEXT, player_name TEXT, related_player_name TEXT, result TEXT, info TEXT,
                addition TEXT, rescinded TEXT, raw_json TEXT, FOREIGN KEY (match_id) REFERENCES matches(id)
            );
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER, market TEXT, odds REAL,
                message TEXT, outcome TEXT DEFAULT 'PENDING', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (match_id) REFERENCES matches(id)
            );
            CREATE INDEX IF NOT EXISTS idx_home_team ON matches(home_team);
            CREATE INDEX IF NOT EXISTS idx_away_team ON matches(away_team);
            
            INSERT OR IGNORE INTO settings (key, value) VALUES ('free_mode', 'True');
            INSERT OR IGNORE INTO settings (key, value) VALUES ('contact_info', '@YourUsername');
        """)
        
        try:
            conn.execute("ALTER TABLE users ADD COLUMN is_premium INTEGER DEFAULT 0")
            conn.execute("ALTER TABLE users ADD COLUMN premium_expires_at TEXT")
        except sqlite3.OperationalError:
            pass

def seed_admin(user_id):
    with get_connection() as conn:
        conn.execute("INSERT OR IGNORE INTO users (user_id, role, is_premium) VALUES (?, 'admin', 1)", (user_id,))

def get_setting(key):
    with get_connection() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row['value'] if row else None

def set_setting(key, value):
    with get_connection() as conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
        conn.commit()
