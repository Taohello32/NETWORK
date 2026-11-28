# -*- coding: utf-8 -*-
import json
import os
import threading

USER_FILE = "user_data.json"
_lock = threading.Lock()

DEFAULT_USERS = {
    "888": {"password": "888", "role": "user", "username": "普通顾客"},
    "admin": {"password": "admin", "role": "admin", "username": "系统管理员"}
}

def _load() -> dict:
    with _lock:
        if not os.path.exists(USER_FILE):
            with open(USER_FILE, "w", encoding="utf-8") as f:
                json.dump(DEFAULT_USERS, f, ensure_ascii=False, indent=4)
            return DEFAULT_USERS
        with open(USER_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

def _save(data: dict):
    with _lock:
        with open(USER_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

def register(username: str, password: str) -> bool:
    data = _load()
    if username in data:
        return False
    data[username] = {"password": password, "role": "user", "username": f"顾客_{username}"}
    _save(data)
    return True

def login(username: str, password: str) -> dict:
    data = _load()
    user = data.get(username)
    if user and user["password"] == password:
        return {"username": username, "role": user["role"], "display_name": user["username"]}
    return None