"""Роутеры раздела 11 (36 путей)."""
from . import auth, company, diagnoses, health, monitoring, profile, uploads, wheel

ROUTERS = [auth.router, company.router, profile.router, uploads.router, monitoring.router, diagnoses.router,
           wheel.router, health.router]
