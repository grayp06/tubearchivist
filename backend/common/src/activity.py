"""
functionality:
- persistent activity log of background tasks and user actions
- background tasks get an entry when queued, marked busy until they start
- entries record the actual start and end of the work
- stored in the state db next to the task queue
"""

import json
import threading
import time
from contextlib import contextmanager

from common.src.state_store import StateBase

# status values of an activity entry
BUSY = "busy"  # scheduled or queued, waiting to start
RUNNING = "running"
SUCCESS = "success"
FAILED = "failed"
STOPPED = "stopped"

# what initiated the activity
TRIGGER_USER = "user"
TRIGGER_SCHEDULE = "schedule"
TRIGGER_SYSTEM = "system"

CATEGORY_TASK = "task"
CATEGORY_ACTION = "action"

FINAL_STATUS = {
    "SUCCESS": SUCCESS,
    "FAILURE": FAILED,
    "FAILED": FAILED,
    "REVOKED": STOPPED,
}

_CONTEXT = threading.local()


def set_request_user(username: str | None) -> None:
    """remember the user of the current request in this thread"""
    _CONTEXT.username = username


def get_request_user() -> str | None:
    """user of the current request in this thread, if any"""
    return getattr(_CONTEXT, "username", None)


def set_task_context(task_id: str | None) -> None:
    """mark this process as running a background task"""
    _CONTEXT.task_id = task_id


def get_task_context() -> str | None:
    """task id this process is running, if any"""
    return getattr(_CONTEXT, "task_id", None)


def default_trigger() -> str:
    """guess the trigger of a new task from the current context"""
    if get_task_context():
        return TRIGGER_SYSTEM

    if get_request_user():
        return TRIGGER_USER

    return TRIGGER_SYSTEM


TASK_DETAIL_KEYS: dict[str, str] = {
    "extract_download": "youtube_ids",
    "subscribe_to": "url_str",
    "index_playlists": "channel_id",
    "restore_backup": "filename",
    "check_reindex": "data",
}


def describe_task(name: str, kwargs: dict | None) -> str | None:
    """build a short human readable detail from the task arguments"""
    if not kwargs:
        return None

    key = TASK_DETAIL_KEYS.get(name)
    value = kwargs.get(key) if key else None
    if not value:
        return None

    if isinstance(value, str):
        detail = value
    elif isinstance(value, list):
        ids = [
            i.get("url", str(i)) if isinstance(i, dict) else str(i)
            for i in value
        ]
        detail = " ".join(ids)
    else:
        detail = json.dumps(value)

    if len(detail) > 300:
        detail = detail[:297] + "..."

    return detail


