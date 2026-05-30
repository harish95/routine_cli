import pytest
import datetime
from routine_cli.models import TaskCreate, ScheduleType
from routine_cli.scheduler import build_trigger
from routine_cli.database import init_db, add_task, get_tasks, get_task_by_id

def test_pydantic_validation():
    # Valid interval task
    t1 = TaskCreate(
        name="test-interval",
        command="echo 123",
        schedule_type=ScheduleType.INTERVAL,
        schedule_expr="30",
        retry_count=2
    )
    assert t1.name == "test-interval"
    assert t1.schedule_expr == "30"
    
    # Invalid interval
    with pytest.raises(ValueError):
        TaskCreate(
            name="test-invalid-interval",
            command="echo 123",
            schedule_type=ScheduleType.INTERVAL,
            schedule_expr="not_an_int"
        )
        
    # Valid cron task
    t2 = TaskCreate(
        name="test-cron",
        command="python task.py",
        schedule_type=ScheduleType.CRON,
        schedule_expr="*/5 * * * *"
    )
    assert t2.schedule_type == ScheduleType.CRON

    # Invalid cron expression
    with pytest.raises(ValueError):
        TaskCreate(
            name="test-invalid-cron",
            command="python task.py",
            schedule_type=ScheduleType.CRON,
            schedule_expr="*/5 * * *"
        )

def test_build_trigger():
    # Test interval trigger
    trigger = build_trigger(ScheduleType.INTERVAL, "15")
    assert trigger is not None
    
    # Test cron trigger
    trigger_cron = build_trigger(ScheduleType.CRON, "0 9 * * *")
    assert trigger_cron is not None

    # Test daily trigger
    trigger_daily = build_trigger(ScheduleType.DAILY, "14:30:00")
    assert trigger_daily is not None

def test_sqlite_operations(tmp_path):
    db_file = str(tmp_path / "test_sched.db")
    init_db(db_file)
    
    # Add a task
    t = TaskCreate(
        name="db-task",
        command="echo DB",
        schedule_type=ScheduleType.INTERVAL,
        schedule_expr="10"
    )
    
    task_id = add_task(db_file, t)
    assert task_id > 0
    
    # Get all tasks
    tasks = get_tasks(db_file)
    assert len(tasks) == 1
    assert tasks[0]["name"] == "db-task"
    assert tasks[0]["command"] == "echo DB"
    
    # Get by id
    task_by_id = get_task_by_id(db_file, task_id)
    assert task_by_id is not None
    assert task_by_id["name"] == "db-task"
