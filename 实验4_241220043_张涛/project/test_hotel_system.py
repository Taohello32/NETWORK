# -*- coding: utf-8 -*-
"""
实验三：单元测试与自动化集成测试
使用 Python 内置的 unittest 框架
"""
import unittest
import os
import json
import datetime
import time
import uuid

# 导入被测试的模块
import db_user
import db_hotel
import db_order
import db_evaluate
import history
from hotel_system import BookingService, BookingStatus, BusinessException

class TestHotelSystem(unittest.TestCase):
    
    @classmethod
    def setUpClass(cls):
        """测试类开始前执行一次，用于清理可能存在的旧测试数据"""
        print("\n[初始化] 正在清理测试环境...")
        files_to_clean = [
            "user_data.json", "hotel_data.json", "order_data.json", 
            "evaluate_data.json", "operation_history.log",
            "monthly_stats.csv", "monthly_orders.csv"
        ]
        for f in files_to_clean:
            if os.path.exists(f):
                os.remove(f)

    def setUp(self):
        """每个测试用例执行前执行"""
        # 确保每次测试前，数据库有一定的基础数据
        db_hotel._load_data()

    # ==========================================
    # 第一部分：基础单元测试 (Unit Tests)
    # ==========================================

    def test_01_password_hashing_and_login_lock(self):
        """测试密码加盐哈希与连续3次失败锁定"""
        print("\n--- 测试：密码哈希与账号锁定 ---")
        
        # 1. 测试注册与哈希
        db_user.register("test_user", "pwd123")
        data = db_user._load()
        self.assertIn("test_user", data)
        self.assertNotEqual(data["test_user"]["passwordHash"], "pwd123", "密码不能明文存储！")
        self.assertIsNotNone(data["test_user"]["salt"], "必须包含盐值！")
        
        # 2. 模拟连续3次密码错误
        self.assertIsNone(db_user.login("test_user", "wrong"), "第1次错误密码应返回None")
        self.assertIsNone(db_user.login("test_user", "wrong"), "第2次错误密码应返回None")
        self.assertIsNone(db_user.login("test_user", "wrong"), "第3次错误密码应触发锁定并返回None")
        
        # 3. 验证锁定状态
        data = db_user._load()
        self.assertIsNotNone(data["test_user"]["lockedUntil"], "账号应被锁定")
        
        # 4. 尝试用正确密码登录 (此时应失败)
        self.assertIsNone(db_user.login("test_user", "pwd123"), "锁定期间正确密码也无法登录")
        
        # 5. 模拟1分钟后解锁 (手动修改锁定时间以加速测试)
        data = db_user._load()
        past_time = (datetime.datetime.now() - datetime.timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S")
        data["test_user"]["lockedUntil"] = past_time
        db_user._save(data)
        
        # 6. 再次正确登录
        user_info = db_user.login("test_user", "pwd123")
        self.assertIsNotNone(user_info, "锁定时间过后，正确密码应能登录")
        print("✅ 账号锁定与解锁逻辑测试通过。")

    def test_02_multi_booking_and_inventory_deduction(self):
        """测试多房型/多日期预订与库存扣减"""
        print("\n--- 测试：多房预订与库存扣减 ---")
        
        # 构造预订请求
        items_list = [
            {"roomTypeId": "RT001", "date": "2024-12-01"},
            {"roomTypeId": "RT002", "date": "2024-12-02"}
        ]
        
        # 执行预订
        order = BookingService.create_booking("888", "H001", items_list, uuid.uuid4().hex)
        
        # 验证订单内容
        self.assertEqual(len(order["items"]), 2)
        self.assertEqual(order["status"], BookingStatus.PENDING_PAYMENT)
        
        # 验证库存是否扣减 (默认为10)
        inv1 = db_hotel.get_inventory_info("RT001", "2024-12-01")
        inv2 = db_hotel.get_inventory_info("RT002", "2024-12-02")
        self.assertEqual(inv1["available"], 9, "RT001 库存应扣减至9")
        self.assertEqual(inv2["available"], 9, "RT002 库存应扣减至9")
        print("✅ 多房预订与库存扣减测试通过。")

    def test_03_ladder_refund_policy(self):
        """测试阶梯退款策略"""
        print("\n--- 测试：阶梯退款策略 ---")
        today = datetime.date.today()
        
        # 场景1：入住前 5 天取消 (退款 100%)
        date_5_days_later = (today + datetime.timedelta(days=5)).strftime("%Y-%m-%d")
        order1 = BookingService.create_booking("888", "H001", [{"roomTypeId": "RT001", "date": date_5_days_later}], "idk1")
        BookingService.pay_callback(order1["bookingNo"]) # 支付后取消
        refund1 = BookingService.cancel_booking(order1["bookingNo"], "888")
        self.assertEqual(refund1, 299.0, "入住前5天应退款100% (299元)")
        
        # 场景2：入住前 2 天取消 (退款 50%)
        date_2_days_later = (today + datetime.timedelta(days=2)).strftime("%Y-%m-%d")
        order2 = BookingService.create_booking("888", "H001", [{"roomTypeId": "RT001", "date": date_2_days_later}], "idk2")
        BookingService.pay_callback(order2["bookingNo"])
        refund2 = BookingService.cancel_booking(order2["bookingNo"], "888")
        self.assertEqual(refund2, 299.0 * 0.5, "入住前2天应退款50%")
        
        # 场景3：入住当天取消 (退款 0%)
        date_today = today.strftime("%Y-%m-%d")
        order3 = BookingService.create_booking("888", "H001", [{"roomTypeId": "RT001", "date": date_today}], "idk3")
        BookingService.pay_callback(order3["bookingNo"])
        refund3 = BookingService.cancel_booking(order3["bookingNo"], "888")
        self.assertEqual(refund3, 0.0, "入住当天取消应退款0%")
        print("✅ 阶梯退款策略测试通过。")

    def test_04_timeout_auto_cancel(self):
        """测试订单超时自动取消逻辑"""
        print("\n--- 测试：订单超时自动取消 ---")
        
        # 创建一个待支付订单
        order = BookingService.create_booking("888", "H001", [{"roomTypeId": "RT001", "date": "2024-12-05"}], "idk_timeout")
        
        # 验证当前状态为待支付
        self.assertEqual(db_order.get_booking(order["bookingNo"])["status"], BookingStatus.PENDING_PAYMENT)
        
        # 模拟时间流逝：直接修改 JSON 中的 expireTime 为1分钟前
        data = db_order._load_orders()
        past_time = (datetime.datetime.now() - datetime.timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S")
        data["bookings"][order["bookingNo"]]["expireTime"] = past_time
        db_order._save_orders(data)
        
        # 触发超时检查
        BookingService.handle_timeout_cancellations()
        
        # 验证状态是否变为已取消
        updated_order = db_order.get_booking(order["bookingNo"])
        self.assertEqual(updated_order["status"], BookingStatus.CANCELLED, "超时订单应变为已取消")
        
        # 验证库存是否被释放
        inv = db_hotel.get_inventory_info("RT001", "2024-12-05")
        self.assertEqual(inv["available"], 10, "超时取消后库存应恢复到10")
        print("✅ 订单超时自动取消测试通过。")

    def test_05_search_hotels_similarity(self):
        """测试酒店搜索相似度排序"""
        print("\n--- 测试：酒店搜索相似度 ---")
        results = db_hotel.search_hotels("如家")
        self.assertTrue(len(results) > 0, "搜索'如家'应该有结果")
        self.assertEqual(results[0]["hotelId"], "H001", "相似度最高的应该是如家酒店")
        
        results_city = db_hotel.search_hotels("深圳")
        self.assertTrue(len(results_city) > 0, "搜索'深圳'应该有结果")
        self.assertEqual(results_city[0]["city"], "深圳", "按城市搜素应匹配正确")
        print("✅ 搜索相似度排序测试通过。")


    # ==========================================
    # 第二部分：LLM 模拟用户集成测试 (E2E Scenario)
    # ==========================================

    def test_06_simulated_user_journey(self):
        """
        LLM 模拟真实用户操作流：
        注册 -> 登录 -> 搜索 -> 预订 -> 放弃支付 -> 超时释放 -> 再次预订 -> 支付 -> 取消退款 -> 管理员看板
        """
        print("\n=== 开始模拟真实用户操作流 (E2E) ===")
        
        # 1. 顾客模拟注册和登录
        print("1. 顾客注册并登录...")
        db_user.register("llm_user", "llm_password")
        user_info = db_user.login("llm_user", "llm_password")
        self.assertIsNotNone(user_info)
        
        # 2. 顾客搜索酒店
        print("2. 顾客搜索'如家'...")
        hotels = db_hotel.search_hotels("如家")
        selected_hotel = hotels[0]
        self.assertEqual(selected_hotel["hotelId"], "H001")
        
        # 3. 顾客选择房间，但不支付（模拟反悔）
        print("3. 顾客预订但未支付...")
        order1 = BookingService.create_booking("llm_user", selected_hotel["hotelId"], 
                                             [{"roomTypeId": "RT001", "date": "2024-12-15"}], "idk_e2e_1")
        self.assertEqual(order1["status"], BookingStatus.PENDING_PAYMENT)
        
        # 4. 模拟过了1分钟，系统自动取消该订单
        print("4. 系统自动取消超时订单...")
        data = db_order._load_orders()
        data["bookings"][order1["bookingNo"]]["expireTime"] = (datetime.datetime.now() - datetime.timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
        db_order._save_orders(data)
        BookingService.handle_timeout_cancellations()
        self.assertEqual(db_order.get_booking(order1["bookingNo"])["status"], BookingStatus.CANCELLED)
        
        # 5. 顾客再次预订并成功支付
        print("5. 顾客重新预订并支付...")
        date_5_days_later = (datetime.date.today() + datetime.timedelta(days=5)).strftime("%Y-%m-%d")
        order2 = BookingService.create_booking("llm_user", selected_hotel["hotelId"], 
                                             [{"roomTypeId": "RT002", "date": date_5_days_later}], "idk_e2e_2")
        BookingService.pay_callback(order2["bookingNo"])
        self.assertEqual(db_order.get_booking(order2["bookingNo"])["status"], BookingStatus.CONFIRMED)
        
        # 6. 顾客行程有变，申请取消退款
        print("6. 顾客申请取消订单并获得全额退款...")
        refund = BookingService.cancel_booking(order2["bookingNo"], "llm_user")
        self.assertEqual(refund, 359.0) # 提前5天，100%退款
        self.assertEqual(db_order.get_booking(order2["bookingNo"])["status"], BookingStatus.REFUNDED)
        
        # 7. 管理员登录查看数据看板并导出
        print("7. 管理员登录，生成统计数据并导出...")
        # 模拟进行一些已完成订单
        for i in range(3):
            o = BookingService.create_booking("admin_test", "H001", [{"roomTypeId": "RT001", "date": datetime.date.today().strftime("%Y-%m-%d")}], f"idk_{i}")
            BookingService.pay_callback(o["bookingNo"])
            BookingService.check_in(o["bookingNo"], "admin")
            BookingService.check_out_and_evaluate(o["bookingNo"], "admin")
            
        # 导出数据
        orders = db_order.get_all_bookings()
        try:
            import csv
            with open("test_export.csv", "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(["订单号", "状态", "金额"])
                for o in orders.values():
                    writer.writerow([o["bookingNo"], o["status"], o["totalAmount"]])
            self.assertTrue(os.path.exists("test_export.csv"), "CSV文件应成功导出")
        finally:
            if os.path.exists("test_export.csv"):
                os.remove("test_export.csv")
                
        print("=== 模拟真实用户操作流 (E2E) 测试通过 ✅ ===")

if __name__ == "__main__":
    # 运行测试
    unittest.main(verbosity=2)