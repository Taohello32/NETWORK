# -*- coding: utf-8 -*-
import json
import os
import threading
import hashlib
import datetime

USER_FILE = "user_data.json"
_lock = threading.Lock()

def _hash_password(password: str, salt: str) -> str:
    """密码加盐哈希"""
    return hashlib.sha256((password + salt).encode('utf-8')).hexdigest()

def _create_user_dict(password: str, role: str, display_name: str) -> dict:
    salt = os.urandom(16).hex()
    return {
        "salt": salt,
        "passwordHash": _hash_password(password, salt),
        "role": role,
        "username": display_name,
        "failedLoginCount": 0,
        "lockedUntil": None
    }

# 初始用户数据 (需要手动计算哈希)
def _init_default_users():
    return {
        "888": _create_user_dict("888", "user", "普通顾客"),
        "admin": _create_user_dict("admin", "admin", "系统管理员")
    }

def _load() -> dict:
    with _lock:
        if not os.path.exists(USER_FILE):
            data = _init_default_users()
            with open(USER_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
            return data
        with open(USER_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

def _save(data: dict):
    with _lock:
        with open(USER_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

def register(username: str, password: str) -> bool:
    data = _load()
    if username in data: return False
    data[username] = _create_user_dict(password, "user", f"顾客_{username}")
    _save(data)
    return True

def login(username: str, password: str) -> dict:
    data = _load()
    user = data.get(username)
    if not user: return None

    now = datetime.datetime.now()
    
    # 1. 检查锁定状态
    if user.get("lockedUntil"):
        locked_until = datetime.datetime.strptime(user["lockedUntil"], "%Y-%m-%d %H:%M:%S")
        if now < locked_until:
            remaining = (locked_until - now).seconds
            print(f"账号已锁定，请在 {remaining} 秒后重试。")
            return None
        else:
            # 锁定时间已过，重置错误次数
            user["failedLoginCount"] = 0
            user["lockedUntil"] = None

    # 2. 验证密码
    expected_hash = _hash_password(password, user["salt"])
    if expected_hash == user["passwordHash"]:
        # 登录成功，重置错误次数
        user["failedLoginCount"] = 0
        user["lockedUntil"] = None
        _save(data)
        return {"username": username, "role": user["role"], "display_name": user["username"]}
    else:
        # 登录失败，增加错误次数
        user["failedLoginCount"] = user.get("failedLoginCount", 0) + 1
        if user["failedLoginCount"] >= 3:
            lock_time = now + datetime.timedelta(minutes=1)
            user["lockedUntil"] = lock_time.strftime("%Y-%m-%d %H:%M:%S")
            print("连续3次密码错误，账号锁定1分钟！")
        else:
            print(f"密码错误，已尝试 {user['failedLoginCount']} 次，3次将锁定。")
        _save(data)
        return None