# -*- coding: utf-8 -*-
import json
import os
import threading
import datetime
import uuid

ORDER_FILE = "order_data.json"
_order_lock = threading.Lock()

def _load_orders() -> dict:
    with _order_lock:
        if not os.path.exists(ORDER_FILE): return {"bookings": {}}
        with open(ORDER_FILE, "r", encoding="utf-8") as f: return json.load(f)

def _save_orders(data: dict):
    with _order_lock:
        with open(ORDER_FILE, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=4)

def init_mock_orders():
    """如果数据为空，为'888'账号注入5条历史记录，确保数据丰富度"""
    data = _load_orders()
    if not data["bookings"]:
        now = datetime.datetime.now()
        statuses = ["已完成", "已完成", "已退款", "已入住", "已确认"]
        for i in range(5):
            b_no = f"HIS_{uuid.uuid4().hex[:6].upper()}"
            date_str = (now - datetime.timedelta(days=10-i)).strftime("%Y-%m-%d")
            data["bookings"][b_no] = {
                "bookingNo": b_no,
                "userId": "888",
                "hotelId": "H001",
                "createTime": (now - datetime.timedelta(days=12-i)).strftime("%Y-%m-%d %H:%M:%S"),
                "expireTime": (now - datetime.timedelta(days=12-i) + datetime.timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S"),
                "items": [{"roomTypeId": "RT001", "date": date_str, "price": 299.0}],
                "totalAmount": 299.0,
                "status": statuses[i],
                "idk": f"IDK_HIS_{i}"
            }
        _save_orders(data)
        print(">>> 已为账号 '888' 初始化 5 条历史订单数据 <<<")

def save_booking(order: dict):
    data = _load_orders()
    data["bookings"][order["bookingNo"]] = order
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

def check_and_cancel_timeout():
    """检查并取消超时（1分钟）未支付订单"""
    data = _load_orders()
    now = datetime.datetime.now()
    changed = False
    for b_no, order in data["bookings"].items():
        if order["status"] == "待支付":
            expire_time = datetime.datetime.strptime(order["expireTime"], "%Y-%m-%d %H:%M:%S")
            if now > expire_time:
                order["status"] = "已取消"
                changed = True
                print(f"\n[系统提示] 订单 {b_no} 超时未支付，已自动取消。")
                
                # 需要在这里释放库存（由 hotel_system 层调用相关逻辑，此处只改状态）
    if changed:
        _save_orders(data)
    return data["bookings"]