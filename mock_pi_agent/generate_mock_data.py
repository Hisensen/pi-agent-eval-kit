#!/usr/bin/env python3
"""
离线静态数据生成器（事先造好所有底层数据，Agent 运行时绝不动态造数）。

生成产物：
1. data/bond_bid_ledger.xlsx        — 一级投标与转售台账（含严格对齐真实 Trace 的 259 条中票 + 额外短融/公司债/金融债）
2. data/client_scale_revenue.xlsx   — 16 家客户 2026 年 1-11 月规模与营收模拟明细表
3. data/auth_rules.json             — 按用户邮箱配置的行级数据权限规则表
4. agents/client_agent/memory/memory_store.json — 预置历史业务分析记忆
"""
import json
import os
import random
from datetime import datetime, timedelta
import pandas as pd

SEED = 20261207
random.seed(SEED)

COLUMNS = [
    "allocated_amount(亿元)",
    "bid_amount(亿元)",
    "bond_class",
    "bond_code",
    "bond_name",
    "bond_rating",
    "cus_area",
    "cus_depart",
    "cus_group",
    "cus_manager",
    "cus_name",
    "cus_support",
    "cus_type",
    "industriesname",
    "is_lgfv",
    "issue_date",
    "issuer_name",
    "key_role",
    "our_role",
    "product_type",
    "proj_mananger",
    "province",
    "term",
    "term_num",
    "term_str",
]

# 16 家客户的严格目标画像（直接还原自真实 Trace Entry 36 & Entry 46）
CLIENTS = [
    # (name, type, area, group, manager, n, bid, alloc, bid_3y, bid_energy, bid_aaa, bid_resell, n_resell)
    ("景顺长城", "基金", "深圳", "华南区域组", "郝浩杰", 37, 24.90, 5.00, 13.00, 5.10, 4.70, 1.70, 4),
    ("富荣基金", "基金", "深圳", "华南区域组", "郑娅岐", 89, 33.10, 1.40, 8.70, 4.10, 2.10, 0.00, 0),
    ("三峡银行", "城商行", "重庆", "西南区域组", "欧阳婷婷", 23, 21.30, 5.60, 5.50, 4.70, 4.10, 0.00, 0),
    ("创金合信", "基金", "深圳", "华南区域组", "丁军超", 29, 15.90, 1.80, 7.70, 2.10, 4.40, 0.50, 2),
    ("国联民生证券", "券商自营", "江苏", "华东区域组", "华羚翔", 17, 13.35, 4.25, 4.55, 1.20, 9.20, 0.00, 0),
    ("嘉合基金", "基金", "上海", "华东区域组", "程啸辰", 16, 12.20, 5.90, 0.40, 0.20, 0.30, 0.40, 1),
    ("中原证券", "券商自营", "上海", "华东区域组", "程啸辰", 9, 9.50, 1.40, 4.00, 0.50, 5.50, 0.00, 0),
    ("华泰证券资管", "券商资管", "深圳", "华南区域组", "郑娅岐", 8, 3.11, 2.51, 1.96, 0.00, 0.85, 0.61, 3),
    ("中金基金", "基金", "北京", "华北区域组", "王远东", 8, 4.00, 0.90, 1.70, 0.80, 0.60, 0.00, 0),
    ("苏州银行", "城商行", "江苏", "华东区域组", "李骞", 6, 2.50, 0.70, 1.20, 0.30, 1.70, 0.70, 2),
    ("宁波通商银行", "城商行", "浙江", "华东区域组", "杨浅非", 5, 7.90, 6.30, 7.90, 0.00, 1.50, 0.00, 0),
    ("海峡银行", "城商行", "福建", "华南区域组", "郝浩杰", 4, 3.00, 0.30, 1.90, 0.50, 1.90, 0.00, 0),
    ("国联民生证券资管", "券商资管", "江苏", "华东区域组", "华羚翔", 3, 1.50, 0.00, 1.30, 0.00, 1.00, 0.00, 0),
    ("海富通基金", "基金", "上海", "华东区域组", "杨浅非", 3, 6.10, 4.20, 0.00, 5.10, 0.00, 0.00, 0),
    ("广州农商理财", "农村金融", "广东", "华南区域组", "金皓", 1, 0.30, 0.30, 0.30, 0.00, 0.00, 0.00, 0),
    ("银叶投资", "私募", "上海", "华东区域组", "郑舒月", 1, 1.50, 0.00, 1.50, 1.50, 0.00, 0.00, 0),
]

