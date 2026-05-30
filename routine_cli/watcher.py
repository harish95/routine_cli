import os
import threading
from pathlib import Path
from typing import Dict, List, Any
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from routine_cli.utils import logger
from routine_cli.scheduler import execute_task_subprocess

class TaskFileWatcherHandler(FileSystemEventHandler):
    def __init__(self, db_path: str, task: Dict[str, Any]):
        self.db_path = db_path
        self.task_id = task["id"]
        self.task_name = task["name"]
        self.command = task["command"]
        self.retry_count = task["retry_count"]
        self.watch_file_path = os.path.abspath(task["watch_file"])
        self.watch_event = task["watch_event"] or "modified"

    def _trigger_task(self, event_path: str):
        logger.info(f"File Watcher triggered for task '{self.task_name}' due to change in: {event_path}")
        # Run subprocess execution in a separate daemon thread to avoid blocking watchdog
        thread = threading.Thread(
            target=execute_task_subprocess,
            args=(self.db_path, self.task_id, self.task_name, self.command, self.retry_count),
            daemon=True
        )
        thread.start()

    def _check_and_trigger(self, src_path: str, is_dir: bool, event_type: str):
        if self.watch_event != event_type:
            return
            
        target = self.watch_file_path
        current = os.path.abspath(src_path)
        
        # Trigger conditions:
        # 1. Exact match (file or directory)
        # 2. Or the target is a directory and current is a file/dir inside target
        if current == target:
            self._trigger_task(current)
        elif os.path.isdir(target):
            # Check if current is inside target directory
            try:
                if Path(target) in Path(current).parents:
                    self._trigger_task(current)
            except Exception:
                pass

    def on_modified(self, event):
        self._check_and_trigger(event.src_path, event.is_directory, "modified")

    def on_created(self, event):
        self._check_and_trigger(event.src_path, event.is_directory, "created")

    def on_deleted(self, event):
        self._check_and_trigger(event.src_path, event.is_directory, "deleted")


class WatcherManager:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.observer: Optional[Observer] = None
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if not self.observer:
                self.observer = Observer()
                self.observer.start()
                logger.info("Watchdog file watcher observer started.")

    def stop(self) -> None:
        with self._lock:
            if self.observer:
                self.observer.stop()
                self.observer.join()
                self.observer = None
                logger.info("Watchdog file watcher observer stopped.")

    def sync_watchers(self, tasks: List[Dict[str, Any]]) -> None:
        """Reschedules and refreshes file watching jobs."""
        with self._lock:
            if not self.observer:
                logger.warning("Observer is not running, cannot sync watchers.")
                return
                
            # Recreate observer to clean up all existing schedules
            self.observer.stop()
            self.observer.join()
            
            self.observer = Observer()
            self.observer.start()
            
            active_watch_count = 0
            
            for task in tasks:
                if task["status"] != "active" or not task["watch_file"]:
                    continue
                    
                watch_path = os.path.abspath(task["watch_file"])
                
                # Determine which directory to schedule for watching.
                # If target path does not exist, watch its parent directory if possible.
                path_to_observe = watch_path
                if not os.path.exists(watch_path):
                    parent_path = os.path.dirname(watch_path)
                    if os.path.exists(parent_path):
                        path_to_observe = parent_path
                    else:
                        logger.warning(
                            f"Cannot watch path '{watch_path}' for task '{task['name']}' "
                            f"as neither the path nor its parent directory exists."
                        )
                        continue
                elif os.path.isfile(watch_path):
                    path_to_observe = os.path.dirname(watch_path)
                    
                try:
                    handler = TaskFileWatcherHandler(self.db_path, task)
                    # Monitor recursively if watch_path is a directory
                    recursive = os.path.isdir(watch_path)
                    
                    self.observer.schedule(handler, path=path_to_observe, recursive=recursive)
                    active_watch_count += 1
                    logger.info(f"Configured file watcher for task '{task['name']}' monitoring '{watch_path}'.")
                except Exception as e:
                    logger.error(f"Error scheduling file watcher for task '{task['name']}' on '{watch_path}': {e}")
                    
            logger.info(f"File watchers synced. Active watching tasks: {active_watch_count}")
