import os
import time
import datetime
import requests
import msvcrt
from rich.console import Console
from rich.layout import Layout
from rich.panel import Panel
from rich.table import Table
from rich.live import Live
from rich.progress import Progress, BarColumn, TextColumn
from pyfiglet import Figlet

# Host and Port settings (synchronized with CLI/utils)
HOST = os.getenv("ROUTIE_HOST", "127.0.0.1")
PORT = int(os.getenv("ROUTIE_PORT", "18273"))
DAEMON_URL = f"http://{HOST}:{PORT}"

console = Console()

def make_layout() -> Layout:
    layout = Layout()
    layout.split_column(
        Layout(name="header", size=4),
        Layout(name="body", ratio=1),
        Layout(name="logs", size=8),
        Layout(name="footer", size=3)
    )
    layout["body"].split_row(
        Layout(name="system", ratio=1),
        Layout(name="tasks", ratio=2)
    )
    return layout

def get_header_panel(status_online: bool) -> Panel:
    title = "ROUTIE  AUTOMATION  DASHBOARD"
    time_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    status_indicator = "[bold green][ONLINE][/bold green]" if status_online else "[bold red][OFFLINE][/bold red]"
    
    header_table = Table.grid(expand=True)
    header_table.add_column(justify="left", ratio=1)
    header_table.add_column(justify="right", ratio=1)
    header_table.add_row(
        f"[bold magenta]{title}[/bold magenta]",
        f"{status_indicator}  |  [cyan]{time_str}[/cyan]"
    )
    
    return Panel(header_table, style="bold cyan")

def get_system_panel(status_data: dict) -> Panel:
    cpu = status_data.get("cpu_percent", 0.0)
    ram = status_data.get("ram_percent", 0.0)
    used_gb = status_data.get("ram_used_gb", 0.0)
    total_gb = status_data.get("ram_total_gb", 0.0)
    
    # Progress bars for CPU and RAM
    cpu_progress = Progress(
        TextColumn("[bold]CPU: [/bold]"),
        BarColumn(bar_width=20),
        TextColumn("[bold blue]{task.percentage:>3.0f}%[/bold blue]")
    )
    cpu_task = cpu_progress.add_task("cpu", total=100)
    cpu_progress.update(cpu_task, completed=cpu)
    
    ram_progress = Progress(
        TextColumn("[bold]RAM: [/bold]"),
        BarColumn(bar_width=20),
        TextColumn("[bold magenta]{task.percentage:>3.0f}%[/bold magenta]")
    )
    ram_task = ram_progress.add_task("ram", total=100)
    ram_progress.update(ram_task, completed=ram)
    
    stats_table = Table.grid(padding=1)
    stats_table.add_row(cpu_progress.make_tasks_table(cpu_progress.tasks))
    stats_table.add_row(ram_progress.make_tasks_table(ram_progress.tasks))
    stats_table.add_row(f"[dim]RAM: {used_gb:.2f} GB / {total_gb:.2f} GB[/dim]")
    
    summary_text = (
        f"\n[bold]Metrics Summary:[/bold]\n"
        f" Total Tasks:  {status_data.get('total_tasks', 0)}\n"
        f" Active Jobs:  {status_data.get('running_scheduler_jobs', 0)}\n"
        f" Failed (24h): [red]{status_data.get('failed_tasks_24h', 0)}[/red]"
    )
    
    combined_table = Table.grid()
    combined_table.add_row(stats_table)
    combined_table.add_row(summary_text)
    
    return Panel(combined_table, title="[bold green]System Resources[/bold green]")

