"""Consistent JSON envelope: {"success": bool, "data": ...} or {"success": false, "error": {...}}."""
from flask import jsonify


def ok(data=None, status: int = 200):
    return jsonify({"success": True, "data": data}), status


def fail(code: str, message: str, status: int, details=None):
    err = {"code": code, "message": message}
    if details:
        err["details"] = details
    return jsonify({"success": False, "error": err}), status