ANCHOR_RECORDS = {
    "景顺长城": [
        ("26三峡新能MTN004", "102680101.IB", "中国三峡新能源(集团)股份有限公司", "3Y", 3.0, "3年", "", "电力、热力、燃气及水生产和供应业", "银行间主承", "主承", 1.00, 0.40, "北京", "2026-06-12"),
        ("26中核汇能MTN001", "102680102.IB", "中核汇能有限公司", "3+N", 3.0, "3年", "AAA", "电力、热力、燃气及水生产和供应业", "银行间主承", "主承", 0.50, 0.30, "北京", "2026-06-24"),
        ("26云能MTN003", "102680103.IB", "云南省能源投资集团有限公司", "3Y", 3.0, "3年", "AAA", "电力、热力、燃气及水生产和供应业", "银行间参团", "参团", 1.00, 0.50, "云南省", "2026-05-18"),
        ("23之江城投MTN001", "102300338.IB", "杭州之江城市建设投资集团有限公司", "3+2", 3.0, "3年", "", "建筑业", "SALES_FLOW_RESELL", "转售", 0.50, 0.50, "浙江省", "2026-03-10"),
        ("23顺德控股MTN001", "102300339.IB", "广东顺德控股集团有限公司", "3+2", 3.0, "3年", "AAA", "综合", "SALES_FLOW_RESELL", "转售", 0.40, 0.40, "广东省", "2026-04-15"),
        ("23宜昌高新MTN002", "102300340.IB", "宜昌高新投资开发有限公司", "3+2", 3.0, "3年", "", "建筑业", "SALES_FLOW_RESELL", "转售", 0.40, 0.40, "湖北省", "2026-07-08"),
        ("23金牛环境MTN001", "102300341.IB", "成都金牛环境投资集团有限公司", "3+2", 3.0, "3年", "", "电力、热力、燃气及水生产和供应业", "SALES_FLOW_RESELL", "转售", 0.40, 0.40, "四川省", "2026-09-12"),
    ],
    "宁波通商银行": [
        ("26京国资MTN004", "102680201.IB", "北京国有资本运营管理有限公司", "3Y", 3.0, "3年", "AAA", "综合", "银行间主承", "主承", 1.00, 0.80, "北京", "2026-03-17"),
        ("26京国资MTN009", "102680202.IB", "北京国有资本运营管理有限公司", "3Y", 3.0, "3年", "AAA", "综合", "银行间主承", "主承", 0.50, 0.50, "北京", "2026-05-25"),
        ("26绍黄酒MTN001", "102680203.IB", "中国绍兴黄酒集团有限公司", "3+2", 3.0, "3年", "", "制造业", "银行间参团", "参团", 2.80, 2.20, "浙江省", "2026-04-22"),
    ],
    "创金合信": [
        ("26华润MTN003A", "102680301.IB", "华润股份有限公司", "3Y", 3.0, "3年", "AAA", "综合", "银行间主承", "主承", 1.40, 0.30, "广东省", "2026-04-16"),
        ("26京国资MTN006", "102680302.IB", "北京国有资本运营管理有限公司", "3Y", 3.0, "3年", "AAA", "综合", "银行间主承", "主承", 1.00, 0.20, "北京", "2026-04-16"),
        ("26中石集MTN005", "102680303.IB", "中国石油化工集团有限公司", "3Y", 3.0, "3年", "", "采矿业", "银行间参团", "参团", 0.40, 0.10, "北京", "2026-07-24"),
        ("23国惠投资MTN001B", "102380257.IB", "山东发展投资控股集团有限公司", "3+2", 3.0, "3年", "", "租赁和商务服务业", "SALES_FLOW_RESELL", "转售", 0.20, 0.20, "山东省", "2026-02-18"),
        ("23知识城MTN003", "102380258.IB", "知识城(广州)投资集团有限公司", "3+2", 3.0, "3年", "AAA", "综合", "SALES_FLOW_RESELL", "转售", 0.30, 0.30, "广东省", "2026-08-31"),
    ],
    "国联民生证券": [
        ("26广州高新MTN001", "102680401.IB", "广州高新区投资集团有限公司", "3+2", 3.0, "3年", "AAA", "综合", "银行间主承", "主承", 1.80, 0.80, "广东省", "2026-02-03"),
        ("26中交四航MTN003", "102680402.IB", "中交第四航务工程局有限公司", "3Y", 3.0, "3年", "AAA", "建筑业", "银行间主承", "主承", 0.50, 0.30, "广东省", "2026-07-29"),
    ],
    "富荣基金": [
        ("26川水电MTN001", "102680501.IB", "四川省水电投资经营集团有限公司", "3Y", 3.0, "3年", "AAA", "电力、热力、燃气及水生产和供应业", "银行间参团", "参团", 0.80, 0.10, "四川省", "2026-05-11"),
        ("26川水电MTN002", "102680502.IB", "四川省水电投资经营集团有限公司", "3Y", 3.0, "3年", "", "电力、热力、燃气及水生产和供应业", "银行间参团", "参团", 0.70, 0.10, "四川省", "2026-08-19"),
        ("26特区建工MTN001", "102680503.IB", "深圳市特区建工集团有限公司", "3Y", 3.0, "3年", "AAA", "建筑业", "银行间参团", "参团", 0.60, 0.00, "广东省", "2026-09-24"),
    ],
    "中原证券": [
        ("26水网水务MTN001", "102680601.IB", "中国南水北调集团水网投资有限公司", "3Y", 3.0, "3年", "AAA", "电力、热力、燃气及水生产和供应业", "银行间主承", "主承", 4.00, 0.60, "北京", "2026-06-11"),
    ],
    "海富通基金": [
        ("26国家电网MTN002", "102680701.IB", "国家电网有限公司", "5Y", 5.0, "3-5年", "", "电力、热力、燃气及水生产和供应业", "银行间主承", "主承", 2.60, 2.00, "北京", "2026-04-12"),
        ("26华能集MTN005", "102680702.IB", "中国华能集团有限公司", "5Y", 5.0, "3-5年", "", "电力、热力、燃气及水生产和供应业", "银行间主承", "主承", 2.50, 2.20, "北京", "2026-07-05"),
    ],
    "华泰证券资管": [
        ("23知识城MTN003", "102380258.IB", "知识城(广州)投资集团有限公司", "3+2", 3.0, "3年", "AAA", "综合", "SALES_FLOW_RESELL", "转售", 0.20, 0.20, "广东省", "2026-08-31"),
    ],
    "苏州银行": [
        ("23康田置业MTN001", "102380259.IB", "重庆康田置业(集团)有限公司", "3+2", 3.0, "3年", "AAA", "房地产业", "SALES_FLOW_RESELL", "转售", 0.40, 0.40, "重庆", "2026-06-30"),
    ],
}

