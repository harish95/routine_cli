from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator
import datetime

class ScheduleType(str, Enum):
    CRON = "cron"
    INTERVAL = "interval"
    ONE_TIME = "one_time"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"

class TaskCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_\-]+$")
    command: str = Field(..., min_length=1)
    schedule_type: ScheduleType
    schedule_expr: str = Field(..., min_length=1)
    retry_count: int = Field(0, ge=0, le=10)
    watch_file: Optional[str] = None
    watch_event: Optional[str] = "modified"

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return v.strip()

    @field_validator("schedule_expr")
    @classmethod
    def validate_schedule(cls, v: str, info) -> str:
        s_type = info.data.get("schedule_type")
        if not s_type:
            return v
        
        v = v.strip()
        if s_type == ScheduleType.INTERVAL:
            try:
                seconds = int(v)
                if seconds <= 0:
                    raise ValueError("Interval must be a positive integer in seconds")
            except ValueError:
                raise ValueError("Interval must be a valid integer representing seconds")
        elif s_type == ScheduleType.ONE_TIME:
            try:
                # Accept datetime format YYYY-MM-DD HH:MM:SS or ISO format
                try:
                    dt = datetime.datetime.strptime(v, "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    dt = datetime.datetime.fromisoformat(v)
                if dt < datetime.datetime.now():
                    raise ValueError("One-time schedule must be in the future")
            except ValueError as e:
                raise ValueError(f"One-time date format invalid (use YYYY-MM-DD HH:MM:SS): {str(e)}")
        elif s_type in (ScheduleType.DAILY, ScheduleType.WEEKLY, ScheduleType.MONTHLY):
            # Check time format HH:MM:SS or HH:MM
            parts = v.split(":")
            if len(parts) < 2 or len(parts) > 3:
                raise ValueError("Time expression must be in HH:MM or HH:MM:SS format")
            try:
                h = int(parts[0])
                m = int(parts[1])
                s = int(parts[2]) if len(parts) == 3 else 0
                if not (0 <= h < 24 and 0 <= m < 60 and 0 <= s < 60):
                    raise ValueError("Invalid time range")
            except ValueError:
                raise ValueError("Time parts must be integers")
        elif s_type == ScheduleType.CRON:
            # Simple check for cron format (5 or 6 spaces-separated fields)
            fields = v.split()
            if len(fields) < 5 or len(fields) > 6:
                raise ValueError("Cron expression must have 5 or 6 fields (e.g. '*/5 * * * *')")
        return v

class TaskOut(BaseModel):
    id: int
    name: str
    command: str
    schedule_type: ScheduleType
    schedule_expr: str
    retry_count: int
    watch_file: Optional[str] = None
    watch_event: Optional[str] = None
    status: str  # active, paused, error
    created_at: datetime.datetime
    next_run_at: Optional[datetime.datetime] = None

class TaskLogOut(BaseModel):
    id: int
    task_id: int
    task_name: str
    start_time: datetime.datetime
    end_time: Optional[datetime.datetime] = None
    duration_seconds: Optional[float] = None
    exit_code: Optional[int] = None
    stdout: Optional[str] = None
    stderr: Optional[str] = None
    peak_cpu_percent: Optional[float] = None
    peak_ram_mb: Optional[float] = None
