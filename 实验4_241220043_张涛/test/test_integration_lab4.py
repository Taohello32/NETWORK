# -*- coding: utf-8 -*-
import copy
import datetime
import builtins
import pytest

import db_hotel
import db_order
import db_user
import db_evaluate
import history
from hotel_system import BookingService, BookingStatus

BASE_HOTEL_DATA = copy.deepcopy(db_hotel.DEFAULT_DATA)


@pytest.fixture(autouse=True)
def isolated_all(tmp_path, monkeypatch):
    monkeypatch.setattr(db_hotel, "HOTEL_FILE", str(tmp_path / "hotel.json"))
    monkeypatch.setattr(db_order, "ORDER_FILE", str(tmp_path / "order.json"))
    monkeypatch.setattr(db_user, "USER_FILE", str(tmp_path / "user.json"))
    monkeypatch.setattr(db_evaluate, "EVAL_FILE", str(tmp_path / "eval.json"))
    monkeypatch.setattr(history, "HISTORY_FILE", str(tmp_path / "history.log"))
    monkeypatch.setattr(db_hotel, "DEFAULT_DATA", copy.deepcopy(BASE_HOTEL_DATA))
    monkeypatch.setattr(builtins, "input", lambda *args, **kwargs: "n")
    yield


def test_full_journey_five_modules():
    # 1. 用户模块：注册、登录
    assert db_user.register("it_user", "pwd") is True
    assert db_user.login("it_user", "pwd") is not None

    # 2. 酒店模块：搜索、房型
    hotels = db_hotel.search_hotels("如家")
    assert hotels and hotels[0]["hotelId"] == "H001"
    room = db_hotel.get_rooms_by_hotel("H001")[0]

    # 3. 订单模块 + 预订服务：创建、支付、入住、退房
    future = (datetime.date.today() + datetime.timedelta(days=5)).strftime("%Y-%m-%d")
    order = BookingService.create_booking(
        "it_user", "H001", [{"roomTypeId": room["roomTypeId"], "date": future}], "idk-integration-1"
    )
    assert order["status"] == BookingStatus.PENDING_PAYMENT

    BookingService.pay_callback(order["bookingNo"])
    assert db_order.get_booking(order["bookingNo"])["status"] == BookingStatus.CONFIRMED

    BookingService.check_in(order["bookingNo"], "admin")
    BookingService.check_out_and_evaluate(order["bookingNo"], "admin")
    assert db_order.get_booking(order["bookingNo"])["status"] == BookingStatus.COMPLETED

    # 4. 评价模块
    db_evaluate.add_evaluation(order["bookingNo"], 5, "集成测试好评", "H001")
    assert db_evaluate.check_evaluated(order["bookingNo"]) is True
    assert db_evaluate.get_hotel_score("H001") == 5.0

    # 5. 日志模块
    logs = history.query_logs(user_kw="it_user")
    assert any("创建多房预订" in line for line in logs)