class ActivityLog(StateBase):
    """interact with the activity log"""

    RETENTION: int = 60 * 60 * 24 * 30
    COLUMNS: list[str] = [
        "id",
        "task_id",
        "name",
        "title",
        "category",
        "trigger",
        "username",
        "status",
        "detail",
        "result",
        "created",
        "started",
        "finished",
    ]

    def add(
        self,
        name: str,
        title: str,
        category: str,
        trigger: str,
        status: str = BUSY,
        task_id: str | None = None,
        detail: str | None = None,
        username: str | None = None,
    ) -> int:
        """create new entry, returns id"""
        now = time.time()
        started = now if status == RUNNING else None
        cursor = self.conn.execute(
            "INSERT INTO activity (task_id, name, title, category, trigger, "
            + "username, status, detail, created, started) "
            + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                task_id,
                name,
                title,
                category,
                trigger,
                username,
                status,
                detail,
                now,
                started,
            ),
        )
        self._purge(now)

        return cursor.lastrowid

    def add_task(
        self,
        task_id: str,
        name: str,
        kwargs: dict | None = None,
        trigger: str | None = None,
    ) -> int:
        """log a queued background task, busy until it starts"""
        # pylint: disable=import-outside-toplevel
        from task.src.task_config import TASK_CONFIG

        title = (TASK_CONFIG.get(name) or {}).get("title") or name
        return self.add(
            name=name,
            title=title,
            category=CATEGORY_TASK,
            trigger=trigger or default_trigger(),
            task_id=task_id,
            detail=describe_task(name, kwargs),
            username=get_request_user(),
        )

    def task_started(self, task_id: str) -> None:
        """the task process actually started"""
        self.conn.execute(
            "UPDATE activity SET status = ?, "
            + "started = COALESCE(started, ?) WHERE task_id = ?",
            (RUNNING, time.time(), task_id),
        )

    def task_retry(self, task_id: str, run_after: float) -> None:
        """task waits to run again"""
        when = time.strftime("%H:%M:%S", time.localtime(run_after))
        self.conn.execute(
            "UPDATE activity SET status = ?, result = ? WHERE task_id = ?",
            (BUSY, f"Retry scheduled at {when}", task_id),
        )

    def task_finished(
        self, task_id: str, status: str, result: str | None = None
    ) -> None:
        """the task ended, status as stored by the task runner"""
        self.finish_by(
            "task_id", task_id, FINAL_STATUS.get(status, FAILED), result
        )

    def finish(
        self, entry_id: int, status: str, result: str | None = None
    ) -> None:
        """end an entry by id"""
        self.finish_by("id", entry_id, status, result)

    def finish_by(
        self, column: str, value, status: str, result: str | None
    ) -> None:
        """set final status of entry"""
        if column not in ("id", "task_id"):
            raise ValueError(f"invalid column: {column}")

        now = time.time()
        self.conn.execute(
            "UPDATE activity SET status = ?, result = ?, finished = ?, "
            + f"started = COALESCE(started, ?) WHERE {column} = ?",
            (status, result, now, now, value),
        )

    @contextmanager
    def track(
        self,
        name: str,
        title: str,
        detail: str | None = None,
        trigger: str = TRIGGER_USER,
    ):
        """
        log a synchronous action from start to end
        set "status" and "result" on the yielded dict to change the outcome
        """
        entry_id = self.add(
            name=name,
            title=title,
            category=CATEGORY_ACTION,
            trigger=trigger,
            status=RUNNING,
            detail=detail,
            username=get_request_user(),
        )
        outcome: dict = {"result": None, "status": SUCCESS}
        try:
            yield outcome
        except BaseException as err:
            self.finish(entry_id, FAILED, str(err) or type(err).__name__)
            raise

        self.finish(entry_id, outcome["status"], outcome["result"])

    def get_list(
        self,
        page: int = 1,
        page_size: int = 50,
        status: str | None = None,
        category: str | None = None,
        trigger: str | None = None,
    ) -> tuple[list[dict], int]:
        """get entries newest first, returns entries and total count"""
        where, params = [], []
        for column, value in (
            ("status", status),
            ("category", category),
            ("trigger", trigger),
        ):
            if value:
                where.append(f"{column} = ?")
                params.append(value)

        where_sql = f" WHERE {' AND '.join(where)}" if where else ""
        total = self.conn.execute(
            f"SELECT COUNT(*) FROM activity{where_sql}", params
        ).fetchone()[0]
        rows = self.conn.execute(
            f"SELECT {', '.join(self.COLUMNS)} FROM activity{where_sql} "
            + "ORDER BY created DESC, id DESC LIMIT ? OFFSET ?",
            [*params, page_size, (max(page, 1) - 1) * page_size],
        ).fetchall()

        return [dict(zip(self.COLUMNS, row)) for row in rows], total

    def get_by_task(self, task_id: str) -> dict | None:
        """get entry of task"""
        row = self.conn.execute(
            f"SELECT {', '.join(self.COLUMNS)} FROM activity "
            + "WHERE task_id = ?",
            (task_id,),
        ).fetchone()

        return dict(zip(self.COLUMNS, row)) if row else None

    def clear(self) -> int:
        """delete all finished entries, returns count"""
        cursor = self.conn.execute(
            "DELETE FROM activity WHERE status NOT IN (?, ?)",
            (BUSY, RUNNING),
        )
        return cursor.rowcount

    def _purge(self, now: float) -> None:
        """remove old finished entries"""
        self.conn.execute(
            "DELETE FROM activity WHERE finished IS NOT NULL "
            + "AND finished < ?",
            (now - self.RETENTION,),
        )


def log_safe(func, *args, **kwargs) -> None:
    """write to the activity log without breaking the caller"""
    try:
        func(*args, **kwargs)
    except Exception as err:  # pylint: disable=broad-exception-caught
        print(f"[activity] failed to write log: {type(err).__name__}: {err}")
