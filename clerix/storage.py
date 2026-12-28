"""Storage for MCP employee/ticket tools and the conversation history service. SQLite is an explicit offline demo."""
import os
import sqlite3
from contextlib import contextmanager, closing
from pathlib import Path
from clerix.config import ROOT

@contextmanager
def connection():
    backend = os.getenv("CLERIX_DB_BACKEND","postgres")
    if backend == "postgres":
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(os.getenv("DATABASE_URL","postgresql://clerix:clerix_local_demo@localhost:5432/clerix"),row_factory=dict_row,connect_timeout=5) as conn:
            yield conn, "%s"
    elif backend == "sqlite":
        path = Path(os.getenv("CLERIX_SQLITE_PATH",str(ROOT/".clerix"/"demo.sqlite3")))
        path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(path, timeout=10)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS employees(employee_id TEXT PRIMARY KEY, annual_leave_total INTEGER, annual_leave_used INTEGER, sick_leave_total INTEGER, sick_leave_used INTEGER, department TEXT, asset_status TEXT);
            INSERT OR IGNORE INTO employees VALUES ('E101',24,9,10,2,'Engineering','Laptop issued'),('E102',24,7,10,3,'Operations','Laptop issued'),('E103',24,12,10,1,'People','Replacement requested');
            CREATE TABLE IF NOT EXISTS tickets(ticket_id TEXT PRIMARY KEY,employee_id TEXT,category TEXT,description TEXT,status TEXT DEFAULT 'Open',created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            """)
            yield conn, "?"
    else:
        raise ValueError("Unsupported database backend")
