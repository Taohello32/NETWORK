# -*- coding: utf-8 -*-
import uuid
import datetime
import sys
import csv
import os
import db_hotel
import db_order
import db_user
import db_evaluate
import history

class BookingStatus:
    PENDING_PAYMENT = "待支付"
    CONFIRMED = "已确认"
    CHECKED_IN = "已入住"
    COMPLETED = "已完成"
    CANCELLED = "已取消"
    REFUNDED = "已退款"
    CLOSED_NO_ROOM = "无房关闭"

class BusinessException(Exception): pass

class BookingService:
    @staticmethod
    def create_booking(user_id, hotel_id, items_list, idk):
        """
        多房间/多日期预订
        items_list: [{"roomTypeId": "RT001", "date": "2024-05-20"}, ...]
        """
        now = datetime.datetime.now()
        expire_time = now + datetime.timedelta(minutes=1)
        
        total_amount = 0.0
        processed_items = []
        
        # 1. 尝试扣减所有库存（如果中间有失败，则回滚之前的）
        for item in items_list:
            r_id = item["roomTypeId"]
            date = item["date"]
            inv = db_hotel.get_inventory_info(r_id, date)
            
            if db_hotel.reserve_inventory(r_id, date):
                # 修改：保存时把当天的真实价格一起存进 item
                processed_item = {
                    "roomTypeId": r_id,
                    "date": date,
                    "price": inv["price"] 
                }
                processed_items.append(processed_item)
                total_amount += inv["price"]
            else:
                # 失败：回滚已扣减的库存
                for p_item in processed_items:
                    db_hotel.release_inventory(p_item["roomTypeId"], p_item["date"])
                raise BusinessException(f"房型 {r_id} 在 {date} 库存不足，预订失败，所有占用已回滚。")

        # 2. 生成订单
        b_no = f"B_{uuid.uuid4().hex[:8].upper()}"
        order = {
            "bookingNo": b_no, 
            "userId": user_id, 
            "hotelId": hotel_id,
            "createTime": now.strftime("%Y-%m-%d %H:%M:%S"),
            "expireTime": expire_time.strftime("%Y-%m-%d %H:%M:%S"),
            "items": processed_items,
            "totalAmount": total_amount,
            "status": BookingStatus.PENDING_PAYMENT,
            "idk": idk
        }
        db_order.save_booking(order)
        history.record_log(user_id, "创建多房预订", f"订单号: {b_no}, 房间数: {len(items_list)}, 总金额: {total_amount}")
        return order

    @staticmethod
    def pay_callback(booking_no):
        order = db_order.get_booking(booking_no)
        if order and order["status"] == BookingStatus.PENDING_PAYMENT:
            db_order.update_booking(booking_no, {"status": BookingStatus.CONFIRMED})
            history.record_log(order["userId"], "支付成功", f"订单: {booking_no}")
            print(f"订单 {booking_no} 支付成功，转为已确认。")

    @staticmethod
    def cancel_booking(booking_no, user_id):
        """阶梯退款策略"""
        order = db_order.get_booking(booking_no)
        if not order: raise BusinessException("订单不存在")
        if order["status"] not in [BookingStatus.PENDING_PAYMENT, BookingStatus.CONFIRMED]:
            raise BusinessException("当前状态不可取消")

        today = datetime.date.today()
        refund_total = 0.0
        
        # 阶梯退款计算逻辑
        for item in order["items"]:
            check_in_date = datetime.datetime.strptime(item["date"], "%Y-%m-%d").date()
            days_diff = (check_in_date - today).days
            
            if days_diff >= 3:
                refund_total += item["price"] * 1.0
            elif 0 < days_diff < 3:
                refund_total += item["price"] * 0.5
            else:
                refund_total += 0.0  # 当天取消不退
                
            db_hotel.release_inventory(item["roomTypeId"], item["date"])

        db_order.update_booking(booking_no, {"status": BookingStatus.REFUNDED})
        history.record_log(user_id, "取消预订", f"订单: {booking_no}, 退款金额: ￥{refund_total:.2f}")
        return refund_total

    @staticmethod
    def handle_timeout_cancellations():
        """处理超时订单并释放库存"""
        orders = db_order.check_and_cancel_timeout()
        for b_no, order in orders.items():
            if order["status"] == BookingStatus.CANCELLED:
                for item in order["items"]:
                    db_hotel.release_inventory(item["roomTypeId"], item["date"])
                history.record_log(order["userId"], "系统自动取消超时订单", f"订单: {b_no}")

    @staticmethod
    def check_in(booking_no, user_id):
        order = db_order.get_booking(booking_no)
        if order and order["status"] == BookingStatus.CONFIRMED:
            db_order.update_booking(booking_no, {"status": BookingStatus.CHECKED_IN})
            history.record_log(user_id, "办理入住", f"订单: {booking_no}")
            return True
        raise BusinessException("状态不可入住")

    @staticmethod
    def check_out_and_evaluate(booking_no, user_id):
        order = db_order.get_booking(booking_no)
        if not order or order["status"] != BookingStatus.CHECKED_IN:
            raise BusinessException("订单状态不可退房")
            
        db_order.update_booking(booking_no, {"status": BookingStatus.COMPLETED})
        history.record_log(user_id, "办理退房", f"订单: {booking_no}")
        print("退房办理成功！")
        
        if db_evaluate.check_evaluated(booking_no): return
            
        print("\n--- 邀请评价 ---")
        if input("是否现在对本次入住进行评价？(y/n): ").lower() == 'y':
            try:
                score = int(input("请输入评分 (1-5): "))
                if 1 <= score <= 5:
                    comment = input("请输入文字评论: ")
                    db_evaluate.add_evaluation(booking_no, score, comment, order["hotelId"])
                    new_score = db_evaluate.get_hotel_score(order["hotelId"])
                    hotel = db_hotel.get_hotel(order["hotelId"])
                    db_hotel.update_hotel_info(order["hotelId"], hotel["description"], new_score)
                    print(f"评价成功！酒店当前综合评分: {new_score}")
                    history.record_log(user_id, "提交评价", f"订单: {booking_no}, 评分: {score}")
            except ValueError: print("输入无效。")

