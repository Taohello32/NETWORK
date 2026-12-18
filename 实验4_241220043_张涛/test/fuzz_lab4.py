# -*- coding: utf-8 -*-
from hypothesis import given, strategies as st, settings
import db_hotel
import db_user
import db_evaluate


@given(st.one_of(st.none(), st.text()))
@settings(max_examples=50)
def test_search_hotels_fuzz(kw):
    # 修复后：非字符串返回空列表，不崩溃
    assert isinstance(db_hotel.search_hotels(kw), list)


@given(st.text(), st.text())
@settings(max_examples=50)
def test_login_fuzz(u, p):
    # 登录失败返回 None，不应抛异常
    db_user.login(u, p)


@given(st.integers(min_value=-10, max_value=10), st.text())
@settings(max_examples=50)
def test_add_evaluation_score_fuzz(score, comment):
    # 修复后：非法分数抛 ValueError，而不是污染数据导致后续崩溃
    try:
        db_evaluate.add_evaluation("FUZZ_B", score, comment, "H001")
    except ValueError:
        pass