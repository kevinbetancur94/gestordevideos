"""API local: rutas del contrato sobre un `Backend` real o falso."""

from core.buildinfo import VERSION

APP_VERSION = VERSION if VERSION != "dev" else "0.1.0"