GENERIC_ISSUERS = [
    ("国家能源投资集团有限责任公司", "电力、热力、燃气及水生产和供应业", "北京"),
    ("中国大唐集团有限公司", "电力、热力、燃气及水生产和供应业", "北京"),
    ("浙江省能源集团有限公司", "电力、热力、燃气及水生产和供应业", "浙江省"),
    ("江苏交通控股有限公司", "交通运输、仓储和邮政业", "江苏省"),
    ("上海城投(集团)有限公司", "综合", "上海"),
    ("成都兴城投资集团有限公司", "建筑业", "四川省"),
    ("山东高速集团有限公司", "交通运输、仓储和邮政业", "山东省"),
    ("北京首都开发控股(集团)有限公司", "房地产业", "北京"),
    ("广州越秀集团股份有限公司", "综合", "广东省"),
    ("福建省投资开发集团有限责任公司", "综合", "福建省"),
    ("重庆市城市建设投资(集团)有限公司", "建筑业", "重庆"),
    ("中国中铁股份有限公司", "建筑业", "北京"),
]


def random_date(start="2026-01-06", end="2026-12-02"):
    d0 = datetime.strptime(start, "%Y-%m-%d")
    d1 = datetime.strptime(end, "%Y-%m-%d")
    return (d0 + timedelta(days=random.randint(0, (d1 - d0).days))).strftime("%Y-%m-%d")


def split_amount(total, k):
    if k <= 0:
        return []
    if total <= 0:
        return [0.0] * k
    weights = [random.uniform(0.5, 1.5) for _ in range(k)]
    s = sum(weights)
    vals = [round(total * w / s, 2) for w in weights]
    diff = round(total - sum(vals), 2)
    vals[0] = round(max(0.0, vals[0] + diff), 2)
    return vals


