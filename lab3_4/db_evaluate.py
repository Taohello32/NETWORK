# -*- coding: utf-8 -*-
import json
import os
import threading

EVAL_FILE = "evaluate_data.json"
_lock = threading.Lock()

def _load() -> dict:
    with _lock:
        if not os.path.exists(EVAL_FILE):
            return {"evaluations": {}}
        with open(EVAL_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

def _save(data: dict):
    with _lock:
        with open(EVAL_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

def add_evaluation(booking_no: str, score: int, comment: str, hotel_id: str):
    data = _load()
    data["evaluations"][booking_no] = {
        "bookingNo": booking_no,
        "score": score,
        "comment": comment,
        "hotelId": hotel_id
    }
    _save(data)
    return True

def get_hotel_score(hotel_id: str) -> float:
    """计算某酒店的平均得分"""
    data = _load()
    scores = [e["score"] for e in data["evaluations"].values() if e["hotelId"] == hotel_id]
    if not scores:
        return 5.0 # 默认5.0分
    return round(sum(scores) / len(scores), 1)

def check_evaluated(booking_no: str) -> bool:
    data = _load()
    return booking_no in data["evaluations"]