# -*- coding: utf-8 -*-
import json
import os
import threading

ORDER_FILE = "order_data.json"
_order_lock = threading.Lock()

def _load_orders() -> dict:
    with _order_lock:
        if not os.path.exists(ORDER_FILE):
            return {"bookings": {}, "idempotency_cache": {}}
        with open(ORDER_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

def _save_orders(data: dict):
    with _order_lock:
        with open(ORDER_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

def get_idempotent_order(idempotency_key: str) -> dict:
    data = _load_orders()
    b_no = data["idempotency_cache"].get(idempotency_key)
    return data["bookings"].get(b_no) if b_no else None

def save_booking(booking_dict: dict, idempotency_key: str):
    data = _load_orders()
    data["bookings"][booking_dict["bookingNo"]] = booking_dict
    if idempotency_key:
        data["idempotency_cache"][idempotency_key] = booking_dict["bookingNo"]
    _save_orders(data)

def get_booking(booking_no: str) -> dict:
    return _load_orders()["bookings"].get(booking_no)

def update_booking(booking_no: str, updates: dict):
    data = _load_orders()
    if booking_no in data["bookings"]:
        data["bookings"][booking_no].update(updates)
        _save_orders(data)

def get_all_bookings() -> dict:
    return _load_orders()["bookings"]