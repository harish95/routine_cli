import os
import sys
import time
import datetime
import threading
import psutil
from typing import List, Optional, Dict, Any
from fastapi import FastAPI, HTTPException, Query, BackgroundTasks
from pydantic import ValidationError

from routine_cli import database, utils, scheduler as scheduler_module, watcher
from routine_cli.models import TaskCreate, TaskOut, TaskLogOut, ScheduleType
from routine_cli.utils import logger, DB_PATH, HOST, PORT

PID_FILE = "routie.pid"

app = FastAPI(title="Routie Daemon IPC Service")

# Global instances
scheduler = scheduler_module.BackgroundScheduler()
watcher_manager = watcher.WatcherManager(DB_PATH)

def is_daemon_running() -> bool:
    if os.path.exists(PID_FILE):
        try:
            with open(PID_FILE, "r") as f:
                pid = int(f.read().strip())
            if psutil.pid_exists(pid):
                # Verify it's actually a python process running routie (optional, simple check is fine)
                return True
        except (ValueError, OSError):
            pass
    return False

def clean_pid_file():
    if os.path.exists(PID_FILE):
        try:
            os.remove(PID_FILE)
        except OSError:
            pass

@app.on_event("startup")
def startup_event():
    # Write PID file
    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))
        
    # Initialize DB
    database.init_db(DB_PATH)
    
    # Start Scheduler
    scheduler.start()
    
    # Start Watcher Manager
    watcher_manager.start()
    
    # Sync all jobs from DB
    try:
        tasks = database.get_tasks(DB_PATH)
        for t in tasks:
            scheduler_module.sync_task_to_scheduler(scheduler, DB_PATH, t)
        watcher_manager.sync_watchers(tasks)
        logger.info(f"Daemon startup complete. Loaded {len(tasks)} tasks.")
    except Exception as e:
        logger.error(f"Error loading tasks during daemon startup: {e}")

@app.on_event("shutdown")
def shutdown_event():
    watcher_manager.stop()
    scheduler.shutdown(wait=False)
    clean_pid_file()
    logger.info("Daemon shutdown complete.")

# ----------------- IPC Endpoints -----------------

@app.get("/status")
def get_status():
    """Get system and daemon status metrics."""
    try:
        stats = utils.get_system_stats()
        tasks = database.get_tasks(DB_PATH)
        
        running_jobs = len(scheduler.get_jobs())
        total_tasks = len(tasks)
        active_tasks = sum(1 for t in tasks if t["status"] == "active")
        paused_tasks = sum(1 for t in tasks if t["status"] == "paused")
        error_tasks = sum(1 for t in tasks if t["status"] == "error")
        
        # Count failures in last 24h
        logs = database.get_logs(DB_PATH, limit=100)
        failed_count = 0
        now = datetime.datetime.now()
        for log in logs:
            start_str = log["start_time"]
            try:
                start_dt = datetime.datetime.fromisoformat(start_str)
                if (now - start_dt).total_seconds() < 86400 and log["exit_code"] != 0 and log["exit_code"] is not None:
                    failed_count += 1
            except ValueError:
                pass

        return {
            "status": "running",
            "uptime": "active",
            "cpu_percent": stats["cpu_percent"],
            "ram_percent": stats["ram_percent"],
            "ram_used_gb": stats["ram_used_gb"],
            "ram_total_gb": stats["ram_total_gb"],
            "total_tasks": total_tasks,
            "active_tasks": active_tasks,
            "paused_tasks": paused_tasks,
            "failed_tasks_24h": failed_count,
            "running_scheduler_jobs": running_jobs,
            "error_tasks": error_tasks
        }
    except Exception as e:
        logger.error(f"Error in /status: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/tasks", response_model=List[TaskOut])
def list_tasks():
    """List all scheduled tasks."""
    try:
        tasks = database.get_tasks(DB_PATH)
        results = []
        for t in tasks:
            # Fetch real-time next run date from APScheduler if active
            next_run = None
            if t["status"] == "active":
                job = scheduler.get_job(str(t["id"]))
                if job:
                    next_run = job.next_run_time
            
            # Format datetime
            created_at_val = t["created_at"]
            if isinstance(created_at_val, str):
                try:
                    created_at_val = datetime.datetime.fromisoformat(created_at_val)
                except ValueError:
                    created_at_val = datetime.datetime.now()

            results.append(TaskOut(
                id=t["id"],
                name=t["name"],
                command=t["command"],
                schedule_type=t["schedule_type"],
                schedule_expr=t["schedule_expr"],
                retry_count=t["retry_count"],
                watch_file=t["watch_file"],
                watch_event=t["watch_event"],
                status=t["status"],
                created_at=created_at_val,
                next_run_at=next_run
            ))
        return results
    except Exception as e:
        logger.error(f"Error in /tasks: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/tasks", response_model=TaskOut)
