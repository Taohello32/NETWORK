# -*- coding: utf-8 -*-
"""实验四：主动植入的缺陷，用于评估静态分析工具的真阳性/误报。"""
import os
import db_hotel


def injected_none_deref(hotel_id: str):
    """CWE-476: 当 hotel 不存在时访问 None 的键。"""
    hotel = db_hotel.get_hotel(hotel_id)
    return hotel["name"]


def injected_resource_leak(path: str):
    """CWE-772/CWE-401: 打开文件后未显式关闭。"""
    f = open(path, "r")
    return f.readline()


def injected_div_zero(x: int):
    """CWE-369: x 为 0 时除零。"""
    return 100 / x


def injected_command_injection(name: str):
    """CWE-78: 命令注入。"""
    os.system("echo " + name)


def injected_eval(expr: str):
    """CWE-95: 不安全 eval。"""
    return eval(expr)