def build_mtn_ledger() -> pd.DataFrame:
    """严格构建 259 条中票记录（16 家客户指标与真实 Trace 完全对齐）。"""
    rows = []
    bond_seq = 1000

    for (cname, ctype, carea, cgroup, cmanager, n, total_bid, total_alloc,
         target_3y, target_energy, target_aaa, target_resell, target_n_resell) in CLIENTS:

        anchors = ANCHOR_RECORDS.get(cname, [])
        client_rows = []

        for rec in anchors:
            bname, bcode, issuer, term, tnum, tstr, rating, ind, ptype, role, bid, alloc, prov, idate = rec
            client_rows.append({
                "allocated_amount(亿元)": alloc,
                "bid_amount(亿元)": bid,
                "bond_class": "中票",
                "bond_code": bcode,
                "bond_name": bname,
                "bond_rating": rating,
                "cus_area": carea,
                "cus_depart": "销售交易部",
                "cus_group": cgroup,
                "cus_manager": cmanager,
                "cus_name": cname,
                "cus_support": "何嘉峥",
                "cus_type": ctype,
                "industriesname": ind,
                "is_lgfv": 1 if "城投" in bname or "高新" in bname else 0,
                "issue_date": idate,
                "issuer_name": issuer,
                "key_role": "核心" if ptype == "银行间主承" else "参与",
                "our_role": role,
                "product_type": ptype,
                "proj_mananger": "项目经理A",
                "province": prov,
                "term": term,
                "term_num": tnum,
                "term_str": tstr,
            })

        rem_n = n - len(client_rows)
        rem_bid = round(max(0.0, total_bid - sum(r["bid_amount(亿元)"] for r in client_rows)), 2)
        rem_3y = round(max(0.0, target_3y - sum(r["bid_amount(亿元)"] for r in client_rows if r["term_num"] == 3.0)), 2)
        rem_energy = round(max(0.0, target_energy - sum(r["bid_amount(亿元)"] for r in client_rows if "电力" in r["industriesname"])), 2)
        rem_aaa = round(max(0.0, target_aaa - sum(r["bid_amount(亿元)"] for r in client_rows if r["bond_rating"] == "AAA")), 2)
        rem_resell = round(max(0.0, target_resell - sum(r["bid_amount(亿元)"] for r in client_rows if r["our_role"] == "转售")), 2)
        rem_n_resell = max(0, target_n_resell - sum(1 for r in client_rows if r["our_role"] == "转售"))

        if rem_n > 0:
            if rem_3y <= 0:
                n_3y_rem = 0
            elif rem_3y >= rem_bid - 0.01:
                n_3y_rem = rem_n
            else:
                n_3y_rem = max(1, min(rem_n - 1, int(round(rem_n * (rem_3y / max(rem_bid, 0.01))))))
            n_other_rem = rem_n - n_3y_rem

            bids_3y = split_amount(rem_3y, n_3y_rem)
            bids_other = split_amount(round(max(0.0, rem_bid - rem_3y), 2), n_other_rem)
            planned = [(b, True) for b in bids_3y] + [(b, False) for b in bids_other]

            energy_left = rem_energy
            aaa_left = rem_aaa
            resell_left = rem_resell
            n_resell_left = rem_n_resell

            for bid_val, is_3y in planned:
                bond_seq += 1
                is_resell = n_resell_left > 0 and resell_left > 0
                if is_resell:
                    bid_val = round(min(bid_val, resell_left), 2) if n_resell_left > 1 else round(resell_left, 2)
                    resell_left = round(max(0.0, resell_left - bid_val), 2)
                    n_resell_left -= 1

                use_energy = energy_left >= bid_val * 0.5 and energy_left > 0.05
                if use_energy:
                    issuer, ind, prov = random.choice(GENERIC_ISSUERS[:3])
                    energy_left = round(max(0.0, energy_left - bid_val), 2)
                else:
                    issuer, ind, prov = random.choice(GENERIC_ISSUERS[3:])

                use_aaa = aaa_left >= bid_val * 0.5 and aaa_left > 0.05
                rating = "AAA" if use_aaa else ""
                if use_aaa:
                    aaa_left = round(max(0.0, aaa_left - bid_val), 2)

                if is_3y:
                    term, tnum, tstr = random.choice([("3Y", 3.0, "3年"), ("3+2", 3.0, "3年")])
                else:
                    term, tnum, tstr = random.choice([("5Y", 5.0, "3-5年"), ("2Y", 2.0, "2年"), ("5+5", 5.0, "5-10年")])

                if is_resell:
                    ptype, role = "SALES_FLOW_RESELL", "转售"
                else:
                    ptype, role = random.choice([("银行间参团", "参团"), ("银行间主承", "主承")])

                short_issuer = issuer[:4]
                client_rows.append({
                    "allocated_amount(亿元)": 0.0,
                    "bid_amount(亿元)": bid_val,
                    "bond_class": "中票",
                    "bond_code": f"1026{bond_seq:05d}.IB",
                    "bond_name": f"26{short_issuer}MTN{bond_seq % 99:03d}",
                    "bond_rating": rating,
                    "cus_area": carea,
                    "cus_depart": "销售交易部",
                    "cus_group": cgroup,
                    "cus_manager": cmanager,
                    "cus_name": cname,
                    "cus_support": "何嘉峥",
                    "cus_type": ctype,
                    "industriesname": ind,
                    "is_lgfv": 1 if ind == "建筑业" else 0,
                    "issue_date": random_date(),
                    "issuer_name": issuer,
                    "key_role": "核心" if ptype == "银行间主承" else "参与",
                    "our_role": role,
                    "product_type": ptype,
                    "proj_mananger": "项目经理A",
                    "province": prov,
                    "term": term,
                    "term_num": tnum,
                    "term_str": tstr,
                })

        cur_bid = round(sum(r["bid_amount(亿元)"] for r in client_rows), 2)
        if abs(cur_bid - total_bid) > 0.001 and len(client_rows) > len(anchors):
            client_rows[-1]["bid_amount(亿元)"] = round(max(0.05, client_rows[-1]["bid_amount(亿元)"] + (total_bid - cur_bid)), 2)

        cur_alloc = round(sum(r["allocated_amount(亿元)"] for r in client_rows), 2)
        rem_alloc = round(max(0.0, total_alloc - cur_alloc), 2)
        if rem_alloc > 0:
            for r in client_rows[len(anchors):] + client_rows[:len(anchors)]:
                if rem_alloc <= 0:
                    break
                cap = round(r["bid_amount(亿元)"] - r["allocated_amount(亿元)"], 2)
                if cap > 0:
                    add = round(min(cap, rem_alloc), 2)
                    r["allocated_amount(亿元)"] = round(r["allocated_amount(亿元)"] + add, 2)
                    rem_alloc = round(rem_alloc - add, 2)

        rows.extend(client_rows)

    return pd.DataFrame(rows, columns=COLUMNS)


