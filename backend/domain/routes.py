"""Assemble book, timing, permission and publication endpoints."""
from fastapi import APIRouter
from domain import patch_routes,recording_routes,timing_routes

router=APIRouter()
for module in (recording_routes,timing_routes,patch_routes):
    router.include_router(module.router)
