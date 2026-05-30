import sqlite3
import datetime
from typing import List, Optional, Dict, Any
from pathlib import Path
from routine_cli.models import TaskCreate, ScheduleType

def get_db_connection(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    # Enable WAL mode for concurrency
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db(db_path: str) -> None:
    db_dir = Path(db_path).parent
    if db_dir != Path(".") and not db_dir.exists():
        db_dir.mkdir(parents=True, exist_ok=True)
        
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    
    # Create tasks table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL,
        command TEXT NOT NULL,
        schedule_type TEXT NOT NULL,
        schedule_expr TEXT NOT NULL,
        retry_count INTEGER DEFAULT 0,
        watch_file TEXT,
        watch_event TEXT DEFAULT 'modified',
        status TEXT NOT NULL DEFAULT 'active',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        next_run_at TIMESTAMP
    );
    """)
    
    # Create execution_logs table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS execution_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL,
        task_name TEXT NOT NULL,
        start_time TIMESTAMP NOT NULL,
        end_time TIMESTAMP,
        duration_seconds REAL,
        exit_code INTEGER,
        stdout TEXT,
        stderr TEXT,
        peak_cpu_percent REAL,
        peak_ram_mb REAL,
        FOREIGN KEY (task_id) REFERENCES tasks (id) ON DELETE CASCADE
    );
    """)
    
    conn.commit()
    conn.close()

def add_task(db_path: str, task: TaskCreate) -> int:
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute("""
        INSERT INTO tasks (name, command, schedule_type, schedule_expr, retry_count, watch_file, watch_event, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            task.name,
            task.command,
            task.schedule_type.value,
            task.schedule_expr,
            task.retry_count,
            task.watch_file,
            task.watch_event,
            "active"
        ))
        conn.commit()
        task_id = cursor.lastrowid
        return task_id
    except sqlite3.IntegrityError:
        raise ValueError(f"Task with name '{task.name}' already exists.")
    finally:
        conn.close()

def get_tasks(db_path: str) -> List[Dict[str, Any]]:
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tasks ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def get_task_by_id(db_path: str, task_id: int) -> Optional[Dict[str, Any]]:
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def get_task_by_name(db_path: str, name: str) -> Optional[Dict[str, Any]]:
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tasks WHERE name = ?", (name,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def update_task_status(db_path: str, task_id: int, status: str) -> bool:
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("UPDATE tasks SET status = ? WHERE id = ?", (status, task_id))
    rows_affected = cursor.rowcount
    conn.commit()
    conn.close()
    return rows_affected > 0

def update_task_next_run(db_path: str, task_id: int, next_run_at: Optional[datetime.datetime]) -> bool:
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    next_run_str = next_run_at.isoformat() if next_run_at else None
    cursor.execute("UPDATE tasks SET next_run_at = ? WHERE id = ?", (next_run_str, task_id))
    rows_affected = cursor.rowcount
    conn.commit()
    conn.close()
    return rows_affected > 0

def delete_task(db_path: str, task_id: int) -> bool:
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    rows_affected = cursor.rowcount
    conn.commit()
    conn.close()
    return rows_affected > 0

def add_execution_log(db_path: str, task_id: int, task_name: str, start_time: datetime.datetime) -> int:
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO execution_logs (task_id, task_name, start_time)
    VALUES (?, ?, ?)
    """, (task_id, task_name, start_time.isoformat()))
    log_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return log_id

def update_execution_log(
    db_path: str,
    log_id: int,
    end_time: datetime.datetime,
    duration_seconds: float,
    exit_code: int,
    stdout: str,
    stderr: str,
    peak_cpu_percent: float,
    peak_ram_mb: float
) -> None:
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
    UPDATE execution_logs
    SET end_time = ?, duration_seconds = ?, exit_code = ?, stdout = ?, stderr = ?, peak_cpu_percent = ?, peak_ram_mb = ?
    WHERE id = ?
    """, (
        end_time.isoformat(),
        duration_seconds,
        exit_code,
        stdout,
        stderr,
        peak_cpu_percent,
        peak_ram_mb,
        log_id
    ))
    conn.commit()
    conn.close()

def get_logs(db_path: str, task_name: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    if task_name:
        cursor.execute("""
        SELECT * FROM execution_logs
        WHERE task_name = ?
        ORDER BY start_time DESC
        LIMIT ?
        """, (task_name, limit))
    else:
        cursor.execute("""
        SELECT * FROM execution_logs
        ORDER BY start_time DESC
        LIMIT ?
        """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]
