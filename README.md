# Routie: Windows CLI Task Scheduler

A production-grade, colorful, and highly interactive Python-based Task Scheduler CLI for Windows. Routie manages automated scripting tasks (Python, batch, PowerShell, EXEs, and shell commands) with persistent database logging, peak resource tracking (CPU & RAM), file automation watchers, and a live terminal dashboard.

---

## 🚀 Quick Start

To run the application, you can either call it as a Python module or run its registered executable commands (`routine` or `routie`).

### Option A: Run via Python (Instant)
Run the following from the root directory of this project:
```cmd
python -m routine_cli.cli
```

### Option B: Configure Windows Global Shortcut
During installation, Python registers `routine` and `routie` executables. To call them from any terminal:
1. Open the Windows Start menu, search for **Edit the system environment variables**, and open it.
2. Click **Environment Variables...** at the bottom.
3. Under **User variables**, select **Path** and click **Edit...**.
4. Click **New** and add: `C:\Users\haris\AppData\Roaming\Python\Python314\Scripts`
5. Click **OK** to save and open a **new** command prompt. You can now type `routine` anywhere!

---

## 💻 1. Interactive Command Console Shell
If you start the CLI without any arguments (e.g. typing `routine` or `python -m routine_cli.cli`), Routie enters a **persistent interactive shell session**:

* It automatically checks and starts the background scheduler daemon invisibly.
* It displays an interactive prompt `routie> ` where you can manage all tasks continuously.

```text
    ____              __  _    
   / __ \____  __  __/ /_(_)__ 
  / /_/ / __ \/ / / / __/ / _ \
 / _, _/ /_/ / /_/ / /_/ /  __/
/_/ |_|\____/\__,_/\__/_/\___/ 
                               
routie> list
routie> logs
routie> exit
```

---

## 📝 2. Command Reference

All commands below can be run either **inside the interactive shell** (drop the `routine` prefix) or **directly in the Windows terminal** (keep the `routine` prefix).

### 2.1 Daemon Management
* **Start Daemon**: `routine daemon start` (Spawns the scheduler daemon invisibly in the background).
* **Stop Daemon**: `routine daemon stop` (Gracefully terminates scheduler trigger loops and file watchers).
* **Check Status**: `routine daemon status` (Prints system CPU/RAM usage and task summary counts).

### 2.2 Task Scheduling (`add`)
Add tasks with specific scheduling parameters. Exactly **one** schedule type option must be specified:

| Option | Format | Description | Example |
|---|---|---|---|
| `--interval` | Integer | Triggers execution every N seconds | `add -n task1 -c "echo hi" --interval 10` |
| `--cron` | 5/6 field Unix | standard cron expression | `add -n task2 -c "python bkp.py" --cron "0 9 * * *"` |
| `--one-time` | `YYYY-MM-DD HH:MM:SS` | Runs exactly once at the future date | `add -n task3 -c "calc" --one-time "2026-06-01 12:00:00"` |
| `--daily` | `HH:MM:SS` or `HH:MM` | Runs every day at specified time | `add -n task4 -c "echo morning" --daily "08:30:00"` |
| `--weekly` | `day_of_week,time` | Runs weekly (e.g. mon, tue, wed, 0-6) | `add -n task5 -c "echo week" --weekly "mon,09:00:00"` |
| `--monthly` | `day_of_month,time` | Runs monthly (e.g. 1-31, last) | `add -n task6 -c "echo month" --monthly "1,12:00:00"` |

#### Optional Modifiers:
* `--retries <N>`: Retries task N times (0 to 10) on non-zero exit codes.
* `--watch-file <path>`: Runs task immediately whenever a file or directory is updated.
* `--watch-event <modified/created/deleted>`: Specifies which file trigger to listen for (default: `modified`).

### 2.3 Task Control
* **List Tasks**: `routine list` (Renders a colorful table of task configurations and next scheduled run times).
* **Pause Task**: `routine pause <id>` (Temporarily halts schedules for a task).
* **Resume Task**: `routine resume <id>` (Re-enables schedule execution for a paused task).
* **Run Manually**: `routine run <id>` (Triggers task execution immediately in a background worker thread).
* **Remove Task**: `routine remove <id>` (Permanently deletes task configuration from scheduler database).

### 2.4 History Logs
* **View History**: `routine logs` (Lists recent task runs, including execution duration, exit codes, and output previews).
* **Filter by Task**: `routine logs --task <name>` (Filters log outputs).
* **Set Limit**: `routine logs --limit <number>` (Sets max logs retrieved, default 20).

---

## 📊 3. Live TUI Dashboard
To open the live fullscreen terminal monitoring dashboard, run:
```cmd
routine dashboard
```
* **System Resources**: Displays real-time progress bars of system-wide CPU and RAM memory usage.
* **Task Table**: Showcases active schedules and real-time next execution clocks.
* **Live Logs**: Tail representation of the latest task outputs, execution durations, and exit codes.
* **Exit**: Press **`q`** or **`ESC`** keys to exit.

---

## 🛠️ 4. System Design & Configurations

* **Database Persistence**: Task data and historical logs are saved inside `routine_scheduler.db` (SQLite).
* **Log Files**: Server events, scheduler actions, and trigger warnings are appended inside `routie.log`.
* **Process Resource Tracking**: When tasks execute, a background monitor hooks the subprocess to capture peak CPU percentage and memory utilization (RAM RSS).
* **Environment Config**: Customize daemon ports and database names in `.env`:
  ```ini
  ROUTIE_DB_PATH=routine_scheduler.db
  ROUTIE_PORT=18273
  ROUTIE_HOST=127.0.0.1
  ROUTIE_LOG_LEVEL=info
  ```
