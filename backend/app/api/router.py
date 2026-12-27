from fastapi import APIRouter

from app.api.routes import (
    admin,
    admin_console,
    agent,
    auth,
    checkpoints,
    compute,
    dataset_pipeline,
    datasets,
    evaluations,
    events,
    experiments,
    google_drive,
    health,
    imports,
    models,
    notifications,
    overview,
    platform,
    projects,
    scheduler,
    system,
    tokenizers,
    training,
    tutorial,
    workers,
    ws,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(admin.router)
api_router.include_router(admin_console.router)
api_router.include_router(agent.router)
api_router.include_router(google_drive.router)
api_router.include_router(imports.router)
api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(models.router)
api_router.include_router(datasets.router)
api_router.include_router(dataset_pipeline.router)
api_router.include_router(training.router)
api_router.include_router(checkpoints.router)
api_router.include_router(events.router)
api_router.include_router(tokenizers.router)
api_router.include_router(platform.router)
api_router.include_router(system.router)
api_router.include_router(overview.router)
api_router.include_router(tutorial.router)
api_router.include_router(compute.router)
api_router.include_router(notifications.router)
api_router.include_router(workers.router)
api_router.include_router(scheduler.router)
api_router.include_router(experiments.router)
api_router.include_router(evaluations.router)
api_router.include_router(ws.router)
