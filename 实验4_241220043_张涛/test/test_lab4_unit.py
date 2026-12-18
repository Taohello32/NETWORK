# -*- coding: utf-8 -*-
import copy
import pytest
import db_hotel
import db_user
import db_evaluate

BASE_HOTEL_DATA = copy.deepcopy(db_hotel.DEFAULT_DATA)


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_hotel, "HOTEL_FILE", str(tmp_path / "hotel.json"))
    monkeypatch.setattr(db_user, "USER_FILE", str(tmp_path / "user.json"))
    monkeypatch.setattr(db_evaluate, "EVAL_FILE", str(tmp_path / "evaluate.json"))
    monkeypatch.setattr(db_hotel, "DEFAULT_DATA", copy.deepcopy(BASE_HOTEL_DATA))
    yield


def test_01_default_hotels():
    assert len(db_hotel.get_all_hotels()) == 3


def test_02_search_rujia():
    res = db_hotel.search_hotels("如家")
    assert res and res[0]["hotelId"] == "H001"


def test_03_search_city_shanghai():
    ids = [h["hotelId"] for h in db_hotel.search_hotels("上海")]
    assert "H001" in ids and "H002" in ids


def test_04_search_shenzhen():
    res = db_hotel.search_hotels("深圳")
    assert res and res[0]["city"] == "深圳"


def test_05_get_hotel_not_exist():
    assert db_hotel.get_hotel("NOT_EXIST") is None


def test_06_rooms_by_hotel():
    rooms = db_hotel.get_rooms_by_hotel("H001")
    assert len(rooms) == 2
    assert {r["roomTypeId"] for r in rooms} == {"RT001", "RT002"}


def test_07_get_room_type_price():
    assert db_hotel.get_room_type("RT001")["price"] == 299.0


def test_08_inventory_default():
    inv = db_hotel.get_inventory_info("RT001", "2030-01-01")
    assert inv["total"] == 10
    assert inv["available"] == 10
    assert inv["price"] == 299.0


def test_09_update_daily_price():
    db_hotel.update_daily_price("RT001", "2030-01-01", 399.0)
    assert db_hotel.get_inventory_info("RT001", "2030-01-01")["price"] == 399.0


def test_10_reserve_inventory_success():
    assert db_hotel.reserve_inventory("RT001", "2030-01-02") is True
    assert db_hotel.get_inventory_info("RT001", "2030-01-02")["available"] == 9


def test_11_reserve_inventory_until_empty():
    for _ in range(10):
        assert db_hotel.reserve_inventory("RT001", "2030-01-03") is True
    assert db_hotel.reserve_inventory("RT001", "2030-01-03") is False


def test_12_release_inventory_not_exceed_total():
    db_hotel.get_inventory_info("RT001", "2030-01-04")
    db_hotel.release_inventory("RT001", "2030-01-04")
    inv = db_hotel.get_inventory_info("RT001", "2030-01-04")
    assert inv["available"] <= inv["total"]


def test_13_update_hotel_and_room():
    assert db_hotel.update_hotel_info("H001", "新简介", 4.7) is True
    h = db_hotel.get_hotel("H001")
    assert h["description"] == "新简介" and h["score"] == 4.7
    assert db_hotel.update_room_info("RT001", "豪华大床房", 399.0, "新描述") is True
    assert db_hotel.get_room_type("RT001")["price"] == 399.0


def test_14_evaluate_default_and_average():
    assert db_evaluate.get_hotel_score("H001") == 5.0
    db_evaluate.add_evaluation("B1", 5, "很好", "H001")
    db_evaluate.add_evaluation("B2", 3, "一般", "H001")
    assert db_evaluate.check_evaluated("B1") is True
    assert db_evaluate.get_hotel_score("H001") == 4.0


def test_15_register_login_lock():
    assert db_user.register("u_test", "123456") is True
    assert db_user.login("u_test", "123456") is not None
    assert db_user.login("u_test", "wrong") is None