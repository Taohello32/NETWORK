# -*- coding: utf-8 -*-
import uuid
import datetime
import sys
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
    def create_booking(user_id, hotel_id, room_type_id, check_in, idk):
        existing = db_order.get_idempotent_order(idk)
        if existing: return existing
        
        # 获取当天库存信息中的价格
        inv_info = db_hotel.get_inventory_info(room_type_id, check_in)
        price = inv_info["price"]
        
        success = db_hotel.reserve_inventory(room_type_id, check_in, idk)
        b_no = f"B_{uuid.uuid4().hex[:8].upper()}"
        
        if not success:
            order = {"bookingNo": b_no, "userId": user_id, "hotelId": hotel_id, "roomTypeId": room_type_id, 
                     "checkIn": check_in, "totalAmount": price, "status": BookingStatus.CLOSED_NO_ROOM}
            db_order.save_booking(order, idk)
            raise BusinessException("无房")
            
        order = {"bookingNo": b_no, "userId": user_id, "hotelId": hotel_id, "roomTypeId": room_type_id, 
                 "checkIn": check_in, "totalAmount": price, "status": BookingStatus.PENDING_PAYMENT}
        db_order.save_booking(order, idk)
        history.record_log(user_id, "创建预订成功", f"订单号: {b_no}, 房型: {room_type_id}, 金额: {price}")
        return order

    @staticmethod
    def pay_callback(booking_no):
        order = db_order.get_booking(booking_no)
        if order and order["status"] == BookingStatus.PENDING_PAYMENT:
            db_order.update_booking(booking_no, {"status": BookingStatus.CONFIRMED})
            print(f"订单 {booking_no} 支付成功，转为已确认。")

    @staticmethod
    def modify_booking(booking_no: str, new_date: str, new_room_type_id: str, user_id: str):
        order = db_order.get_booking(booking_no)
        if not order: raise BusinessException("订单不存在")
        if order["status"] not in [BookingStatus.PENDING_PAYMENT, BookingStatus.CONFIRMED]:
            raise BusinessException("当前状态不可修改预订")

        old_date = order["checkIn"]
        old_room_id = order["roomTypeId"]
        
        if old_date == new_date and old_room_id == new_room_type_id:
            raise BusinessException("新旧房型及日期相同，无需修改")

        # 获取新房型价格
        new_inv = db_hotel.get_inventory_info(new_room_type_id, new_date)
        new_price = new_inv["price"]
        
        # 1. 释放旧库存
        db_hotel.release_inventory(old_room_id, old_date)
        
        # 2. 尝试占用新库存
        if db_hotel.reserve_inventory(new_room_type_id, new_date, f"MOD_{uuid.uuid4().hex}"):
            db_order.update_booking(booking_no, {
                "checkIn": new_date, "roomTypeId": new_room_type_id, "totalAmount": new_price
            })
            history.record_log(user_id, "修改预订成功", f"订单: {booking_no}, 从 {old_date}/{old_room_id} 改为 {new_date}/{new_room_type_id}")
            return True
        else:
            db_hotel.reserve_inventory(old_room_id, old_date, f"ROLLBACK_{uuid.uuid4().hex}")
            raise BusinessException("目标日期/房型无库存，修改失败，已为您保留原房间。")

    @staticmethod
    def cancel_booking(booking_no, user_id):
        order = db_order.get_booking(booking_no)
        if not order: raise BusinessException("订单不存在")
        if order["status"] in [BookingStatus.PENDING_PAYMENT, BookingStatus.CONFIRMED]:
            db_hotel.release_inventory(order["roomTypeId"], order["checkIn"])
            db_order.update_booking(booking_no, {"status": BookingStatus.REFUNDED})
            history.record_log(user_id, "取消预订", f"订单: {booking_no}")
            return True
        raise BusinessException("当前状态不可取消")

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
                    print(f"评价成功！感谢您的反馈。酒店当前综合评分: {new_score}")
                    history.record_log(user_id, "提交评价", f"订单: {booking_no}, 评分: {score}")
            except ValueError: print("输入无效。")

