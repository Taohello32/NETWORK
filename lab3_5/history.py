# -*- coding: utf-8 -*-
import datetime
import re

HISTORY_FILE = "operation_history.log"

def record_log(user_id, action, detail=""):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_line = f"[{timestamp}] 用户: {user_id} | 操作: {action} | 详情: {detail}\n"
    try:
        with open(HISTORY_FILE, "a", encoding="utf-8") as f:
            f.write(log_line)
    except Exception as e:
        print(f"记录日志失败: {e}")

def query_logs(time_kw="", user_kw="", action_kw=""):
    """根据关键字筛选日志"""
    results = []
    if not __import__('os').path.exists(HISTORY_FILE):
        return results
        
    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if time_kw and time_kw not in line: continue
            if user_kw and f"用户: {user_kw}" not in line: continue
            if action_kw and action_kw not in line: continue
            results.append(line.strip())
    return results