"""Explicit domain routers with stable endpoint names and SDK grouping."""

from fastapi import FastAPI

from . import devices, evidence, identity, memory, operations, organizations


def mount_domain_routers(app: FastAPI) -> None:
    for module in (identity, devices, organizations, evidence, memory, operations):
        app.include_router(module.router)
