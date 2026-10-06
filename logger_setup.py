"""
logger_setup.py
Centralized dual-logging infrastructure for multi-task Playwright automation.
Provides global run logging and dynamic per-task file logging handlers.
"""

import logging
import os
import sys
from typing import Dict

# Global registry to hold active per-task file handlers
_TASK_HANDLERS: Dict[str, logging.Handler] = {}


def setup_global_logger(
    name: str = "app", log_dir: str = "reports/logs"
) -> logging.Logger:
    """Configures main application logger with console and global file sinks."""
    os.makedirs(log_dir, exist_ok=True)
    os.makedirs(os.path.join(log_dir, "tasks"), exist_ok=True)

    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)

    # Prevent handler duplication if invoked multiple times
    if logger.hasHandlers():
        return logger

    formatter = logging.Formatter(
        "[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console Handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # Global Run Log File Handler
    global_log_path = os.path.join(log_dir, "global_run.log")
    global_file_handler = logging.FileHandler(
        global_log_path, mode="a", encoding="utf-8"
    )
    global_file_handler.setFormatter(formatter)
    logger.addHandler(global_file_handler)

    return logger


def attach_task_log_handler(
    task_id: str,
    logger_name: str = "app",
    tasks_dir: str = "reports/logs/tasks",
) -> logging.Handler:
    """Attaches a dedicated per-task file handler to stream task-specific logs."""
    os.makedirs(tasks_dir, exist_ok=True)
    logger = logging.getLogger(logger_name)

    task_log_file = os.path.join(tasks_dir, f"{task_id}.log")
    file_handler = logging.FileHandler(
        task_log_file, mode="w", encoding="utf-8"
    )

    formatter = logging.Formatter(
        f"[%(asctime)s] [{task_id}] [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(formatter)

    # Filter to only record logs matching this specific task_id
    class TaskFilter(logging.Filter):
        def filter(self, record):
            return getattr(record, "task_id", task_id) == task_id

    file_handler.addFilter(TaskFilter())
    logger.addHandler(file_handler)

    _TASK_HANDLERS[task_id] = file_handler
    return file_handler


def detach_task_log_handler(
    task_id: str, logger_name: str = "app"
) -> logging.Handler:
    """Flushes and removes a task's dedicated log handler upon completion."""
    logger = logging.getLogger(logger_name)
    handler = _TASK_HANDLERS.pop(task_id, None)

    if handler:
        handler.flush()
        handler.close()
        logger.removeHandler(handler)

    return handler