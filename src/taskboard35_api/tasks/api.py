"""HTTP routes for tasks."""

from __future__ import annotations

from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException

from . import store as store_module
from .schemas import Task, TaskCreate
from .store import TaskStore, get_task_store

router = APIRouter()
logger = structlog.get_logger()

StoreDep = Annotated[TaskStore, Depends(get_task_store)]


@router.post("/tasks", status_code=201, response_model=Task)
def create_task(body: TaskCreate, store: StoreDep) -> Task:
    """Create a task."""
    try:
        task = store.add(body.title, body.due_date)
    except store_module.TaskLimitReachedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except store_module.TaskStoreUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Task store unavailable") from exc
    logger.info("task_created", id=task.id)
    return task


@router.get("/tasks", response_model=list[Task])
def list_tasks(store: StoreDep) -> list[Task]:
    """List all tasks, oldest first."""
    try:
        return store.list()
    except store_module.TaskStoreUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Task store unavailable") from exc