class HotelCLI:
    def __init__(self):
        self.current_user = None
        self.current_role = None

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
                else: print("账号或密码错误！")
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
            print("已退出当前账号。")

    def main_menu(self):
        while True:
            print("\n" + "="*40)
            print(f"   主菜单 (当前账号: {self.current_user})   ")
            print("="*40)
            print("1. 【搜索】查询酒店与房型")
            
            if self.current_role == "user":
                print("2. 【预订】选择酒店和房型")
                print("3. 【改签】修改日期或换房")
                print("4. 【取消】取消预订")
                print("5. 【查询】我的订单")
            elif self.current_role == "admin":
                print("2. 【入住】办理入住")
                print("3. 【退房】办理退房及评价邀请")
                print("4. 【维护】修改酒店/房型信息")
                print("5. 【库存】房态与库存管理 (动态调价)")
                print("6. 【看板】统计汇总看板")
                print("7. 【日志】全局操作日志查询")
                print("8. 【查询】所有订单")
                
            print("9. 【切换】切换账号")
            print("0. 返回登录界面")
            print("="*40)
            
            choice = input("请选择: ")
            if choice == "0": return
            elif choice == "9": return # 返回auth_menu即可实现切换
            elif choice == "1": self.search_hotels()
            
            # 顾客功能
            elif choice == "2" and self.current_role == "user": self.create_booking()
            elif choice == "3" and self.current_role == "user": self.modify_booking()
            elif choice == "4" and self.current_role == "user": self.cancel_booking()
            elif choice == "5" and self.current_role == "user": self.view_orders()
            
            # 管理员功能
            elif choice == "2" and self.current_role == "admin": self.admin_check_in()
            elif choice == "3" and self.current_role == "admin": self.admin_check_out()
            elif choice == "4" and self.current_role == "admin": self.admin_update_hotel()
            elif choice == "5" and self.current_role == "admin": self.admin_manage_inventory()
            elif choice == "6" and self.current_role == "admin": self.admin_dashboard()
            elif choice == "7" and self.current_role == "admin": self.admin_query_logs()
            elif choice == "8" and self.current_role == "admin": self.view_orders()

    def search_hotels(self):
        kw = input("搜索关键字 (城市/酒店名): ")
        results = db_hotel.search_hotels(kw)
        if not results: return print("未找到相关酒店。")
        for h in results:
            print(f"\n[{h['hotelId']}] {h['name']} | 城市: {h['city']} | 评分: {h['score']}⭐")
            print(f" 简介: {h['description']}")
            for r in db_hotel.get_rooms_by_hotel(h['hotelId']):
                print(f"   └── [{r['roomTypeId']}] {r['name']} ￥{r['price']} | {r['desc']}")

    def create_booking(self):
        kw = input("输入关键字过滤酒店: ")
        results = db_hotel.search_hotels(kw)
        if not results: return print("无酒店。")
        for i, h in enumerate(results): print(f"{i+1}. {h['name']}")
        try:
            h = results[int(input("选酒店序号: "))-1]
            rooms = db_hotel.get_rooms_by_hotel(h['hotelId'])
            for i, r in enumerate(rooms): print(f"{i+1}. {r['name']} 基础价 ￥{r['price']}")
            r = rooms[int(input("选房型序号: "))-1]
            
            date = input("入住日期(回车默认明天): ") or (datetime.date.today() + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
            # 提示当天实际价格
            inv = db_hotel.get_inventory_info(r['roomTypeId'], date)
            print(f"--- 提示：您选择的日期 '{date}'，该房型价格为 ￥{inv['price']}，剩余库存: {inv['available']} 间 ---")
            
            order = BookingService.create_booking(self.current_user, h['hotelId'], r['roomTypeId'], date, uuid.uuid4().hex)
            print(f"预订成功! 订单号: {order['bookingNo']}, 实付金额: {order['totalAmount']}")
            if input("是否立即支付? (y/n): ").lower() == 'y':
                BookingService.pay_callback(order['bookingNo'])
        except Exception as e: print(f"操作失败: {e}")

    def modify_booking(self):
        b_no = input("输入要改签的订单号: ")
        order = db_order.get_booking(b_no)
        if not order: return print("订单不存在")
        print(f"原订单: 日期 {order['checkIn']}, 房型 {order['roomTypeId']}")
        
        new_date = input("新入住日期(回车不改): ") or order['checkIn']
        print(f"当前酒店可用房型:")
        rooms = db_hotel.get_rooms_by_hotel(order['hotelId'])
        for i, r in enumerate(rooms): print(f"{i+1}. [{r['roomTypeId']}] {r['name']} 基础价 ￥{r['price']}")
        r_choice = input("选新房型序号(回车不改): ")
        
        new_room_id = order['roomTypeId']
        if r_choice: new_room_id = rooms[int(r_choice)-1]['roomTypeId']
            
        try:
            BookingService.modify_booking(b_no, new_date, new_room_id, self.current_user)
            print("修改预订成功！")
        except Exception as e: print(f"修改失败: {e}")

    def cancel_booking(self):
        b_no = input("取消的订单号: ")
        try:
            BookingService.cancel_booking(b_no, self.current_user)
            print("已取消并退款。")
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
        
        print(f"当前简介: {h['description']}")
        new_desc = input("新简介: ") or h['description']
        db_hotel.update_hotel_info(h_id, new_desc)
        print("酒店简介修改成功。")
        
        rooms = db_hotel.get_rooms_by_hotel(h_id)
        for i, r in enumerate(rooms): print(f"{i+1}. [{r['roomTypeId']}] {r['name']} ￥{r['price']} - {r['desc']}")
        r_idx = input("选择要修改的房型序号(回车跳过): ")
        if r_idx:
            r = rooms[int(r_idx)-1]
            new_name = input("新房型名(回车不改): ") or r['name']
            new_price_str = input("新基础价格(回车不改): ")
            new_price = float(new_price_str) if new_price_str else r['price']
            new_r_desc = input("新房型描述(回车不改): ") or r['desc']
            db_hotel.update_room_info(r['roomTypeId'], new_name, new_price, new_r_desc)
            print("房型信息修改成功！")

    # ================= 新增：房态与库存管理 =================
    def admin_manage_inventory(self):
        print("\n--- 房态与库存管理 ---")
        h_id = input("请输入酒店ID (如H001): ")
        rooms = db_hotel.get_rooms_by_hotel(h_id)
        if not rooms: return print("该酒店无房型。")
        
        for i, r in enumerate(rooms): print(f"{i+1}. [{r['roomTypeId']}] {r['name']}")
        try:
            r = rooms[int(input("请选择房型序号: "))-1]
            date = input("请输入要查看/修改的日期 (YYYY-MM-DD): ")
            
            inv = db_hotel.get_inventory_info(r['roomTypeId'], date)
            print(f"\n>>> 日期: {date} | 房型: {r['name']}")
            print(f">>> 总库存: {inv['total']} | 剩余可用: {inv['available']} | 当天价格: ￥{inv['price']} | 状态: {'停售' if inv['stopSale'] else '正常'}")
            
            new_price = input("请输入该日期的新价格 (回车不修改): ")
            if new_price:
                db_hotel.update_daily_price(r['roomTypeId'], date, float(new_price))
                history.record_log(self.current_user, "动态调价", f"房型: {r['roomTypeId']}, 日期: {date}, 新价: {new_price}")
                print("价格调整成功！")
        except Exception as e: print(f"操作失败: {e}")

    # ================= 新增：统计汇总看板 =================
    def _draw_bar(self, percent, length=20):
        filled = int((percent / 100.0) * length)
        return "#" * filled + "-" * (length - filled)

    def admin_dashboard(self):
        print("\n" + "="*40)
        print("          统计汇总看板 (本月)          ")
        print("="*40)
        
        orders = db_order.get_all_bookings()
        current_month = datetime.datetime.now().strftime("%Y-%m")
        
        # 过滤本月订单 (依赖 checkIn 时间)
        month_orders = [o for o in orders.values() if o["checkIn"].startswith(current_month)]
        total_orders = len(month_orders)
        
        if total_orders == 0:
            print("本月暂无订单数据。")
            return
            
        # 1. 入住率 (本月已入住或已完成 / 本月总订单)
        occupied = len([o for o in month_orders if o["status"] in [BookingStatus.CHECKED_IN, BookingStatus.COMPLETED]])
        occ_rate = (occupied / total_orders) * 100 if total_orders else 0
        print(f"1. 月度入住率: {occ_rate:.1f}%")
        print(f"   [{self._draw_bar(occ_rate)}]  ({occupied}/{total_orders} 单)")
        
        # 2. 总营收额 (已确认/已入住/已完成)
        revenue = sum(o["totalAmount"] for o in month_orders if o["status"] in [BookingStatus.CONFIRMED, BookingStatus.CHECKED_IN, BookingStatus.COMPLETED])
        print(f"\n2. 本月总营收额: ￥{revenue:.2f}")
        # 进度条按最高假设10000元算比例
        rev_percent = min((revenue / 10000.0) * 100, 100) if revenue > 0 else 0
        print(f"   [{self._draw_bar(rev_percent)}]  (目标 ￥10000)")
        
        # 3. 取消订单率 (已取消/已退款/无房关闭)
        cancelled = len([o for o in month_orders if o["status"] in [BookingStatus.CANCELLED, BookingStatus.REFUNDED, BookingStatus.CLOSED_NO_ROOM]])
        cancel_rate = (cancelled / total_orders) * 100 if total_orders else 0
        print(f"\n3. 取消/流失订单率: {cancel_rate:.1f}%")
        print(f"   [{self._draw_bar(cancel_rate)}]  ({cancelled}/{total_orders} 单)")
        print("="*40)

    # ================= 新增：全局操作日志查询 =================
    def admin_query_logs(self):
        print("\n--- 全局操作日志查询 ---")
        print("支持模糊查询，直接回车跳过对应条件")
        time_kw = input("按时间筛选 (如 2024-05): ")
        user_kw = input("按用户ID筛选: ")
        action_kw = input("按操作类型筛选 (如 预订/评价): ")
        
        results = history.query_logs(time_kw, user_kw, action_kw)
        print(f"\n>>> 找到 {len(results)} 条相关日志:")
        for log in results[-50:]: # 最多展示最近50条
            print(log)

    def view_orders(self):
        orders = db_order.get_all_bookings()
        if self.current_role == "user":
            orders = {k: v for k, v in orders.items() if v["userId"] == self.current_user}
            
        for b_no, o in orders.items():
            print(f"订单: {b_no} | 状态: {o['status']} | 酒店: {o['hotelId']} | 房型: {o['roomTypeId']} | 日期: {o['checkIn']} | 金额: ￥{o['totalAmount']}")

if __name__ == "__main__":
    HotelCLI().run()