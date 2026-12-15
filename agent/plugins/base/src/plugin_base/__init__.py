"""API 1: shared persistence, without plugin or host dependencies."""

from .storage import BaseError, JsonStore, Snapshot, Workspace, result_json

__version__ = "1.0.0"
API_VERSION = 1
__all__ = ["API_VERSION", "BaseError", "JsonStore", "Snapshot", "Workspace", "result_json"]