def create_task(task: TaskCreate):
    """Add a new task to database and scheduler."""
    # Check duplicate
    existing = database.get_task_by_name(DB_PATH, task.name)
    if existing:
        raise HTTPException(status_code=400, detail=f"Task with name '{task.name}' already exists.")
        
    try:
        task_id = database.add_task(DB_PATH, task)
        db_task = database.get_task_by_id(DB_PATH, task_id)
        if not db_task:
            raise HTTPException(status_code=500, detail="Failed to retrieve created task.")
            
        # Schedule task
        scheduler_module.sync_task_to_scheduler(scheduler, DB_PATH, db_task)
        
        # Sync file watchers
        tasks = database.get_tasks(DB_PATH)
        watcher_manager.sync_watchers(tasks)
        
        # Get next run
        next_run = None
        job = scheduler.get_job(str(task_id))
        if job:
            next_run = job.next_run_time
            
        created_at_val = db_task["created_at"]
        if isinstance(created_at_val, str):
            created_at_val = datetime.datetime.fromisoformat(created_at_val)

        return TaskOut(
            id=db_task["id"],
            name=db_task["name"],
            command=db_task["command"],
            schedule_type=db_task["schedule_type"],
            schedule_expr=db_task["schedule_expr"],
            retry_count=db_task["retry_count"],
            watch_file=db_task["watch_file"],
            watch_event=db_task["watch_event"],
            status=db_task["status"],
            created_at=created_at_val,
            next_run_at=next_run
        )
    except Exception as e:
        logger.error(f"Error creating task: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/tasks/{task_id}")
def delete_task(task_id: int):
    """Delete a task."""
    db_task = database.get_task_by_id(DB_PATH, task_id)
    if not db_task:
        raise HTTPException(status_code=404, detail="Task not found.")
        
    try:
        database.delete_task(DB_PATH, task_id)
        
        # Remove from scheduler
        job_id_str = str(task_id)
        if scheduler.get_job(job_id_str):
            scheduler.remove_job(job_id_str)
            
        # Sync watchers
        tasks = database.get_tasks(DB_PATH)
        watcher_manager.sync_watchers(tasks)
        
        return {"message": f"Task {task_id} deleted successfully."}
    except Exception as e:
        logger.error(f"Error deleting task {task_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/tasks/{task_id}/pause")
def pause_task(task_id: int):
    """Pause a task."""
    db_task = database.get_task_by_id(DB_PATH, task_id)
    if not db_task:
        raise HTTPException(status_code=404, detail="Task not found.")
        
    try:
        database.update_task_status(DB_PATH, task_id, "paused")
        database.update_task_next_run(DB_PATH, task_id, None)
        
        # Remove from scheduler
        job_id_str = str(task_id)
        if scheduler.get_job(job_id_str):
            scheduler.remove_job(job_id_str)
            
        # Sync watchers
        tasks = database.get_tasks(DB_PATH)
        watcher_manager.sync_watchers(tasks)
        
        return {"message": f"Task {task_id} paused successfully."}
    except Exception as e:
        logger.error(f"Error pausing task {task_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/tasks/{task_id}/resume")
def resume_task(task_id: int):
    """Resume a paused task."""
    db_task = database.get_task_by_id(DB_PATH, task_id)
    if not db_task:
        raise HTTPException(status_code=404, detail="Task not found.")
        
    try:
        database.update_task_status(DB_PATH, task_id, "active")
        
        # Resync to scheduler
        db_task["status"] = "active"
        scheduler_module.sync_task_to_scheduler(scheduler, DB_PATH, db_task)
        
        # Sync watchers
        tasks = database.get_tasks(DB_PATH)
        watcher_manager.sync_watchers(tasks)
        
        return {"message": f"Task {task_id} resumed successfully."}
    except Exception as e:
        logger.error(f"Error resuming task {task_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/tasks/{task_id}/run")
def run_task(task_id: int, background_tasks: BackgroundTasks):
    """Run a task immediately."""
    db_task = database.get_task_by_id(DB_PATH, task_id)
    if not db_task:
        raise HTTPException(status_code=404, detail="Task not found.")
        
    try:
        # Run execution task in FastAPI background worker
        background_tasks.add_task(
            scheduler_module.execute_task_subprocess,
            DB_PATH,
            db_task["id"],
            db_task["name"],
            db_task["command"],
            db_task["retry_count"]
        )
        return {"message": f"Task '{db_task['name']}' triggered immediately."}
    except Exception as e:
        logger.error(f"Error running task {task_id} manually: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/logs")
def get_logs(task_name: Optional[str] = None, limit: int = 50):
    """Retrieve execution logs."""
    try:
        logs = database.get_logs(DB_PATH, task_name=task_name, limit=limit)
        return logs
    except Exception as e:
        logger.error(f"Error retrieving logs: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/shutdown")
def shutdown():
    """Graceful shutdown endpoint."""
    def stop_server():
        time.sleep(0.5)
        watcher_manager.stop()
        scheduler.shutdown(wait=False)
        clean_pid_file()
        logger.info("Daemon server exited via shutdown endpoint request.")
        os._exit(0)
        
    threading.Thread(target=stop_server, daemon=True).start()
    return {"message": "Shutting down Routie Daemon IPC server..."}

def start_daemon():
    import uvicorn
    if is_daemon_running():
        print("Daemon is already running.")
        sys.exit(0)
    print(f"Starting Routie Daemon on {HOST}:{PORT}...")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")

if __name__ == "__main__":
    start_daemon()