def get_tasks_panel(tasks: list) -> Panel:
    table = Table(expand=True, show_header=True, header_style="bold blue")
    table.add_column("ID", width=4, style="dim")
    table.add_column("Name", style="bold yellow")
    table.add_column("Schedule")
    table.add_column("Status", style="bold")
    table.add_column("Next Run", style="cyan")
    
    for t in tasks:
        status = t.get("status", "unknown")
        status_color = "green" if status == "active" else "yellow"
        if status == "error":
            status_color = "red"
            
        next_run_str = "N/A"
        next_run_val = t.get("next_run_at")
        if next_run_val:
            try:
                # Truncate and parse
                dt = datetime.datetime.fromisoformat(next_run_val.replace("Z", "+00:00"))
                next_run_str = dt.strftime("%H:%M:%S")
            except Exception:
                next_run_str = str(next_run_val)[:19]
                
        table.add_row(
            str(t.get("id", "")),
            t.get("name", ""),
            f"{t.get('schedule_type', '')} ({t.get('schedule_expr', '')})",
            f"[{status_color}]{status}[/{status_color}]",
            next_run_str
        )
        
    return Panel(table, title="[bold green]Active Scheduled Tasks[/bold green]")

def get_logs_panel(logs: list) -> Panel:
    table = Table(expand=True, show_header=True, header_style="bold magenta")
    table.add_column("Time", style="cyan", width=12)
    table.add_column("Task Name", style="bold yellow", width=15)
    table.add_column("Duration", style="blue", width=10)
    table.add_column("Exit Code", style="bold", width=10)
    table.add_column("Stdout Preview", style="dim")
    
    for log in logs[:6]:  # Limit to 6 items to fit panel nicely
        code = log.get("exit_code")
        code_str = "SUCCESS" if code == 0 else f"ERR ({code})"
        code_color = "green" if code == 0 else "red"
        
        start_str = log.get("start_time", "")
        time_display = start_str[11:19] if len(start_str) > 19 else start_str
        
        dur = f"{log.get('duration_seconds', 0.0):.2f}s" if log.get("duration_seconds") is not None else "-"
        
        out = (log.get("stdout") or "").strip()
        err = (log.get("stderr") or "").strip()
        preview = out[:60].replace("\n", " ") if out else err[:60].replace("\n", " ")
        if not preview:
            preview = "-"
            
        table.add_row(
            time_display,
            log.get("task_name", ""),
            dur,
            f"[{code_color}]{code_str}[/{code_color}]",
            preview
        )
        
    return Panel(table, title="[bold green]Recent Executions (Logs)[/bold green]")

def get_footer_panel() -> Panel:
    footer_text = "[bold yellow]Press 'q' or 'ESC' to exit the dashboard[/bold yellow]  |  Refresh Interval: 1.0s"
    return Panel(footer_text, justify="center", style="bold cyan")

def check_exit() -> bool:
    """Non-blocking Windows keyboard event checker."""
    if msvcrt.kbhit():
        ch = msvcrt.getch()
        if ch in (b'q', b'Q', b'\x1b'):  # 'q' or ESC
            return True
    return False

def start_dashboard() -> None:
    layout = make_layout()
    
    with Live(layout, refresh_per_second=4, screen=True) as live:
        while True:
            if check_exit():
                break
                
            # Fetch data from daemon API
            status_data = {}
            tasks_data = []
            logs_data = []
            online = False
            
            try:
                # Timeout quickly to avoid UI lag
                status_res = requests.get(f"{DAEMON_URL}/status", timeout=1.0)
                if status_res.status_code == 200:
                    status_data = status_res.json()
                    online = True
                    
                tasks_res = requests.get(f"{DAEMON_URL}/tasks", timeout=1.0)
                if tasks_res.status_code == 200:
                    tasks_data = tasks_res.json()
                    
                logs_res = requests.get(f"{DAEMON_URL}/logs?limit=10", timeout=1.0)
                if logs_res.status_code == 200:
                    logs_data = logs_res.json()
            except Exception:
                online = False
                
            # Update Layout Panels
            layout["header"].update(get_header_panel(online))
            layout["system"].update(get_system_panel(status_data))
            layout["tasks"].update(get_tasks_panel(tasks_data))
            layout["logs"].update(get_logs_panel(logs_data))
            layout["footer"].update(get_footer_panel())
            
            time.sleep(1.0)
            
    # Clear screen on exit
    console.clear()