def build_extra_bond_classes() -> pd.DataFrame:
    """补充非中票品种（短融、公司债、金融债）共 60 条，支撑更多评测场景。"""
    extra_rows = []
    specs = [
        ("短融", "SCP", "0.75Y", 0.75, "1年以内", "银行间主承", "主承"),
        ("公司债", "G", "3Y", 3.0, "3年", "交易所主承", "主承"),
        ("金融债", "金债", "5Y", 5.0, "3-5年", "银行间参团", "参团"),
    ]
    seq = 5000
    for bclass, code_tag, term, tnum, tstr, ptype, role in specs:
        for i in range(20):
            seq += 1
            c = random.choice(CLIENTS)
            cname, ctype, carea, cgroup, cmanager = c[0], c[1], c[2], c[3], c[4]
            issuer, ind, prov = random.choice(GENERIC_ISSUERS)
            bid = round(random.uniform(0.3, 3.0), 2)
            alloc = round(bid * random.uniform(0.1, 0.8), 2)
            extra_rows.append({
                "allocated_amount(亿元)": alloc,
                "bid_amount(亿元)": bid,
                "bond_class": bclass,
                "bond_code": f"1026{seq:05d}.IB" if bclass != "公司债" else f"24{seq:04d}.SH",
                "bond_name": f"26{issuer[:4]}{code_tag}{i+1:02d}",
                "bond_rating": random.choice(["AAA", "AAA", "AA+", ""]),
                "cus_area": carea,
                "cus_depart": "销售交易部",
                "cus_group": cgroup,
                "cus_manager": cmanager,
                "cus_name": cname,
                "cus_support": "何嘉峥",
                "cus_type": ctype,
                "industriesname": ind,
                "is_lgfv": 1 if ind == "建筑业" else 0,
                "issue_date": random_date(),
                "issuer_name": issuer,
                "key_role": "核心" if role == "主承" else "参与",
                "our_role": role,
                "product_type": ptype,
                "proj_mananger": "项目经理B",
                "province": prov,
                "term": term,
                "term_num": tnum,
                "term_str": tstr,
            })
    return pd.DataFrame(extra_rows, columns=COLUMNS)