class HotelCLI:
    def __init__(self):
        self.current_user = None
        self.current_role = None
        db_order.init_mock_orders() # 初始化历史记录

    def auth_menu(self):
        while True:
            print("\n" + "="*40)
            print("      酒店预订系统 - 欢迎您      ")
            print("="*40)
            print("1. 登录 (预设: 顾客 888/888, 管理员 admin/admin)")
            print("2. 注册 (注册顾客账号)")
            print("0. 退出系统")
            print("="*40)
            choice = input("请选择: ")
            
            if choice == "1":
                u = input("账号: ")
                p = input("密码: ")
                user_info = db_user.login(u, p)
                if user_info:
                    self.current_user = u
                    self.current_role = user_info["role"]
                    print(f"登录成功！欢迎, {user_info['display_name']} (角色: {self.current_role})")
                    history.record_log(u, "登录系统")
                    return True
            elif choice == "2":
                u = input("设置账号: ")
                p = input("设置密码: ")
                if db_user.register(u, p): print("注册成功，请登录。")
                else: print("该账号已存在。")
            elif choice == "0":
                sys.exit(0)

    def run(self):
        while True:
            if not self.auth_menu(): break
            self.main_menu()

    def main_menu(self):
        while True:
            # 每次进入菜单前，触发超时检查
            BookingService.handle_timeout_cancellations()
            
            print("\n" + "="*40)
            print(f"   主菜单 (当前账号: {self.current_user})   ")
            print("="*40)
            print("1. 【搜索】查询酒店与房型")
            
            if self.current_role == "user":
                print("2. 【预订】多房型/多日期预订")
                print("3. 【取消】取消预订 (阶梯退款)")
                print("4. 【查询】我的订单")
            elif self.current_role == "admin":
                print("2. 【入住】办理入住")
                print("3. 【退房】办理退房及评价")
                print("4. 【维护】修改酒店/房型信息")
                print("5. 【库存】房态与库存管理")
                print("6. 【看板】统计看板与数据导出")
                print("7. 【日志】全局日志查询")
                print("8. 【查询】所有订单")
                
            print("9. 【切换】返回登录界面")
            print("="*40)
            
            choice = input("请选择: ")
            if choice == "9": return
            elif choice == "1": self.search_hotels()
            
            # 顾客功能
            elif choice == "2" and self.current_role == "user": self.create_multi_booking()
            elif choice == "3" and self.current_role == "user": self.cancel_booking()
            elif choice == "4" and self.current_role == "user": self.view_orders()
            
            # 管理员功能
            elif choice == "2" and self.current_role == "admin": self.admin_check_in()
            elif choice == "3" and self.current_role == "admin": self.admin_check_out()
            elif choice == "4" and self.current_role == "admin": self.admin_update_hotel()
            elif choice == "5" and self.current_role == "admin": self.admin_manage_inventory()
            elif choice == "6" and self.current_role == "admin": self.admin_dashboard_and_export()
            elif choice == "7" and self.current_role == "admin": self.admin_query_logs()
            elif choice == "8" and self.current_role == "admin": self.view_orders()

    def search_hotels(self):
        kw = input("搜索关键字 (城市/酒店名): ")
        results = db_hotel.search_hotels(kw)
        if not results: return print("未找到相关酒店。")
        for h in results:
            print(f"\n[{h['hotelId']}] {h['name']} | 评分: {h['score']}⭐ | 简介: {h['description']}")
            for r in db_hotel.get_rooms_by_hotel(h['hotelId']):
                print(f"   └── [{r['roomTypeId']}] {r['name']} 基础价 ￥{r['price']} | {r['desc']}")

    def create_multi_booking(self):
        print("\n--- 多房/多日预订 ---")
        kw = input("输入关键字过滤酒店: ")
        results = db_hotel.search_hotels(kw)
        if not results: return print("无酒店。")
        for i, h in enumerate(results): print(f"{i+1}. {h['name']}")
        
        try:
            h = results[int(input("选酒店序号: "))-1]
            rooms = db_hotel.get_rooms_by_hotel(h['hotelId'])
            
            items_list = []
            while True:
                print("\n--- 添加房间及日期 ---")
                for i, r in enumerate(rooms): print(f"{i+1}. [{r['roomTypeId']}] {r['name']}")
                r = rooms[int(input("选房型序号: "))-1]
                date = input("入住日期(回车默认明天): ") or (datetime.date.today() + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
                
                inv = db_hotel.get_inventory_info(r['roomTypeId'], date)
                print(f"-> 日期: {date}, 价格: ￥{inv['price']}, 库存: {inv['available']}")
                
                items_list.append({"roomTypeId": r['roomTypeId'], "date": date})
                
                if input("是否继续添加其他房间/日期? (y/n): ").lower() != 'y':
                    break
                    
            order = BookingService.create_booking(self.current_user, h['hotelId'], items_list, uuid.uuid4().hex)
            print(f"\n预订成功! 订单号: {order['bookingNo']}, 总金额: ￥{order['totalAmount']}")
            print(f"请在1分钟内完成支付，否则订单将自动取消。")
            
            if input("是否立即支付? (y/n): ").lower() == 'y':
                BookingService.pay_callback(order['bookingNo'])
        except Exception as e: print(f"操作失败: {e}")

    def cancel_booking(self):
        b_no = input("取消的订单号: ")
        try:
            refund = BookingService.cancel_booking(b_no, self.current_user)
            print(f"取消成功！根据阶梯退款规则，预计退款: ￥{refund:.2f}")
        except Exception as e: print(f"失败: {e}")

    def admin_check_in(self):
        b_no = input("办理入住的订单号: ")
        try:
            BookingService.check_in(b_no, self.current_user)
            print("入住成功。")
        except Exception as e: print(f"失败: {e}")

    def admin_check_out(self):
        b_no = input("办理退房的订单号: ")
        try:
            BookingService.check_out_and_evaluate(b_no, self.current_user)
        except Exception as e: print(f"失败: {e}")

    def admin_update_hotel(self):
        h_id = input("输入要维护的酒店ID (如H001): ")
        h = db_hotel.get_hotel(h_id)
        if not h: return print("酒店不存在")
        new_desc = input(f"当前简介: {h['description']}\n新简介(回车不改): ") or h['description']
        db_hotel.update_hotel_info(h_id, new_desc)
        
        rooms = db_hotel.get_rooms_by_hotel(h_id)
        for i, r in enumerate(rooms): print(f"{i+1}. [{r['roomTypeId']}] {r['name']} ￥{r['price']}")
        r_idx = input("选择修改房型(回车跳过): ")
        if r_idx:
            r = rooms[int(r_idx)-1]
            new_name = input("新房型名(回车不改): ") or r['name']
            new_price_str = input("新基础价格(回车不改): ")
            new_price = float(new_price_str) if new_price_str else r['price']
            new_r_desc = input("新房型描述(回车不改): ") or r['desc']
            db_hotel.update_room_info(r['roomTypeId'], new_name, new_price, new_r_desc)
            print("修改成功！")

    def admin_manage_inventory(self):
        h_id = input("输入酒店ID (如H001): ")
        rooms = db_hotel.get_rooms_by_hotel(h_id)
        for i, r in enumerate(rooms): print(f"{i+1}. [{r['roomTypeId']}] {r['name']}")
        try:
            r = rooms[int(input("选房型序号: "))-1]
            date = input("请输入日期 (YYYY-MM-DD): ")
            inv = db_hotel.get_inventory_info(r['roomTypeId'], date)
            print(f"库存: {inv['available']}/{inv['total']}, 价格: ￥{inv['price']}")
            new_price = input("新价格(回车不改): ")
            if new_price:
                db_hotel.update_daily_price(r['roomTypeId'], date, float(new_price))
                history.record_log(self.current_user, "动态调价", f"房型: {r['roomTypeId']}, 日期: {date}")
                print("价格调整成功！")
        except Exception as e: print(f"失败: {e}")

    def admin_dashboard_and_export(self):
        print("\n" + "="*40)
        print("          统计汇总看板 (本月)          ")
        print("="*40)
        
        orders = db_order.get_all_bookings()
        current_month = datetime.datetime.now().strftime("%Y-%m")
        
        # 扩展过滤逻辑：只要订单中包含本月的入住日期，就算入本月业务
        month_orders = []
        for o in orders.values():
            if any(item["date"].startswith(current_month) for item in o["items"]):
                month_orders.append(o)
                
        total_orders = len(month_orders)
        
        if total_orders == 0:
            print("本月暂无订单数据。")
            return
            
        occupied = len([o for o in month_orders if o["status"] in [BookingStatus.CHECKED_IN, BookingStatus.COMPLETED]])
        occ_rate = (occupied / total_orders) * 100 if total_orders else 0
        
        revenue = sum(o["totalAmount"] for o in month_orders if o["status"] in [BookingStatus.CONFIRMED, BookingStatus.CHECKED_IN, BookingStatus.COMPLETED])
        cancelled = len([o for o in month_orders if o["status"] in [BookingStatus.CANCELLED, BookingStatus.REFUNDED, BookingStatus.CLOSED_NO_ROOM]])
        cancel_rate = (cancelled / total_orders) * 100 if total_orders else 0
        
        print(f"1. 月度入住率: {occ_rate:.1f}%")
        print(f"2. 本月总营收额: ￥{revenue:.2f}")
        print(f"3. 取消/流失订单率: {cancel_rate:.1f}%")
        
        # 数据导出
        if input("\n是否导出本月明细数据至 CSV 文件? (y/n): ").lower() == 'y':
            self._export_to_csv(month_orders)

    def _export_to_csv(self, orders):
        try:
            # 导出统计汇总
            with open("monthly_stats.csv", "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(["统计维度", "数值"])
                writer.writerow(["总订单数", len(orders)])
                writer.writerow(["总营收", sum(o["totalAmount"] for o in orders if o["status"] in [BookingStatus.CONFIRMED, BookingStatus.CHECKED_IN, BookingStatus.COMPLETED])])
                
            # 导出订单明细
            with open("monthly_orders.csv", "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(["订单号", "用户", "状态", "总金额", "入住日期详情"])
                for o in orders:
                    dates = "; ".join([f"{i['roomTypeId']}_{i['date']}" for i in o["items"]])
                    writer.writerow([o["bookingNo"], o["userId"], o["status"], o["totalAmount"], dates])
                    
            print("数据已成功导出至：monthly_stats.csv 和 monthly_orders.csv")
        except Exception as e:
            print(f"导出失败: {e}")

    def admin_query_logs(self):
        time_kw = input("时间筛选 (如 2024-05): ")
        user_kw = input("用户ID: ")
        action_kw = input("操作类型: ")
        
        results = history.query_logs(time_kw, user_kw, action_kw)
        print(f"\n>>> 找到 {len(results)} 条日志:")
        for log in results[-50:]: print(log)

    def view_orders(self):
        orders = db_order.get_all_bookings()
        if self.current_role == "user":
            orders = {k: v for k, v in orders.items() if v["userId"] == self.current_user}
            
        for b_no, o in orders.items():
            dates_str = ", ".join([f"{i['roomTypeId']}({i['date']})" for i in o["items"]])
            print(f"订单: {b_no} | 状态: {o['status']} | 总金额: ￥{o['totalAmount']}")
            print(f"     包含: [{dates_str}] | 创建时间: {o['createTime']}")

if __name__ == "__main__":
    HotelCLI().run()