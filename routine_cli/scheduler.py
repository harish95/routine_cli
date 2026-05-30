import subprocess
import datetime
import time
from typing import Optional, Tuple
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR, EVENT_JOB_MISSED

from routine_cli import database, utils
from routine_cli.utils import logger, ProcessResourceMonitor
from routine_cli.models import ScheduleType

def parse_time_expr(time_str: str) -> Tuple[int, int, int]:
    """Parse HH:MM or HH:MM:SS into (hour, minute, second)."""
    parts = time_str.split(":")
    h = int(parts[0])
    m = int(parts[1])
    s = int(parts[2]) if len(parts) == 3 else 0
    return h, m, s

def build_trigger(schedule_type: str, expr: str):
    """Maps schedule_type and expr to an APScheduler trigger."""
    expr = expr.strip()
    
    if schedule_type == ScheduleType.INTERVAL:
        return IntervalTrigger(seconds=int(expr))
        
    elif schedule_type == ScheduleType.ONE_TIME:
        # ISO format or YYYY-MM-DD HH:MM:SS
        try:
            dt = datetime.datetime.strptime(expr, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            dt = datetime.datetime.fromisoformat(expr)
        return DateTrigger(run_date=dt)
        
    elif schedule_type == ScheduleType.DAILY:
        # expr is time: HH:MM or HH:MM:SS
        h, m, s = parse_time_expr(expr)
        return CronTrigger(hour=h, minute=m, second=s)
        
    elif schedule_type == ScheduleType.WEEKLY:
        # expr is "day_of_week,time" (e.g. "mon,12:00:00" or "0,12:00:00")
        parts = expr.split(",") if "," in expr else expr.split()
        if len(parts) != 2:
            raise ValueError("Weekly schedule must be in format 'day_of_week,time' or 'day_of_week time'")
        day = parts[0].strip()
        h, m, s = parse_time_expr(parts[1].strip())
        return CronTrigger(day_of_week=day, hour=h, minute=m, second=s)
        
    elif schedule_type == ScheduleType.MONTHLY:
        # expr is "day_of_month,time" (e.g. "1,12:00:00" or "last,12:00:00")
        parts = expr.split(",") if "," in expr else expr.split()
        if len(parts) != 2:
            raise ValueError("Monthly schedule must be in format 'day_of_month,time' or 'day_of_month time'")
        day = parts[0].strip()
        h, m, s = parse_time_expr(parts[1].strip())
        return CronTrigger(day=day, hour=h, minute=m, second=s)
        
    elif schedule_type == ScheduleType.CRON:
        return CronTrigger.from_crontab(expr)
        
    else:
        raise ValueError(f"Unknown schedule type: {schedule_type}")

def execute_task_subprocess(db_path: str, task_id: int, task_name: str, command: str, max_retries: int) -> int:
    """Executes a task command in a subprocess, monitors resources, writes execution logs, and retries on failure."""
    retries_left = max_retries
    exit_code = -1
    
    while retries_left >= 0:
        start_time = datetime.datetime.now()
        log_id = database.add_execution_log(db_path, task_id, task_name, start_time)
        logger.info(f"Executing task '{task_name}' (ID: {task_id}). Command: {command}")
        
        stdout, stderr = "", ""
        peak_cpu, peak_ram = 0.0, 0.0
        
        try:
            # Spawn subprocess
            proc = subprocess.Popen(
                command,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            
            # Start resource monitor
            monitor = ProcessResourceMonitor(proc.pid)
            monitor.start()
            
            # Wait for completion and read output streams
            stdout, stderr = proc.communicate()
            exit_code = proc.returncode
            
            # Stop resource monitor and retrieve metrics
            peak_cpu, peak_ram = monitor.stop()
            
        except Exception as e:
            logger.error(f"Error executing subprocess for task '{task_name}': {e}")
            stderr = f"Subprocess creation failed: {str(e)}"
            exit_code = -1
            
        end_time = datetime.datetime.now()
        duration = (end_time - start_time).total_seconds()
        
        # Guard against huge console output logs
        MAX_LOG_LIMIT = 30000
        if len(stdout) > MAX_LOG_LIMIT:
            stdout = stdout[:MAX_LOG_LIMIT] + "\n... [Output truncated to 30KB] ..."
        if len(stderr) > MAX_LOG_LIMIT:
            stderr = stderr[:MAX_LOG_LIMIT] + "\n... [Stderr truncated to 30KB] ..."
            
        # Update database log entry
        database.update_execution_log(
            db_path=db_path,
            log_id=log_id,
            end_time=end_time,
            duration_seconds=duration,
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            peak_cpu_percent=peak_cpu,
            peak_ram_mb=peak_ram
        )
        
        if exit_code == 0:
            logger.info(f"Task '{task_name}' succeeded.")
            break
        else:
            logger.warning(f"Task '{task_name}' failed with exit code {exit_code}.")
            retries_left -= 1
            if retries_left >= 0:
                logger.info(f"Retrying task '{task_name}' in 2 seconds... ({retries_left} retries remaining)")
                time.sleep(2.0)
                
    return exit_code

def sync_task_to_scheduler(scheduler: BackgroundScheduler, db_path: str, task: dict) -> None:
    """Schedules or updates an active task in APScheduler, or removes it if paused/inactive."""
    task_id_str = str(task["id"])
    
    # Remove existing job if it exists to refresh schedule
    if scheduler.get_job(task_id_str):
        scheduler.remove_job(task_id_str)
        
    if task["status"] != "active":
        return
        
    try:
        # Parse trigger configuration
        trigger = build_trigger(task["schedule_type"], task["schedule_expr"])
        
        # Add to scheduler
        scheduler.add_job(
            func=execute_task_subprocess,
            trigger=trigger,
            args=[db_path, task["id"], task["name"], task["command"], task["retry_count"]],
            id=task_id_str,
            replace_existing=True
        )
        
        # Update next run time in DB
        job = scheduler.get_job(task_id_str)
        if job:
            database.update_task_next_run(db_path, task["id"], job.next_run_time)
            
    except Exception as e:
        logger.error(f"Failed to sync task '{task['name']}' to APScheduler: {e}")
        database.update_task_status(db_path, task["id"], "error")