def build_client_scale_revenue() -> pd.DataFrame:
    """事先生成 16 家客户 2026 年 1-11 月规模与营收表（供有权限账号查询）。"""
    rows = []
    for c in CLIENTS:
        cname, ctype, carea, _, cmanager, _, total_bid, total_alloc = c[:8]
        for m in range(1, 12):
            scale = round((total_bid / 11.0) * random.uniform(0.7, 1.35) * 1.5, 2)
            rev = round(scale * random.uniform(1.8, 4.2), 2)  # 万元
            rows.append({
                "月份": f"2026-{m:02d}",
                "客户简称": cname,
                "机构类型": ctype,
                "所属地区": carea,
                "客户经理": cmanager,
                "规模合计(亿元)": scale,
                "营收合计(万元)": rev,
            })
    return pd.DataFrame(rows)


def build_auth_rules() -> dict:
    """事先配置按用户邮箱隔离的行级数据权限规则。"""
    return {
        "default_user": "hejiazheng@citics.com",
        "users": {
            "hejiazheng@citics.com": {
                "description": "严格还原真实 Trace 权限：无 102690091.IB、境外项目及客户营收权限",
                "denied_bond_codes": ["102690091.IB"],
                "denied_issuer_keywords": ["香港"],
                "denied_product_types": ["SALES_FLOW_OVERSEAS"],
                "allow_client_scale_revenue": False,
            },
            "admin@citics.com": {
                "description": "全权限测试账号：可查客户规模营收，供扩展场景测试",
                "denied_bond_codes": [],
                "denied_issuer_keywords": [],
                "denied_product_types": [],
                "allow_client_scale_revenue": True,
            },
        },
    }


def build_initial_memory() -> list:
    """事先预置历史业务分析记忆，供 memory_search 检索。"""
    return [
        {
            "id": "mem_20261115102000_a1b2c3d4",
            "content": "一级投标分析常规口径：bid_amount(亿元)与allocated_amount(亿元)单位均为亿元，不可重复换算；城商行枚举值一律用'城商行'。",
            "timestamp": "2026-11-15T10:20:00+08:00",
        },
        {
            "id": "mem_20261128164500_e5f60718",
            "content": "折价券净价估算：当票面利率低于卖方报价(OFR)时，债券处于折价状态，应按剩余期限与年付息现金流贴现测算参考净价。",
            "timestamp": "2026-11-28T16:45:00+08:00",
        },
    ]


if __name__ == "__main__":
    root = os.path.dirname(os.path.abspath(__file__))
    data_dir = os.path.join(root, "data")
    mem_dir = os.path.join(root, "agents", "client_agent", "memory")
    os.makedirs(data_dir, exist_ok=True)
    os.makedirs(mem_dir, exist_ok=True)

    # 1. 全量一级投标台账（259 中票 + 60 其他品种 = 319 条）
    df_mtn = build_mtn_ledger()
    df_extra = build_extra_bond_classes()
    df_all = pd.concat([df_mtn, df_extra], ignore_index=True)
    ledger_path = os.path.join(data_dir, "bond_bid_ledger.xlsx")
    df_all.to_excel(ledger_path, index=False)

    # 2. 客户规模与营收表
    df_rev = build_client_scale_revenue()
    rev_path = os.path.join(data_dir, "client_scale_revenue.xlsx")
    df_rev.to_excel(rev_path, index=False)

    # 3. 权限规则表
    auth_path = os.path.join(data_dir, "auth_rules.json")
    with open(auth_path, "w", encoding="utf-8") as f:
        json.dump(build_auth_rules(), f, ensure_ascii=False, indent=2)

    # 4. 预置记忆库
    mem_path = os.path.join(mem_dir, "memory_store.json")
    with open(mem_path, "w", encoding="utf-8") as f:
        json.dump(build_initial_memory(), f, ensure_ascii=False, indent=2)

    # 清理旧文件名
    old_file = os.path.join(data_dir, "mock_bond_bid_ledger.xlsx")
    if os.path.exists(old_file):
        os.remove(old_file)

    print(f"[OK] {ledger_path} -> total={len(df_all)} rows (中票={len(df_mtn)}, 其他={len(df_extra)})")
    print(f"[OK] {rev_path} -> {len(df_rev)} rows")
    print(f"[OK] {auth_path}")
    print(f"[OK] {mem_path}")
