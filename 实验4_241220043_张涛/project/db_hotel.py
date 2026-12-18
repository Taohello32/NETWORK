# -*- coding: utf-8 -*-
import json
import os
import threading
import difflib
from typing import List, Dict, Any

HOTEL_FILE = "hotel_data.json"
_file_lock = threading.Lock()

DEFAULT_DATA = {
    "hotels": [
        {"hotelId": "H001", "name": "如家酒店(南京路步行街店)", "address": "黄浦区南京东路", "city": "上海", "status": "已发布", "description": "交通便利，靠近步行街", "score": 4.8},
        {"hotelId": "H002", "name": "汉庭酒店(人民广场店)", "address": "黄浦区西藏中路", "city": "上海", "status": "已发布", "description": "商务出行首选", "score": 4.5},
        {"hotelId": "H003", "name": "维也纳国际酒店", "address": "福田区福华路", "city": "深圳", "status": "已发布", "description": "欧式风情，舒适体验", "score": 4.9}
    ],
    "room_types": [
        {"roomTypeId": "RT001", "hotelId": "H001", "name": "大床房", "price": 299.0, "desc": "1.8米大床"},
        {"roomTypeId": "RT002", "hotelId": "H001", "name": "双床房", "price": 359.0, "desc": "两张1.2米床"},
        {"roomTypeId": "RT003", "hotelId": "H002", "name": "高级大床房", "price": 329.0, "desc": "含双早"},
        {"roomTypeId": "RT004", "hotelId": "H003", "name": "商务套房", "price": 599.0, "desc": "独立客厅"}
    ],
    "inventories": {} 
}

def _load_data() -> Dict[str, Any]:
    with _file_lock:
        if not os.path.exists(HOTEL_FILE):
            with open(HOTEL_FILE, "w", encoding="utf-8") as f:
                json.dump(DEFAULT_DATA, f, ensure_ascii=False, indent=4)
            return DEFAULT_DATA
        with open(HOTEL_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

def _save_data(data: Dict[str, Any]):
    with _file_lock:
        with open(HOTEL_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

def search_hotels(keyword: str) -> List[Dict[str, Any]]:
    if not isinstance(keyword, str):
        return []
    keyword = keyword.strip()
    if not keyword:
        return []
    data = _load_data()
    hotels = data.get("hotels", [])
    scored_hotels = []
    for h in hotels:
        score_name = difflib.SequenceMatcher(None, keyword, h["name"]).ratio()
        score_city = difflib.SequenceMatcher(None, keyword, h["city"]).ratio()
        max_score = max(score_name, score_city)
        if keyword in h["name"] or keyword in h["city"]:
            max_score += 0.5
        if max_score > 0.2:
            scored_hotels.append((max_score, h))
    scored_hotels.sort(key=lambda x: x[0], reverse=True)
    return [h[1] for h in scored_hotels[:5]]

def get_all_hotels() -> List[Dict[str, Any]]:
    return _load_data().get("hotels", [])

def get_hotel(hotel_id: str) -> dict:
    return next((h for h in _load_data()["hotels"] if h["hotelId"] == hotel_id), None)

def get_rooms_by_hotel(hotel_id: str) -> List[Dict[str, Any]]:
    return [rt for rt in _load_data().get("room_types", []) if rt["hotelId"] == hotel_id]

def get_room_type(room_type_id: str) -> Dict[str, Any]:
    return next((rt for rt in _load_data().get("room_types", []) if rt["roomTypeId"] == room_type_id), None)

def update_hotel_info(hotel_id: str, description: str, score: float = None):
    data = _load_data()
    for h in data["hotels"]:
        if h["hotelId"] == hotel_id:
            h["description"] = description
            if score is not None: h["score"] = score
            _save_data(data)
            return True
    return False

def update_room_info(room_type_id: str, name: str, price: float, desc: str):
    data = _load_data()
    for rt in data["room_types"]:
        if rt["roomTypeId"] == room_type_id:
            rt["name"] = name
            rt["price"] = price
            rt["desc"] = desc
            _save_data(data)
            return True
    return False

# ================= 新增：房态与库存管理 =================
def get_inventory_info(room_type_id: str, date: str) -> dict:
    """获取特定日期的库存与价格信息"""
    data = _load_data()
    inv_key = f"{room_type_id}_{date}"
    if inv_key not in data["inventories"]:
        # 初始化该日期的库存，默认价格取房型基础价格
        room = get_room_type(room_type_id)
        base_price = room["price"] if room else 0.0
        data["inventories"][inv_key] = {"total": 10, "available": 10, "stopSale": False, "price": base_price}
        _save_data(data)
    return data["inventories"][inv_key]

def update_daily_price(room_type_id: str, date: str, new_price: float):
    """动态调整某天的价格"""
    get_inventory_info(room_type_id, date) # 确保存在
    data = _load_data()
    inv_key = f"{room_type_id}_{date}"
    data["inventories"][inv_key]["price"] = new_price
    _save_data(data)
    return True

def reserve_inventory(room_type_id: str, date: str, idempotency_key: str = None) -> bool:
    inv_info = get_inventory_info(room_type_id, date)
    data = _load_data()
    inv_key = f"{room_type_id}_{date}"
    inv = data["inventories"][inv_key]
    if inv["available"] > 0 and not inv["stopSale"]:
        inv["available"] -= 1
        _save_data(data)
        return True
    return False

def release_inventory(room_type_id: str, date: str):
    get_inventory_info(room_type_id, date)
    data = _load_data()
    inv_key = f"{room_type_id}_{date}"
    inv = data["inventories"].get(inv_key)
    if inv and inv["available"] < inv["total"]:
        inv["available"] += 1
        _save_data(data)