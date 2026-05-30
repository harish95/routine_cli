import os
import sys
import time
import requests
import typer
from typing import Optional
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from pyfiglet import Figlet

# CLI setup
app = typer.Typer(help="Routie: A production-grade, colorful Python Task Scheduler CLI for Windows.")
daemon_app = typer.Typer(help="Manage the Routie background daemon process.")
app.add_typer(daemon_app, name="daemon")

console = Console()

# Resolve Host and Port (same defaults as utils.py)
HOST = os.getenv("ROUTIE_HOST", "127.0.0.1")
PORT = int(os.getenv("ROUTIE_PORT", "18273"))
DAEMON_URL = f"http://{HOST}:{PORT}"
PID_FILE = "routie.pid"

def is_daemon_running() -> bool:
    import psutil
    if os.path.exists(PID_FILE):
        try:
            with open(PID_FILE, "r") as f:
                pid = int(f.read().strip())
            if psutil.pid_exists(pid):
                return True
        except (ValueError, OSError):
            pass
    return False

def call_api(method: str, path: str, json_data: dict = None) -> Optional[dict]:
    url = f"{DAEMON_URL}{path}"
    try:
        if method == "GET":
            r = requests.get(url, timeout=3.0)
        elif method == "POST":
            r = requests.post(url, json=json_data, timeout=3.0)
        elif method == "DELETE":
            r = requests.delete(url, timeout=3.0)
        else:
            return None
            
        if r.status_code == 200:
            return r.json()
        else:
            try:
                detail = r.json().get("detail", r.text)
            except Exception:
                detail = r.text
            console.print(f"[bold red]Error: {detail}[/bold red]")
            raise typer.Exit(code=1)
    except requests.exceptions.ConnectionError:
        console.print("[bold red]Error: Could not connect to Routie daemon.[/bold red]")
        console.print("Ensure the daemon is running by executing: [bold cyan]routie daemon start[/bold cyan]")
        raise typer.Exit(code=1)

# ----------------- Daemon Commands -----------------

