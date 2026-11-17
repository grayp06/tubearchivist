"""test activity log"""

# pylint: disable=redefined-outer-name,unused-argument

import pytest
from common.src import activity
from common.src.activity import ActivityLog
from common.src.env_settings import EnvironmentSettings
from task.src.task_queue import TaskQueue


@pytest.fixture
def state_dir(tmp_path, monkeypatch):
    """state store in temporary folder, clean context"""
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    activity.set_request_user(None)
    activity.set_task_context(None)
    yield
    activity.set_request_user(None)
    activity.set_task_context(None)


def test_task_lifecycle(state_dir):
    """queued task is busy, then running, then done with times"""
    queue = TaskQueue()
    task_id = queue.enqueue("update_subscribed", trigger="schedule")

    entry = ActivityLog().get_by_task(task_id)
    assert entry["status"] == "busy"
    assert entry["trigger"] == "schedule"
    assert entry["category"] == "task"
    assert entry["title"] == "Rescan your Subscriptions"
    assert entry["started"] is None
    assert entry["finished"] is None

    queue.claim_next()
    entry = ActivityLog().get_by_task(task_id)
    assert entry["status"] == "running"
    assert entry["started"] is not None
    assert entry["finished"] is None

    queue.finish(task_id, "SUCCESS", result="Found 3 videos")
    entry = ActivityLog().get_by_task(task_id)
    assert entry["status"] == "success"
    assert entry["result"] == "Found 3 videos"
    assert entry["finished"] >= entry["started"]


def test_task_retry_and_failure(state_dir):
    """retry goes back to busy, failure is recorded"""
    queue = TaskQueue()
    task_id = queue.enqueue("download_pending")
    queue.claim_next()
    started = ActivityLog().get_by_task(task_id)["started"]

    queue.retry(task_id, 10)
    entry = ActivityLog().get_by_task(task_id)
    assert entry["status"] == "busy"
    assert entry["started"] == started

    queue.finish(task_id, "FAILURE", result="boom")
    entry = ActivityLog().get_by_task(task_id)
    assert entry["status"] == "failed"
    assert entry["result"] == "boom"


def test_trigger_from_context(state_dir):
    """user request and chained tasks get their trigger"""
    activity.set_request_user("admin")
    user_task = TaskQueue().enqueue(
        "extract_download", {"youtube_ids": "abc def"}
    )
    activity.set_request_user(None)

    activity.set_task_context("parent")
    chained = TaskQueue().enqueue("download_pending")

    entry = ActivityLog().get_by_task(user_task)
    assert entry["trigger"] == "user"
    assert entry["username"] == "admin"
    assert entry["detail"] == "abc def"
    assert ActivityLog().get_by_task(chained)["trigger"] == "system"


def test_track_action(state_dir):
    """synchronous action logged with outcome"""
    activity.set_request_user("admin")
    log = ActivityLog()
    with log.track("delete_video", "Delete Video", detail="abc"):
        pass

    with log.track("delete_video", "Delete Video", detail="xyz") as outcome:
        outcome.update({"status": "failed", "result": "not found"})

    with pytest.raises(ValueError):
        with log.track("delete_channel", "Delete Channel"):
            raise ValueError("broken")

    entries, total = log.get_list()
    assert total == 3
    assert [i["status"] for i in entries] == ["failed", "failed", "success"]
    assert entries[0]["result"] == "broken"
    assert all(i["category"] == "action" for i in entries)
    assert all(i["username"] == "admin" for i in entries)
    assert all(i["finished"] is not None for i in entries)

    entries, total = log.get_list(status="success")
    assert total == 1
    assert entries[0]["detail"] == "abc"


def test_clear_keeps_active(state_dir):
    """clearing the log keeps busy and running entries"""
    queue = TaskQueue()
    busy = queue.enqueue("update_subscribed")
    with ActivityLog().track("delete_video", "Delete Video"):
        pass

    ActivityLog().clear()
    entries, total = ActivityLog().get_list()
    assert total == 1
    assert entries[0]["task_id"] == busy