@daemon_app.command("start")
def daemon_start():
    """Start the background daemon process."""
    if is_daemon_running():
        console.print("[yellow]Routie daemon is already running.[/yellow]")
        return
        
    console.print("[cyan]Launching Routie daemon in background...[/cyan]")
    try:
        import subprocess
        # Flags to run process in background, detached without opening a console window on Windows
        CREATE_NO_WINDOW = 0x08000000
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        subprocess.Popen(
            [sys.executable, "-m", "routine_cli.daemon"],
            creationflags=CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        
        # Wait a moment for startup
        time.sleep(1.5)
        if is_daemon_running():
            console.print("[bold green][SUCCESS] Routie daemon started successfully.[/bold green]")
        else:
            console.print("[bold red][ERROR] Failed to start Routie daemon. Check routie.log for details.[/bold red]")
    except Exception as e:
        console.print(f"[bold red]Failed to start daemon: {e}[/bold red]")

@daemon_app.command("stop")
def daemon_stop():
    """Stop the running background daemon."""
    if not is_daemon_running():
        console.print("[yellow]Routie daemon is not running.[/yellow]")
        return
        
    console.print("[cyan]Requesting daemon shutdown...[/cyan]")
    try:
        r = requests.post(f"{DAEMON_URL}/shutdown", timeout=3.0)
        if r.status_code == 200:
            console.print("[bold green][SUCCESS] Daemon shutdown requested. Verifying...[/bold green]")
            for _ in range(5):
                time.sleep(0.5)
                if not is_daemon_running():
                    console.print("[bold green][SUCCESS] Daemon stopped successfully.[/bold green]")
                    return
            console.print("[yellow]Daemon shutdown is taking longer than expected.[/yellow]")
        else:
            console.print(f"[bold red]Shutdown endpoint failed: {r.text}[/bold red]")
    except requests.exceptions.ConnectionError:
        # If it drops immediately, it might be stopped
        time.sleep(0.5)
        if not is_daemon_running():
            console.print("[bold green][SUCCESS] Daemon stopped successfully.[/bold green]")
        else:
            console.print("[bold red][ERROR] Connection failed, but daemon process is still running.[/bold red]")

@daemon_app.command("status")
def daemon_status():
    """Check the status of the daemon and system resource usage."""
    if not is_daemon_running():
        console.print(Panel("[bold red]Daemon Status: OFFLINE[/bold red]", expand=False))
        return
        
    res = call_api("GET", "/status")
    if res:
        # Render a nice Status Panel
        status_text = (
            f"[bold green]Status:[/bold green] Active / Online\n"
            f"[bold cyan]Uptime:[/bold cyan] Running\n\n"
            f"[bold]System Metrics:[/bold]\n"
            f"  CPU Usage:  {res['cpu_percent']}%\n"
            f"  RAM Usage:  {res['ram_percent']}% ({res['ram_used_gb']:.2f} GB / {res['ram_total_gb']:.2f} GB)\n\n"
            f"[bold]Task Summary:[/bold]\n"
            f"  Total Tasks:      {res['total_tasks']}\n"
            f"  Active Tasks:     {res['active_tasks']}\n"
            f"  Paused Tasks:     {res['paused_tasks']}\n"
            f"  Failed (Last 24h): {res['failed_tasks_24h']}\n"
            f"  Active Watchers/Jobs: {res['running_scheduler_jobs']}"
        )
        console.print(Panel(status_text, title="[bold green]Routie Scheduler Daemon[/bold green]", expand=False))

# ----------------- Task Management Commands -----------------

@app.command("add")
def add_task(
    name: str = typer.Option(..., "--name", "-n", help="Unique name for the task."),
    command: str = typer.Option(..., "--cmd", "-c", help="Shell command or script path to execute."),
    cron: Optional[str] = typer.Option(None, "--cron", help="Cron expression, e.g. '*/5 * * * *'"),
    interval: Optional[int] = typer.Option(None, "--interval", help="Interval execution in seconds."),
    one_time: Optional[str] = typer.Option(None, "--one-time", help="One-time execution datetime (YYYY-MM-DD HH:MM:SS)."),
    daily: Optional[str] = typer.Option(None, "--daily", help="Daily execution time (HH:MM or HH:MM:SS)."),
    weekly: Optional[str] = typer.Option(None, "--weekly", help="Weekly schedule (day_of_week,HH:MM:SS) e.g., 'mon,09:00:00'."),
    monthly: Optional[str] = typer.Option(None, "--monthly", help="Monthly schedule (day_of_month,HH:MM:SS) e.g., '1,09:00:00'."),
    retries: int = typer.Option(0, "--retries", "-r", help="Number of execution retries on failure (0-10)."),
    watch_file: Optional[str] = typer.Option(None, "--watch-file", help="File or directory path to monitor for changes."),
    watch_event: str = typer.Option("modified", "--watch-event", help="Event to watch for: modified, created, deleted."),
):
    """Create and schedule a new task."""
    # Count schedule types
    schedules = {
        "cron": cron,
        "interval": interval,
        "one_time": one_time,
        "daily": daily,
        "weekly": weekly,
        "monthly": monthly
    }
    provided_schedules = {k: v for k, v in schedules.items() if v is not None}
    
    if len(provided_schedules) > 1:
        console.print("[bold red]Error: Please specify only ONE schedule type.[/bold red]")
        raise typer.Exit(code=1)
    elif len(provided_schedules) == 0:
        # Prompt for interval if none specified
        console.print("[yellow]No schedule type provided. Defaulting to 60 seconds interval.[/yellow]")
        schedule_type = "interval"
        schedule_expr = "60"
    else:
        schedule_type, val = list(provided_schedules.items())[0]
        schedule_expr = str(val)
        
    payload = {
        "name": name,
        "command": command,
        "schedule_type": schedule_type,
        "schedule_expr": schedule_expr,
        "retry_count": retries,
        "watch_file": watch_file,
        "watch_event": watch_event
    }
    
    res = call_api("POST", "/tasks", payload)
    if res:
        console.print(f"[bold green][SUCCESS] Task '{res['name']}' added and scheduled successfully (ID: {res['id']}).[/bold green]")

@app.command("list")
def list_tasks():
    """List all configured tasks and their scheduling details."""
    tasks = call_api("GET", "/tasks")
    if not tasks:
        console.print("[yellow]No tasks configured.[/yellow]")
        return
        
    table = Table(title="[bold cyan]Scheduled Tasks[/bold cyan]", show_header=True, header_style="bold magenta")
    table.add_column("ID", style="dim", width=4)
    table.add_column("Name", style="bold green")
    table.add_column("Command", style="yellow")
    table.add_column("Schedule", style="cyan")
    table.add_column("Status", style="bold")
    table.add_column("Next Run", style="blue")
    table.add_column("File Watcher", style="italic")
    
    for t in tasks:
        status_color = "green" if t["status"] == "active" else "yellow"
        if t["status"] == "error":
            status_color = "red"
            
        next_run_str = "N/A"
        if t["next_run_at"]:
            # Parse and format
            try:
                dt = datetime.datetime.fromisoformat(t["next_run_at"].replace("Z", "+00:00"))
                next_run_str = dt.strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                next_run_str = str(t["next_run_at"])
                
        watcher_str = "None"
        if t["watch_file"]:
            filename = os.path.basename(t["watch_file"])
            watcher_str = f"{filename} ({t['watch_event']})"
            
        table.add_row(
            str(t["id"]),
            t["name"],
            t["command"],
            f"{t['schedule_type']} ({t['schedule_expr']})",
            f"[{status_color}]{t['status']}[/{status_color}]",
            next_run_str,
            watcher_str
        )
        
    console.print(table)

@app.command("remove")
def remove_task(task_id: int = typer.Argument(..., help="ID of the task to delete.")):
    """Delete a task from the scheduler."""
    res = call_api("DELETE", f"/tasks/{task_id}")
    if res:
        console.print(f"[bold green][SUCCESS] {res['message']}[/bold green]")

@app.command("pause")
def pause_task(task_id: int = typer.Argument(..., help="ID of the task to pause.")):
    """Pause execution of a task."""
    res = call_api("POST", f"/tasks/{task_id}/pause")
    if res:
        console.print(f"[bold green][SUCCESS] {res['message']}[/bold green]")

@app.command("resume")
def resume_task(task_id: int = typer.Argument(..., help="ID of the task to resume.")):
    """Resume execution of a paused task."""
    res = call_api("POST", f"/tasks/{task_id}/resume")
    if res:
        console.print(f"[bold green][SUCCESS] {res['message']}[/bold green]")

@app.command("run")
def run_task_immediately(task_id: int = typer.Argument(..., help="ID of the task to run immediately.")):
    """Manually execute a task once right now."""
    res = call_api("POST", f"/tasks/{task_id}/run")
    if res:
        console.print(f"[bold green][SUCCESS] {res['message']}[/bold green]")

@app.command("logs")
def show_logs(
    task_name: Optional[str] = typer.Option(None, "--task", "-t", help="Filter logs by task name."),
    limit: int = typer.Option(20, "--limit", "-l", help="Number of recent logs to show.")
):
    """View execution logs and resource usage history."""
    path = f"/logs?limit={limit}"
    if task_name:
        path += f"&task_name={task_name}"
        
    logs = call_api("GET", path)
    if not logs:
        console.print("[yellow]No logs found.[/yellow]")
        return
        
    table = Table(title="[bold magenta]Task Execution History[/bold magenta]", show_header=True, header_style="bold green")
    table.add_column("Time", style="cyan")
    table.add_column("Task Name", style="bold yellow")
    table.add_column("Dur (s)", style="blue")
    table.add_column("Code", style="bold")
    table.add_column("Peak CPU", style="magenta")
    table.add_column("Peak RAM", style="magenta")
    table.add_column("Output Preview", style="dim", max_width=40)
    
    for log in logs:
        # Format code
        code = log["exit_code"]
        code_str = "SUCCESS" if code == 0 else f"ERR ({code})"
        code_color = "green" if code == 0 else "red"
        
        # Format time
        start_str = log["start_time"]
        try:
            dt = datetime.datetime.fromisoformat(start_str)
            time_display = dt.strftime("%m-%d %H:%M:%S")
        except Exception:
            time_display = start_str
            
        dur = f"{log['duration_seconds']:.2f}" if log["duration_seconds"] is not None else "Pending"
        
        # Peak stats
        cpu = f"{log['peak_cpu_percent']:.1f}%" if log["peak_cpu_percent"] is not None else "-"
        ram = f"{log['peak_ram_mb']:.1f} MB" if log["peak_ram_mb"] is not None else "-"
        
        # Output snippet
        out = (log["stdout"] or "").strip()
        err = (log["stderr"] or "").strip()
        preview = out[:40].replace("\n", " ") if out else err[:40].replace("\n", " ")
        if not preview:
            preview = "-"
            
        table.add_row(
            time_display,
            log["task_name"],
            dur,
            f"[{code_color}]{code_str}[/{code_color}]",
            cpu,
            ram,
            preview
        )
        
    console.print(table)

@app.command("dashboard")
def run_dashboard():
    """Launch the interactive terminal UI dashboard."""
    if not is_daemon_running():
        console.print("[bold red]Error: Daemon is offline. Start the daemon first to use the dashboard: 'routie daemon start'[/bold red]")
        return
        
    # Import inside function to avoid startup lag
    from routine_cli.tui import start_dashboard
    start_dashboard()

def start_interactive_shell():
    # 1. Start daemon if offline
    if not is_daemon_running():
        console.print("[cyan]Daemon is offline. Starting Routie background scheduler daemon...[/cyan]")
        try:
            CREATE_NO_WINDOW = 0x08000000
            CREATE_NEW_PROCESS_GROUP = 0x00000200
            import subprocess
            subprocess.Popen(
                [sys.executable, "-m", "routine_cli.daemon"],
                creationflags=CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            time.sleep(1.5)
            if is_daemon_running():
                console.print("[bold green][SUCCESS] Background daemon started.[/bold green]")
            else:
                console.print("[bold red][ERROR] Failed to start background daemon automatically.[/bold red]")
        except Exception as e:
            console.print(f"[bold red]Failed to start daemon: {e}[/bold red]")
            
    # 2. Print Welcome Banner
    fig = Figlet(font="slant")
    console.print(f"[magenta]{fig.renderText('Routie')}[/magenta]")
    console.print(Panel(
        "[bold cyan]Routie Interactive Command Shell[/bold cyan]\n"
        "Manage your tasks continuously. Type commands directly.\n"
        "Examples: [bold yellow]list[/bold yellow], [bold yellow]add -n myjob -c \"echo hi\" -r 2 --interval 10[/bold yellow], [bold yellow]logs[/bold yellow], [bold yellow]dashboard[/bold yellow]\n"
        "Type [bold red]exit[/bold red] or [bold red]quit[/bold red] to close the shell.",
        title="[bold magenta]Interactive Session[/bold magenta]"
    ))
    
    import shlex
    import click
    import typer.main
    
    while True:
        try:
            cmd_line = console.input("[bold magenta]routie>[/bold magenta] ").strip()
            if not cmd_line:
                continue
            if cmd_line.lower() in ("exit", "quit", "q"):
                break
                
            # Parse command line
            args = shlex.split(cmd_line)
            
            # Retrieve underlying click command group
            click_app = typer.main.get_command(app)
            try:
                # Run CLI command with standalone_mode=False
                click_app(args, standalone_mode=False)
            except click.exceptions.ClickException as e:
                e.show()
            except click.exceptions.Exit:
                pass
            except SystemExit:
                pass
            except Exception as e:
                console.print(f"[bold red]Command Error: {e}[/bold red]")
        except KeyboardInterrupt:
            console.print("\n[yellow]Use 'exit' to close the shell.[/yellow]")
        except EOFError:
            break

@app.callback(invoke_without_command=True)
def main(ctx: typer.Context):
    if ctx.invoked_subcommand is None:
        start_interactive_shell()

if __name__ == "__main__":
    app()
