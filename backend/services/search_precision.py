"""
检索结果精化：在现有 title LIKE 结果上做自动后过滤，减少配件冒充主机、水果冒充数码、
图书类类目下混入游戏手柄等误召。

- 默认开启；设置环境变量 EPC_SEARCH_PRECISION_MODE=0 / false / off 可完全恢复旧行为。
- 类目列表页：按分类面包屑名称做额外过滤（无需改分类树命名即可缓解错分展示）。
- 纯函数、无人工标注、无表结构变更。
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List

# ---------- 开关 ----------


def is_enabled() -> bool:
    raw = (os.environ.get("EPC_SEARCH_PRECISION_MODE") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off", "disabled")


# ---------- 查询侧 ----------


def _q(s: str) -> str:
    return (s or "").strip()


ACCESSORY_HINTS_IN_QUERY = (
    "壳",
    "套",
    "膜",
    "贴",
    "线",
    "充电",
    "支架",
    "挂绳",
    "背夹",
    "钢化",
    "水凝",
    "内胆",
    "键盘膜",
    "屏幕膜",
    "表带",
    "保护套",
    "硅胶套",
    "耳机套",
    "耳机盒",
    "取卡针",
    "卡托",
    "转接头",
    "拓展坞",
    "扩展坞",
)


def query_has_explicit_accessory(keyword: str) -> bool:
    t = _q(keyword)
    return any(x in t for x in ACCESSORY_HINTS_IN_QUERY)


def query_wants_handset(keyword: str) -> bool:
    t = _q(keyword)
    if not t or query_has_explicit_accessory(t):
        return False
    low = t.lower()
    if "iphone" in low and "iphone壳" not in low and "iphone套" not in low:
        return True
    if any(x in t for x in ("智能手机", "5g手机", "4g手机", "全网通手机", "双卡手机", "安卓手机")):
        return True
    if any(x in t for x in ("华为手机", "小米手机", "oppo手机", "vivo手机", "荣耀手机")):
        return True
    if "手机" in t:
        if "手游" in t or "手机壳" in t:
            return False
        return True
    return False


def query_wants_digital_apple(keyword: str) -> bool:
    t = _q(keyword)
    low = t.lower()
    if "iphone" in low or "ipad" in low or "ipod" in low:
        return True
    if "苹果手机" in t:
        return True
    if "苹果" in t and "手机" in t:
        return True
    if "macbook" in low or "imac" in low:
        return True
    return False


def query_wants_tablet(keyword: str) -> bool:
    t = _q(keyword)
    if not t or query_has_explicit_accessory(t):
        return False
    if "平板" in t:
        return True
    low = t.lower()
    if low == "ipad" or low.startswith("ipad ") or " ipad" in low:
        return True
    return False


def query_wants_laptop(keyword: str) -> bool:
    t = _q(keyword)
    if not t or query_has_explicit_accessory(t):
        return False
    low = t.lower()
    keys = ("笔记本", "笔记本电脑", "轻薄本", "游戏本", "手提电脑")
    if any(k in t for k in keys):
        return True
    if "laptop" in low:
        return True
    return False


def query_wants_earphone(keyword: str) -> bool:
    t = _q(keyword)
    if not t:
        return False
    if any(x in t for x in ("耳机套", "耳机壳", "耳机包", "耳塞帽", "耳帽套装")):
        return False
    if query_has_explicit_accessory(t) and "耳机" not in t and "airpods" not in t.lower():
        return False
    low = t.lower()
    if any(x in low for x in ("airpods", "earbuds", "tws")):
        return True
    if any(x in t for x in ("蓝牙耳机", "蓝牙耳", "无线耳机", "降噪耳机", "头戴耳机", "入耳式耳机")):
        return True
    if t == "耳机" or (t.startswith("耳机") and "套" not in t and "壳" not in t):
        return True
    return False


def query_wants_watch(keyword: str) -> bool:
    t = _q(keyword)
    if not t or query_has_explicit_accessory(t):
        return False
    if any(x in t for x in ("表带", "表膜", "表壳")):
        return False
    low = t.lower()
    if "apple watch" in low:
        return True
    if any(x in t for x in ("智能手表", "运动手表", "电话手表", "儿童手表", "腕表", "手表")):
        return True
    return False


def query_wants_fresh_fruit(keyword: str) -> bool:
    """用户搜生鲜水果场景，用于压掉误召的手机等数码。"""
    t = _q(keyword)
    if not t or query_wants_digital_apple(t):
        return False
    # 单独「苹果」在比价/生鲜场景多为水果；「苹果手机」等已由 query_wants_digital_apple 排除
    if t.strip() == "苹果" or re.fullmatch(r"\s*苹果\s*", t):
        return True
    if any(x in t for x in ("水果", "鲜果", "生鲜", "红富士", "阿克苏", "冰糖心")):
        return True
    if "苹果" in t and any(x in t for x in ("斤", "新鲜", "脆甜", "果园", "应当季", "包邮")):
        return True
    return False


# ---------- 标题侧 ----------


_RE_STORAGE = re.compile(r"\d{2,4}\s*[gG][bB]|\d{1,2}\s*\+\s*\d{2,4}[gG]")
_RE_PHONE_WHOLE = re.compile(r"全网通|双卡双待|双卡5[Gg]|双卡4[Gg]|行货手机|\b5[Gg]\b")


def title_looks_handset_accessory_only(title: str) -> bool:
    tl = title or ""
    case_or_membrane = any(
        p in tl for p in ("手机壳", "保护壳", "手机套", "钢化膜", "手机膜", "水凝膜", "贴膜")
    )
    cable_or_power = any(
        p in tl for p in ("充电器", "数据线", "充电头", "快充头", "无线充电器", "无线充")
    )
    power_bank = "移动电源" in tl or "充电宝" in tl

    if case_or_membrane:
        if _RE_STORAGE.search(tl) or _RE_PHONE_WHOLE.search(tl):
            return False
        return True

    if cable_or_power:
        if _RE_STORAGE.search(tl) or _RE_PHONE_WHOLE.search(tl):
            return False
        return True

    if power_bank and not (_RE_STORAGE.search(tl) or _RE_PHONE_WHOLE.search(tl)):
        return True
    return False


FRUIT_TITLE_MARKERS = (
    "水果",
    "新鲜",
    "红富士",
    "阿克苏",
    "冰糖心",
    "脆甜",
    "果园",
    "应当季",
    "坏果包赔",
    "现摘",
)
FRUIT_UNITS = ("斤", "公斤", "500g", "装")


def title_looks_fresh_produce_apple(title: str) -> bool:
    tl = title or ""
    low = tl.lower()
    if "iphone" in low or "ipad" in low or "ios" in low:
        return False
    if _RE_STORAGE.search(tl) or _RE_PHONE_WHOLE.search(tl):
        return False
    if any(x in tl for x in ("国行", "全网通", "双卡")) and re.search(r"\d+\s*[gG][bB]", tl):
        return False
    mk = sum(1 for x in FRUIT_TITLE_MARKERS if x in tl)
    un = sum(1 for x in FRUIT_UNITS if x in tl)
    if mk >= 2 or (mk >= 1 and un >= 1):
        return True
    if "苹果" in tl and ("水果" in tl or un >= 1):
        return True
    return False


_RE_APPLE_CN_GENERATION = re.compile(
    r"苹果\s*[1-9]\d?\s*代|苹果\s*[1-9]\d{0,2}\s*[sSs]?\s*[pP][lL][uU][sS]?|"
    r"苹果\s*[六七八九十]{1,3}\s*[pP][lL]|"
    r"[6-9]\s*[sS]\s*[-\s]*[pP][lL][uU][sS]|[6-9]\s*代\s*苹果",
    re.I,
)
_RE_PHONE_REPAIR = re.compile(
    r"屏幕总成|触摸(屏)?|内外屏|后压屏|原拆|压排|一体屏|后压玻璃|"
    r"显示?屏|内屏|外屏|手机屏|拆机屏|内外触摸",
)


def title_looks_digital_gadget(title: str) -> bool:
    """强数码信号（用于在水果意图下排除）。"""
    tl = title or ""
    low = tl.lower()
    if "iphone" in low or "ipad" in low or "ipod" in low:
        return True
    if re.search(r"苹果\s*\d{2}\s*(?:pro|max|plus|mini|ultra)|promax|pro\s*max", low):
        return True
    if "官翻" in tl or "资源机" in tl or "激活未使用" in tl:
        if "苹果" in tl or "iphone" in low or "ipad" in low:
            return True
    if _RE_APPLE_CN_GENERATION.search(tl):
        return True
    if _RE_PHONE_REPAIR.search(tl) and (
        "苹果" in tl or "iphone" in low or "手机" in tl or "原装" in tl or "拆机" in tl
    ):
        return True
    if any(x in tl for x in ("华为", "小米", "荣耀", "三星", "一加", "魅族", "黑鲨")):
        return True
    if "红米" in tl:
        return True
    if "oppo" in low or "vivo" in low or "iqoo" in low or "redmi" in low or "realme" in low or "oneplus" in low or "honor" in low:
        return True
    if any(x in tl for x in ("全网通", "双卡双待", "国行", "5G手机", "智能手机")):
        return True
    if _RE_STORAGE.search(tl):
        return True
    acc = ("手机壳", "手机套", "保护套", "钢化膜", "手机膜", "水凝膜", "贴膜", "液态硅胶", "磁吸壳")
    if any(p in tl for p in acc):
        if "iphone" in low or "ipad" in low:
            return True
        if _RE_APPLE_CN_GENERATION.search(tl):
            return True
        if re.search(
            r"iqoo|vivo|oppo|华为|小米|红米|redmi|荣耀|三星|魅族|一加|oneplus|realme|\b黑鲨\b",
            low,
            re.I,
        ):
            return True
        if "适用" in tl and "苹果" in tl:
            return True
    if re.search(r"数据线|充电线|充电器|快充|无线充|lightning|type[- ]?c", low) and (
        "苹果" in tl or "iphone" in low
    ):
        return True
    if re.search(r"刷机|越狱|爱思助手", tl):
        return True
    if "监控" in tl and "软件" in tl and ("手机" in tl or "苹果" in tl or "iphone" in low):
        return True
    if ("apple" in low and "watch" in low) or "iwatch" in low or "苹果手表" in tl:
        return True
    return False


TABLET_ACC = (
    "平板壳",
    "平板保护套",
    "平板钢化膜",
    "平板贴膜",
    "平板支架",
    "ipad壳",
    "ipad保护套",
    "ipad钢化膜",
    "ipad贴膜",
    "ipad支架",
)


def title_looks_tablet_accessory_only(title: str) -> bool:
    tl = title or ""
    if not any(p in tl for p in TABLET_ACC):
        return False
    if re.search(r"\d+\.?\d*\s*英寸|\d+\s*寸[屏板幕]|\d{2,3}\s*×", tl):
        return False
    return True


LAPTOP_ACC = (
    "笔记本内胆包",
    "电脑包",
    "笔记本包",
    "单肩电脑包",
    "双肩电脑包",
    "键盘膜",
    "笔记本贴膜",
    "屏幕保护膜",
    "显示器支架",
)


def title_looks_laptop_accessory_only(title: str) -> bool:
    tl = title or ""
    if not any(p in tl for p in LAPTOP_ACC):
        return False
    if re.search(r"酷睿|锐龙|\b(i3|i5|i7|i9|ryzen|r\d)\b|独显|集显|寸笔记本", tl, re.I):
        return False
    return True


EAR_ACC = (
    "耳机套",
    "耳机壳",
    "耳机包",
    "耳机盒套",
    "airpods保护套",
    "airpods壳",
    "airpods套",
    "耳塞帽",
    "硅胶耳塞",
    "耳帽替换",
)


def title_looks_earphone_accessory_only(title: str) -> bool:
    tl = title or ""
    low = tl.lower()
    is_acc = False
    if any(p in tl for p in EAR_ACC):
        is_acc = True
    if "airpods" in low and any(x in tl for x in ("套", "壳", "包", "保护")):
        is_acc = True
    if not is_acc:
        return False
    if re.search(r"蓝牙|降噪|无线耳机|主动降噪|头戴|游戏耳机", tl, re.I):
        return False
    return True


WATCH_ACC = ("表带", "手表膜", "表盘膜", "手表壳", "手表保护套", "watch表带", "apple watch表带", "iwatch表带")


def title_looks_watch_accessory_only(title: str) -> bool:
    tl = title or ""
    if not any(p in tl for p in WATCH_ACC):
        return False
    if re.search(r"智能手表|运动手表|电话手表|心率|血氧|米防水|gps", tl, re.I):
        return False
    return True


_RE_PHONE_LINE = re.compile(
    r"iphone|promax|pro\s*max|mate\s*\d{1,3}|pura\s*\d+|"
    r"小米\s*\d{1,3}|redmi|红米|荣耀\s*\d{2,4}|"
    r"galaxy\s*s\d+|find\s*x\d",
    re.I,
)


def query_suggests_phone_line(keyword: str) -> bool:
    """关键词像搜手机线产品（如 iPhone 15 Pro），但未带壳膜等配件词。"""
    t = _q(keyword)
    if not t or query_has_explicit_accessory(t):
        return False
    return bool(_RE_PHONE_LINE.search(t))


GAMING_GADGET_NEEDLES = (
    "游戏手柄",
    "手柄",
    "无线手柄",
    "蓝牙手柄",
    "吃鸡神器",
    "和平精英",
    "游戏控制器",
    "xbox",
    "ps5",
    "switch",
    "任天堂",
    "forza",
    "摇杆",
    "北通",
    "飞智",
    "八位堂",
    "微软无线游戏",
)


def title_strong_gaming_gadget(title: str) -> bool:
    tl = title or ""
    low = tl.lower()
    if any(x in low for x in ("xbox", "ps5", "switch", "forza")):
        return True
    return any(n in tl for n in GAMING_GADGET_NEEDLES)


def _path_suggests_game_merchandise(path_names: List[str]) -> bool:
    for name in path_names:
        n = name or ""
        if any(
            k in n
            for k in (
                "游戏机",
                "游戏周边",
                "电竞",
                "手游",
                "单机游戏",
                "xbox",
                "ps5",
                "switch",
            )
        ):
            return True
    return False


def _category_path_implies_reading_or_textbook_context(path_names: List[str]) -> bool:
    if _path_suggests_game_merchandise(path_names):
        return False
    for name in path_names:
        n = name or ""
        if any(
            k in n
            for k in (
                "法律",
                "字帖",
                "书法",
                "心理",
                "保健",
                "文学",
                "汉语",
                "小说",
                "诗词",
                "教辅",
                "教材",
                "司法",
                "法考",
                "律考",
                "司考",
            )
        ):
            return True
    if path_names:
        last = path_names[-1] or ""
        if last in ("图书", "书籍", "杂志", "报纸"):
            return True
    return False


def _path_has_narrow_drink_segment(path_names: List[str]) -> bool:
    """明确的酒水/饮料子导航（非复合一级名里的「酒水」字样）。"""
    for name in path_names:
        n = (name or "").strip()
        if not n:
            continue
        if n in ("酒水", "饮料", "酒类", "茶叶", "冲饮", "咖啡", "奶制品饮料"):
            return True
        if n.startswith("饮料") and len(n) <= 12:
            return True
    return False


def _path_is_fresh_produce_context(path_names: List[str]) -> bool:
    if _path_suggests_game_merchandise(path_names):
        return False
    if _path_has_narrow_drink_segment(path_names):
        return False
    for name in path_names:
        n = name or ""
        if any(k in n for k in ("水果", "果品", "鲜果", "蔬菜", "农产品", "农产")):
            return True
        if n == "生鲜" or (n.startswith("生鲜") and "酒水" not in n[:6]):
            # 复合名「生鲜酒水粮油」仍允许后续出现「水果」子类
            return True
    return False


_FRUIT_LEAF_FRAGMENTS = (
    "苹果",
    "百香果",
    "橙",
    "雪梨",
    "猕猴桃",
    "榴莲",
    "火龙果",
    "芒果",
    "草莓",
    "葡萄",
    "西瓜",
    "哈密瓜",
    "柚子",
    "柠檬",
    "樱桃",
    "桃",
    "梨",
    "柑",
    "桔",
    "枣",
    "龙眼",
    "荔枝",
    "杨梅",
    "山竹",
    "椰子",
    "枇杷",
    "雪莲果",
    "柿子",
    "石榴",
    "蓝莓",
    "树莓",
)


def _path_leaf_suggests_fruit_item(path_names: List[str]) -> bool:
    if not path_names:
        return False
    last = (path_names[-1] or "").strip()
    if not last:
        return False
    if last in ("水果", "鲜果", "时令水果", "进口水果"):
        return True
    return any(x in last for x in _FRUIT_LEAF_FRAGMENTS)


def _path_is_strict_fresh_fruit_listing(path_names: List[str]) -> bool:
    return _path_is_fresh_produce_context(path_names) and _path_leaf_suggests_fruit_item(
        path_names
    )


def title_strong_consumer_electronics_clash_fruit(title: str) -> bool:
    """水果类目下不应出现的 3C/配件标题（苹果品牌 vs 水果苹果）。"""
    if title_looks_digital_gadget(title):
        return True
    tl = title or ""
    low = tl.lower()
    if "ios" in low and ("iphone" in low or "ipad" in low or "手机" in tl):
        return True
    return any(
        p in tl
        for p in (
            "液态硅胶",
            "磁吸",
            "lightning",
            "type-c",
            "typec",
            "适用于苹果",
            "适用苹果",
            "苹果数据线",
            "苹果充电",
            "苹果手机",
        )
    )


def title_strong_industrial_beverage_not_raw_fruit(title: str) -> bool:
    """包装饮料/汽水等与「鲜果果品」叶子冲突。"""
    tl = title or ""
    if any(x in tl for x in ("气泡水", "碳酸饮料", "汽水", "碳酸", "听装", "易拉罐")):
        return True
    if "罐" in tl and any(x in tl for x in ("饮料", "汽水", "气泡", "ml", "毫升")):
        return True
    if re.search(r"\d+\s*罐", tl) and ("饮料" in tl or "气泡" in tl or "汽水" in tl):
        return True
    if re.search(r"(?:^|[^0-9])(?:240|250|260|280|300|310|320|330|500|800)\s*ml", tl, re.I):
        if any(x in tl for x in ("碳酸饮料", "气泡", "汽水", "罐装")):
            return True
    return False


# ---------- 茗茶细分叶子：排除「茶轴」「口红色号」「猫砂」等噪声 ----------


def path_mingcha_variety_leaf(path_names: List[str]) -> bool:
    """面包屑含「茗茶」且当前为具体茶品叶子（非仅停留在「茗茶」节点）。"""
    if not path_names:
        return False
    joined = ">".join(path_names)
    if "茗茶" not in joined:
        return False
    last = (path_names[-1] or "").strip()
    if last == "茗茶":
        return False
    return True


def title_pollutes_mingcha_variety_leaf(title: str, leaf_name: str = "") -> bool:
    """标题与「原叶茶/传统茶」细分子类语义冲突（键盘轴体、彩妆、宠物砂、即饮茶咖等）。"""
    t = title or ""
    if not t.strip():
        return False
    low = t.lower()
    ln = (leaf_name or "").strip()

    if any(
        x in t
        for x in (
            "茶轴",
            "青轴",
            "红轴",
            "黑轴",
            "黄轴",
            "机械键盘",
            "键盘轴",
            "轴体",
            "客制化轴",
            "热插拔",
        )
    ):
        return True
    if "轴" in t and "键盘" in t:
        return True

    if "猫砂" in t or "豆腐砂" in t:
        return True

    if any(x in t for x in ("口红", "唇釉", "唇膏", "唇泥", "丝绒唇", "子弹头")):
        if any(x in t for x in ("红茶", "绿茶", "乌龙", "铁观音", "茉莉", "冻柠", "奶茶色", "茶色")):
            return True
        if "魅可" in t or "mac " in low or "m.a.c" in low:
            return True

    if "面膜" in t and "红茶" in t:
        return True
    if "馥蕾诗" in t and "红茶" in t:
        return True

    if ln == "茉莉花茶" or "茉莉花茶" in ln:
        if any(x in t for x in ("豆乳", "维他奶", "豆奶", "植物奶", "乳饮料")):
            return True

    if ln == "红茶" or ("红茶" in ln and "枸杞" not in ln):
        if any(x in t for x in ("雀巢咖啡", "速溶咖啡", "黑咖啡", "nescafe", "nespresso")):
            return True
        if "元气森林" in t and ("冰茶" in t or "柠檬茶" in t):
            return True

    if "铁观音" in ln:
        if any(x in t for x in ("星巴克", "茶咖", "咖啡饮料", "拿铁")):
            return True

    if "龙井" in ln:
        if any(x in t for x in ("茶酥", "糕点", "雪媚娘", "酥饼", "点心", "茶馅")):
            return True

    return False


def path_grocery_without_beauty_aisle(path_names: List[str]) -> bool:
    """生鲜/酒水/粮油大线下的类目页，且路径上未出现美妆/个护专门分区。"""
    if not path_names:
        return False
    chain = ">".join(path_names)
    if not any(x in chain for x in ("生鲜", "酒水", "粮油")):
        return False
    if any(x in chain for x in ("美妆", "彩妆", "护肤", "个护", "香水", "洗护")):
        return False
    return True


def title_strong_color_cosmetic(title: str) -> bool:
    """唇部彩妆（易误入食品饮料排序列表）。"""
    t = title or ""
    if any(x in t for x in ("口红", "唇釉", "唇膏", "唇泥", "唇彩")):
        return True
    if "完美日记" in t and any(x in t for x in ("唇", "口红")):
        return True
    if "兰蔻" in t and any(x in t for x in ("唇膏", "口红", "唇釉", "裸唇")):
        return True
    return False


def title_strong_pet_food(title: str) -> bool:
    t = title or ""
    return any(x in t for x in ("猫粮", "狗粮", "猫主粮", "犬主粮"))


def title_strong_snack_spicy_gift_junk(title: str) -> bool:
    """辣条/辣味零食礼包等，易误入美妆叶子。"""
    t = title or ""
    return any(
        x in t
        for x in (
            "辣条",
            "卫龙",
            "豆筋",
            "大刀肉",
            "面筋",
            "馍片",
            "馍丁",
            "辣卤",
            "相思卷",
            "儿时经典",
            "怀旧零食",
            "良品铺子",
            "比比赞",
            "麻辣王子",
            "香辣大面筋",
            "素肉辣条",
            "豆干辣条",
            "零食大礼包",
            "火辣大满贯",
        )
    )


def title_strong_eyeglasses_listing(title: str) -> bool:
    """配镜/框镜类标题（非泳镜护目）。"""
    t = title or ""
    if not any(
        x in t
        for x in (
            "眼镜",
            "镜框",
            "镜架",
            "配镜",
            "近视",
            "散光",
            "防蓝光",
            "变色眼镜",
            "变色镜",
            "半框",
            "全框",
            "眉线框",
            "素颜镜",
            "TR90",
            "可配度数",
        )
    ):
        return False
    if any(x in t for x in ("泳镜", "滑雪镜", "护目镜", "潜水镜", "防风沙镜")):
        return False
    return True


def path_is_lipstick_leaf(path_names: List[str]) -> bool:
    if not path_names:
        return False
    if (path_names[-1] or "").strip() != "口红":
        return False
    chain = ">".join(path_names)
    return "魅力彩妆" in chain


def title_pollutes_lipstick_leaf(title: str) -> bool:
    """魅力彩妆>口红：仅保留唇部彩妆；挡眼镜、零食、洁面、面膜、饮料等。"""
    t = title or ""
    if not t.strip():
        return True
    lip_core = any(
        x in t
        for x in (
            "口红",
            "唇釉",
            "唇泥",
            "唇彩",
            "染唇液",
            "雾面唇",
            "丝绒唇釉",
            "哑光唇",
            "唇霜",
        )
    )
    lip_soft = any(x in t for x in ("唇膏", "唇蜜", "唇油", "变色唇膏", "变色口红"))
    if lip_core:
        if title_strong_eyeglasses_listing(t) and any(x in t for x in ("眼镜", "镜框", "配镜")):
            return True
        return False
    if lip_soft:
        if title_strong_eyeglasses_listing(t):
            return True
        if any(x in t for x in ("洗面奶", "洁面乳", "洁面膏", "面膜", "冷敷贴")):
            return True
        if title_strong_snack_spicy_gift_junk(t):
            return True
        return False
    if title_strong_eyeglasses_listing(t):
        return True
    if title_strong_snack_spicy_gift_junk(t):
        return True
    if any(x in t for x in ("洗面奶", "洁面乳", "洁面膏", "男士洗面", "欧莱雅男士", "隆力奇", "蛇胆")):
        return True
    if any(x in t for x in ("医用冷敷贴", "冷敷贴", "敷料", "补水面膜", "润肤面膜", "蜗牛奢宠")):
        return True
    if any(x in t for x in ("鸡胸肉", "代餐", "健身餐")):
        return True
    if any(x in t for x in ("黑咖啡", "速溶咖啡", "酵素黑咖啡", "电解质水", "东鹏补水", "东鹏特饮")):
        return True
    return True


def path_is_beauty_facial_care_hub_leaf(path_names: List[str]) -> bool:
    """美妆个护>面部护理（中间层，商品直连此节点时）。"""
    if not path_names or len(path_names) < 2:
        return False
    if (path_names[-1] or "").strip() != "面部护理":
        return False
    chain = ">".join(path_names)
    return "美妆" in chain or "个护" in chain


def title_pollutes_beauty_facial_care_hub_leaf(title: str) -> bool:
    """面部护理聚合页：挡零食、眼镜、纯唇部彩妆等。"""
    t = title or ""
    if not t.strip():
        return True
    if title_strong_snack_spicy_gift_junk(t):
        return True
    if title_strong_eyeglasses_listing(t):
        return True
    if any(x in t for x in ("黑咖啡", "速溶咖啡", "电解质水", "东鹏")):
        return True
    if any(x in t for x in ("口红", "唇釉", "唇泥", "唇彩")) and "卸妆" not in t:
        return True
    skin_ok = any(
        x in t
        for x in (
            "洁面",
            "洗面奶",
            "水乳",
            "面霜",
            "精华",
            "护肤",
            "保湿",
            "补水",
            "爽肤",
            "乳液",
            "眼霜",
            "防晒",
            "卸妆",
            "面膜",
            "冷敷贴",
            "医用冷敷",
            "修护",
            "敏感肌",
            "水光亮肤",
        )
    )
    if skin_ok:
        return False
    return False


def path_is_psychology_health_book_leaf(path_names: List[str]) -> bool:
    """图书>保健心理类书籍等：须像心理/保健读物，排除乐器、3C、考研全科 bundle、文具。"""
    if not path_names:
        return False
    last = (path_names[-1] or "").strip()
    if last == "保健心理类书籍":
        return True
    if "保健" in last and "心理" in last and "书" in last:
        return True
    return False


def title_pollutes_psychology_health_book_leaf(title: str) -> bool:
    """与「保健心理类书籍」语义明显不符的标题（仍可能因泛词误挂）。"""
    t = title or ""
    if not t.strip():
        return False
    psych_like = any(
        x in t
        for x in (
            "心理学",
            "心理咨询",
            "心理自助",
            "心理健康",
            "精神卫生",
            "抑郁",
            "焦虑",
            "睡眠障碍",
            "情绪管理",
            "心理学科",
            "心理治疗",
            "认知行为",
            "通俗心理学",
        )
    )
    if any(
        x in t
        for x in (
            "竹笛",
            "笛子",
            "横笛",
            "电子琴",
            "电钢琴",
            "雅马哈",
            "YAMAHA",
            "钢琴键",
            "多功能电子琴",
            "女包",
            "托特",
            "斜挎",
            "子母包",
            "母亲节礼物",
            "听力耳机",
            "考试耳机",
            "人机对话",
            "自动化考试专用耳机",
            "408",
            "王道考研",
            "王道论坛",
            "计算机考研",
            "操作系统考研",
            "数据结构考研",
            "计算机网络考研",
            "组成原理",
            "机试指南",
            "钢笔",
            "中性笔",
            "按动笔",
            "刷题笔",
            "可擦笔",
            "马克笔",
            "圆珠笔",
            "签字笔",
            "笔记本",
            "记事本",
            "软面抄",
            "作文本",
            "草稿本",
            "康奈尔",
            "信纸",
            "便签",
            "网格本",
            "胶状本",
            "文具",
            "字帖",
            "练字帖",
            "临摹本",
            "洞洞笔",
            "洞洞铅笔",
            "削笔刀",
            "卷笔刀",
            "幼儿园",
            "小学生用",
        )
    ):
        return True
    if any(x in t for x in ("瑞幸", "luckin", "luckin coffee", "挪瓦", "NOWWA", "咖啡液", "浓缩咖啡", "冷萃咖啡", "咖啡浓缩")):
        return True
    if not psych_like and any(x in t for x in ("高等数学", "线性代数", "概率论", "数学一", "数学二", "数学三", "高数基础")):
        return True
    if not psych_like and ("无水印" in t or "电子版" in t) and any(x in t for x in ("PDF", "pdf", "打印")):
        return True
    if ("考研" in t or "真题合集" in t or "历年真题" in t) and not psych_like:
        if any(x in t for x in ("英语", "数学", "政治", "日语", "199", "396", "408", "管综", "西综", "中西医", "植物生理")):
            return True
    if not psych_like and any(
        x in t
        for x in (
            "工程热力学",
            "机械制图习题",
            "机械制图.",
            "嵌入式实时",
            "μC/OS",
            "uC/OS",
            "国际贸易(英文版",
            "审计实务",
            "国民经济核算",
            "分类招生",
            "对口升学",
            "公司理财",
            "斯蒂芬·A.罗斯",
            "会计与财务系列",
            "中公20",
            "管理类联考轻松学",
            "综合能力",
            "读研有方",
            "决胜大学学习篇",
            "张雪峰",
        )
    ):
        return True
    if not psych_like and "教材" in t and any(x in t for x in ("习题集", "学习指导书", "同步辅导")):
        if any(x in t for x in ("机械制图", "工程热力学", "嵌入式", "化工", "电路", "模拟电子")):
            return True
    return False


def path_is_strict_apple_fruit_leaf(path_names: List[str]) -> bool:
    """生鲜>水果>苹果：与 Apple 数码、酒水茶叶等严格区分。"""
    if not path_names:
        return False
    if (path_names[-1] or "").strip() != "苹果":
        return False
    chain = ">".join(path_names)
    return "水果" in chain


def title_pollutes_strict_apple_fruit_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if title_looks_digital_gadget(t):
        return True
    if title_strong_industrial_beverage_not_raw_fruit(t):
        return True
    low = t.lower()
    if any(x in t for x in ("啤酒", "白酒", "红酒", "葡萄酒", "精酿", "教士", "整箱装", "小麦啤酒")):
        return True
    if any(
        x in t
        for x in (
            "苦丁茶",
            "铁观音",
            "龙井",
            "绿茶",
            "红茶",
            "乌龙茶",
            "茉莉花茶",
            "普洱茶",
            "茶叶",
            "新茶",
            "毛冬青",
        )
    ):
        return True
    if ("watch" in low or "iwatch" in low) and ("苹果" in t or "apple" in low):
        return True
    if title_looks_fresh_produce_apple(t):
        return False
    if any(x in t for x in ("红富士", "阿克苏", "冰糖心", "花牛", "嘎啦", "丑苹果", "银元帅", "蛇果")):
        return False
    mk = sum(1 for x in FRUIT_TITLE_MARKERS if x in t)
    un = sum(1 for x in FRUIT_UNITS if x in t)
    if "苹果" in t and (mk >= 1 or un >= 1):
        return False
    if "苹果" not in t and mk >= 1 and un >= 1:
        return False
    if "苹果" not in t and not any(x in t for x in ("红富士", "阿克苏", "冰糖心", "花牛", "嘎啦", "蛇果")):
        return True
    if "苹果" in t:
        return True
    return False


def path_is_sofa_furniture_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "沙发"


def title_pollutes_sofa_furniture_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(
        x in t
        for x in (
            "沙发",
            "布艺沙发",
            "真皮沙发",
            "科技布沙发",
            "懒人沙发",
            "功能沙发",
            "沙发床",
            "客厅沙发",
            "小户型沙发",
            "单人沙发",
            "双人沙发",
            "三人沙发",
            "头等舱沙发",
        )
    ):
        return False
    if any(x in t for x in ("枕头", "枕芯", "护颈枕", "记忆棉枕", "羽丝绒枕", "乳胶枕", "大豆枕", "颈椎枕", "睡眠枕", "酒店枕")):
        return True
    if any(x in t for x in ("抱枕", "午睡枕", "趴睡枕")):
        return True
    if any(x in t for x in ("拖把", "墩布", "拖布", "除尘纸", "静电除尘", "可水洗拖把")):
        return True
    if any(x in t for x in ("浴缸", "按摩浴缸", "冲浪浴缸", "泡泡浴", "亚克力浴缸", "独立式浴缸")):
        return True
    if any(x in t for x in ("滑雪服", "滑雪装备", "滑雪裤", "滑雪板", "双板滑雪", "单板滑雪")):
        return True
    if any(x in t for x in ("办公椅", "电脑椅", "会议椅", "电竞椅", "折叠椅", "培训椅", "宿舍椅", "靠背椅")):
        return True
    if any(x in t for x in ("毛巾布拖把", "老式拖把", "一拖净")):
        return True
    return False


def path_is_washing_machine_appliance_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "洗衣机"


def title_pollutes_washing_machine_appliance_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(x in t for x in ("洗衣机龙头", "拖把池龙头", "洗衣池龙头", "拖把池", "洗衣池水龙头")):
        return True
    if any(x in t for x in ("被子", "被芯", "春秋被", "冬被", "棉被", "被褥", "四件套", "家纺")) and "洗衣机" not in t:
        return True
    if any(x in t for x in ("除尘", "除尘器", "静电除尘", "吸尘纸", "拖布吸尘", "清洁空气", "除尘挂件")):
        if "洗衣机" not in t and "洗衣" not in t:
            return True
    if any(x in t for x in ("水龙头", "快开龙头", "冷热龙头")) and any(x in t for x in ("拖把池", "洗衣池", "单冷")):
        return True
    if any(x in t for x in ("滚筒洗衣", "波轮洗衣", "洗烘一体", "迷你洗衣机", "小型洗衣机", "内衣洗衣机")):
        return False
    if "洗衣机" in t and "龙头" not in t and "水池" not in t:
        return False
    return True


def path_is_dashcam_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "行车记录仪"


def title_pollutes_dashcam_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(
        x in t
        for x in (
            "行车记录仪",
            "行车记录",
            "车载记录仪",
            "流媒体后视镜",
            "倒车影像",
            "停车监控",
            "前后双录",
            "双镜头记录仪",
        )
    ):
        return False
    low = t.lower()
    if ("海康" in t or "70迈" in t or "盯盯拍" in t or "360记录仪" in t) and ("记录" in t or "行车" in t or "车载" in t):
        return False
    if any(x in t for x in ("运动相机", "拇指相机", "骑行相机", "自行车码表", "骑行码表", "GPS码表", "无线码表", "功率计")):
        return True
    if "码表" in t and "行车" not in t and "车载" not in t:
        return True
    if any(x in t for x in ("蓝牙音响", "蓝牙音箱", "低音炮", "收款播报", "插卡音箱", "柏林之声", "漫步者")):
        if "车载" not in t and "行车" not in t:
            return True
    if "轮胎" in t and "记录仪" not in t and "记录" not in t:
        return True
    return False


def path_is_management_book_leaf(path_names: List[str]) -> bool:
    if not path_names:
        return False
    if (path_names[-1] or "").strip() != "管理":
        return False
    chain = ">".join(path_names)
    return "图书" in chain or "书籍" in chain


def title_pollutes_management_book_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(
        x in t
        for x in (
            "审计实务",
            "公司理财",
            "罗斯公司理财",
            "管理学原理",
            "罗宾斯",
            "周三多",
            "管理类联考综合能力",
            "199管理类",
        )
    ):
        if "草稿本" not in t and "信纸" not in t and "408" not in t:
            return False
    if any(
        x in t
        for x in (
            "408",
            "天勤高分笔记",
            "天勤408",
            "王道考研",
            "王道论坛",
            "计算机考研",
            "计算机网络",
            "组成原理",
            "数据结构",
            "操作系统考研",
        )
    ):
        return True
    if ("PDF" in t or "pdf" in t or "电子版" in t) and ("考研" in t or "真题" in t):
        return True
    if "打印" in t and any(x in t for x in ("笔记", "跟课", "圈装")):
        return True
    if any(x in t for x in ("李永乐", "660题", "复习全书基础篇", "基础过关660", "武忠祥", "汤家凤")):
        return True
    if "考研" in t:
        if any(x in t for x in ("数学一", "数学二", "数学三", "英语一", "英语二", "政治")):
            if not any(x in t for x in ("199", "管理类联考", "管综", "396", "MBA", "工商管理硕士")):
                return True
    if any(
        x in t
        for x in (
            "草稿本",
            "信纸",
            "便签",
            "软线圈本",
            "水彩絮语",
            "国誉",
            "kokuyo",
            "三年二班",
            "腾然",
            "可印logo",
            "定制印logo",
            "美拉德风笔记本",
        )
    ):
        return True
    if "笔记本" in t or "记事本" in t:
        if any(x in t for x in ("文具", "高颜值", "ins风", "考研专用", "可平摊", "加厚本子", "礼盒套装")):
            if "教材" not in t and "出版社" not in t:
                return True
    return False


def path_is_smart_webcam_leaf(path_names: List[str]) -> bool:
    if not path_names:
        return False
    if (path_names[-1] or "").strip() != "摄像头":
        return False
    return any("智能设备" in (n or "") for n in path_names)


def title_pollutes_smart_webcam_leaf(title: str) -> bool:
    """智能设备>摄像头：须明确是外接/会议/网课用摄像设备；其余（主机、手机、家电、户外）一律判污染。"""
    t = title or ""
    low = t.lower()
    if not t.strip():
        return True
    pc_cam = any(
        x in t
        for x in (
            "网络摄像头",
            "电脑摄像头",
            "USB摄像头",
            "usb摄像头",
            "网课摄像头",
            "直播摄像头",
            "视频会议摄像",
            "会议摄像头",
            "免驱摄像",
            "外接摄像头",
            "外置摄像头",
            "2K摄像",
            "4K摄像",
            "摄像模组",
        )
    )
    phoneish = bool(
        any(
            x in t
            for x in (
                "智能手机",
                "5G手机",
                "拍照手机",
                "游戏手机",
                "电竞手机",
                "全网通",
                "折叠屏",
                "国家补贴",
                "徕卡影像",
                "蔡司",
            )
        )
        or any(x in t for x in ("骁龙8", "骁龙7", "骁龙 8", "天玑9", "天玑8", "天玑 9", "天玑 8"))
        or re.search(r"\d+\s*\+\s*\d+[gG]", t)
        or ("mAh" in t or "毫安电池" in t or "蓝海电池" in t)
        or any(x in low for x in ("iqoo", "iphone", "honor"))
        or any(x in t for x in ("前置摄像头", "后置摄像头", "主摄", "超广角", "潜望", "三摄", "四摄"))
    )
    if phoneish and "数码相机" not in t and "CCD" not in t:
        if not pc_cam and not any(x in t for x in ("数码相机", "数码照相机", "卡片机", "ccd相机", "学生相机")):
            return True
    # 注意：手机文案常见「三摄/四摄」「高清摄像头」，不能把单独「摄像头」当外接设备保留信号。
    keep = pc_cam
    if not keep and "视频会议" in t and "摄像头" in t:
        keep = True
    if not keep and "免驱" in t and any(x in t for x in ("摄像", "摄像头", "网课", "USB", "usb")):
        keep = True
    if not keep and any(
        x in t
        for x in (
            "数码相机",
            "数码照相机",
            "傻瓜相机",
            "卡片机",
            "ccd相机",
            "CCD",
            "学生相机",
            "翻转屏相机",
            "前后双摄",
            "微单",
            "入门微单",
        )
    ):
        if "打火机" in t or "防风打火" in t or "直冲火机" in t:
            pass
        elif "镜头" in t and not any(x in t for x in ("相机", "照相机", "ccd相机", "数码相机")):
            pass
        else:
            # 消费级随身拍/卡片机（非手机），允许挂在「智能设备>摄像头」叶子（与 USB 网络摄像头混排时的折中）
            keep = True
    if not keep:
        if "网课" in t and any(x in t for x in ("摄像", "摄像头", "USB摄像", "usb摄像", "免驱摄像", "高清视频", "授课")):
            keep = True
        if any(x in low for x in ("webcam", "c920", "c930", "c270", "c922", "c310")):
            keep = True
        if "罗技" in t and any(x in t for x in ("摄像", "网课", "会议", "直播", "C92", "C93", "C27")):
            keep = True
    if keep:
        return False
    if any(
        x in t
        for x in (
            "电饭煲",
            "电饭锅",
            "电压力锅",
            "豆浆机",
            "电煮锅",
            "养生壶",
            "空气炸锅",
            "微波炉",
            "电热水壶",
            "破壁机",
            "加湿器",
            "除螨仪",
            "剃须刀",
            "袜子",
            "男袜",
            "女袜",
            "浪莎",
            "内裤",
            "文胸",
            "台式电脑",
            "电脑主机",
            "组装电脑",
            "DIY组装",
            "diy组装",
            "海景房",
            "全家桶",
            "一体机",
            "显示器",
            "笔记本",
            "平板电脑",
            "MateBook",
            "ThinkPad",
            "游戏本",
            "轻薄本",
            "RTX",
            "GTX",
            "5080",
            "5090",
            "5070",
            "5060",
            "酷睿i",
            "锐龙R",
            "浴缸",
            "帐篷",
            "天幕",
            "露营",
            "被子",
            "被芯",
            "大豆纤维被",
            "四件套",
            "手机",
            "5G",
            "全网通",
            "折叠屏",
            "游戏手机",
            "电竞手机",
            "骁龙",
            "天玑",
            "iQOO",
            "充电宝",
            "移动电源",
            "数据线",
            "钢化膜",
            "手机壳",
            "保温壶",
            "焖茶壶",
            "茶水分离",
            "真空保温",
            "菜板",
            "砧板",
            "擀面板",
            "实木床",
            "悬浮床",
            "榻榻米",
            "人体工学椅",
            "电竞椅",
            "办公椅",
            "拖把",
            "墩布",
            "水龙头",
            "面盆龙头",
            "洗手盆",
            "冷热龙",
            "小便池",
            "冲水阀",
            "纱窗",
            "观赏鱼",
            "鱼药",
            "烂尾",
            "水族",
            "筷子",
            "筷笼",
            "筷筒",
            "餐厨具收纳",
            "置物架",
            "沥水",
        )
    ):
        return True
    if re.search(r"\d+\+\d+[gG].*256[gG]|12[gG]\+256[gG]|^\s*\d+\.?\d*\s*英寸.*(?:大屏|直屏)", t):
        if "摄像" not in t and "相机" not in t and "CCD" not in t:
            return True
    if "mAh" in t or "5300mAh" in t or "蓝海电池" in t:
        if "摄像头" not in t and "免驱" not in t and "USB摄像" not in t:
            return True
    if "iqoo" in low or "iqo" in low:
        return True
    if "主机" in t and any(x in t for x in ("显卡", "组装", "酷睿", "锐龙", "华硕", "微星")):
        return True
    if "英寸" in t and any(x in t for x in ("珠峰屏", "小直屏", "游戏手机", "电竞")):
        return True
    if ("镜头" in t or "Lens" in t) and any(x in t for x in ("F/", "mm", "卡口", "全画幅", "微单镜头", "变焦", "腾龙", "适马", "佳能RF", "索尼FE")):
        if "USB摄像" not in t and "网络摄像" not in t and "电脑摄像头" not in t:
            return True
    if any(x in t for x in ("耳麦", "头戴式耳机", "头戴耳机", "教育耳机", "听力耳机", "网课耳麦")):
        if "摄像" not in t and "摄像头" not in t:
            return True
    if any(x in t for x in ("打火机", "防风打火", "直冲火机", "批发商超卡片机")):
        return True
    # 该叶子历史误分极多：未命中明确「外接/网课/相机」保留信号时，默认判污染（由分类器另选）。
    return True


def path_is_phone_handset_leaf(path_names: List[str]) -> bool:
    if not path_names or len(path_names) < 2:
        return False
    if (path_names[-1] or "").strip() != "手机":
        return False
    return (path_names[-2] or "").strip() == "手机通讯"


def title_pollutes_phone_handset_leaf(title: str) -> bool:
    t = title or ""
    low = t.lower()
    if not t.strip():
        return False
    if any(x in t for x in ("智能手机", "5G手机", "4G手机", "折叠屏手机", "全网通手机")):
        return False
    if any(x in t for x in ("折叠屏", "三折叠屏", "三折叠", "大折叠", "小折叠")):
        return False
    if "iphone" in low:
        return False
    if re.search(r"(华为|小米|vivo|OPPO|荣耀|一加|iqoo).{0,8}手机", t, re.I):
        return False
    if any(x in t for x in ("无线鼠标", "蓝牙鼠标", "静音鼠标", "办公鼠标", "游戏鼠标", "有线鼠标")):
        return True
    if any(x in t for x in ("机械键盘", "薄膜键盘", "键鼠套装", "鼠标键盘")):
        return True
    if any(x in t for x in ("台式电脑", "电脑主机", "组装电脑", "DIY组装", "diy组装", "酷睿i", "锐龙R")) and "手机" not in t:
        return True
    if "显示器" in t and any(x in t for x in ("英寸", "寸屏", "27寸", "24寸", "32寸", "144Hz", "165Hz", "180Hz")):
        return True
    if "笔记本" in t and "电脑" in t:
        return True
    if "平板电脑" in t or "ipad" in low or "matepad" in low:
        return True
    return False


def path_is_facial_cleanser_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "洁面乳"


def title_pollutes_facial_cleanser_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(x in t for x in ("洁面", "洗面奶", "洁面乳", "氨基酸洁面", "控油洁面", "卸妆洁面")):
        return False
    if any(x in t for x in ("口红", "唇釉", "唇泥", "唇彩", "染唇液")) and not any(
        x in t for x in ("洁面", "卸妆洁面", "洗脸")
    ):
        return True
    if title_strong_snack_spicy_gift_junk(t):
        return True
    if title_strong_eyeglasses_listing(t):
        return True
    if any(
        x in t
        for x in (
            "元气森林",
            "气泡水",
            "碳酸饮料",
            "汽水",
            "整箱饮料",
            "0糖0脂",
            "0糖0卡",
            "解渴饮料",
            "苏打水",
            "椰子水",
            "椰汁",
            "农夫山泉",
            "怡宝",
            "百岁山",
            "维他命",
            "维他命水",
            "界界乐",
            "柠檬味饮料",
            "多口味饮料",
            "批发特价",
            "低脂鸡肉肠",
            "午餐肉",
            "达利园",
            "维他奶",
            "果味茶",
            "青梅绿茶",
            "柠檬红茶",
            "250ml",
            "500ml*",
            "鸡胸肉",
            "豆皮肉卷",
            "移动固态",
            "移动电源",
            "充电宝",
            "10000毫安",
        )
    ):
        return True
    return False


def path_is_desk_lamp_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "台灯"


def title_pollutes_desk_lamp_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(
        x in t
        for x in (
            "台灯",
            "护眼灯",
            "书桌灯",
            "学习灯",
            "床头灯",
            "宿舍灯",
            "充电台灯",
            "大路灯",
            "国AA",
            "全光谱",
            "欧普照明",
            "雷士照明",
            "飞利浦",
        )
    ):
        return False
    if any(x in t for x in ("水龙头", "面盆龙头", "冷热龙头", "花洒", "淋浴龙头", "洗菜盆")):
        return True
    if any(x in t for x in ("竹笛", "横笛", "笛子", "考级笛", "演奏级笛", "洞箫", "葫芦丝")):
        return True
    return False


def path_is_bluetooth_earphone_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "蓝牙耳机"


def title_pollutes_bluetooth_earphone_leaf(title: str) -> bool:
    """时尚影音>蓝牙耳机：去掉「手机整机+赠品耳机」类误分；真耳机、音频眼镜保留。"""
    t = title or ""
    low = t.lower()
    if not t.strip():
        return False
    if "智能音频眼镜" in t or ("米家" in t and "眼镜" in t):
        return False
    if re.search(
        r"(手机|5G旗舰|折叠屏|全网通|智能手机).{0,140}(512GB|256GB|128GB|1TB|12G|16G|12\+|16\+)",
        t,
        re.I,
    ):
        return True
    if "国家补贴" in t and any(x in t for x in ("游戏手机", "拍照手机", "智能手机", "5G手机")):
        return True
    if any(x in low for x in ("iqoo", "vivo", "oppo")) and "耳机" not in t and any(
        x in t for x in ("游戏手机", "旗舰手机", "全网通", "折叠")
    ):
        return True
    if any(x in t for x in ("蓝牙耳机套装", "耳机套装版", "标配【蓝牙", "送蓝牙耳机", "蓝牙耳机+2年")):
        if any(x in t for x in ("手机", "nova", "Mate", "华为", "小米", "vivo", "OPPO", "5G", "折叠", "旗舰")):
            return True
    if "airpods" in low and "iphone" in low and "手机" in t:
        return False
    return False


def path_is_casual_snack_leaf(path_names: List[str]) -> bool:
    if not path_names:
        return False
    if (path_names[-1] or "").strip() != "休闲零食":
        return False
    chain = ">".join(path_names)
    return "休闲食品" in chain or "零食" in chain


def title_pollutes_casual_snack_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(
        x in t
        for x in (
            "火腿肠",
            "香肠",
            "薯片",
            "坚果",
            "肉干",
            "零食",
            "即食",
            "泡面搭档",
            "玉米肠",
            "热狗肠",
            "辣片",
            "豆干",
            "辣条",
        )
    ):
        return False
    if any(
        x in t
        for x in (
            "早餐杯",
            "燕麦杯",
            "豆浆杯",
            "便携粥杯",
            "保温杯",
            "316不锈钢",
            "304不锈钢",
            "折叠汤勺",
            "牛奶杯",
            "喝酸奶",
            "外带杯",
            "带盖带勺",
        )
    ):
        return True
    return False


def path_is_wok_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "炒锅"


def title_pollutes_wok_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(x in t for x in ("炒锅", "不粘锅", "铁锅", "平底炒锅", "雪平锅", "熟铁锅", "章丘铁锅")):
        return False
    if any(x in t for x in ("电饭煲", "电饭锅", "电压力锅", "电煮锅", "电炖锅", "养生壶", "豆浆机")):
        return True
    return False


def path_is_car_charger_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "车载充电器"


def title_pollutes_car_charger_leaf(title: str) -> bool:
    t = title or ""
    low = t.lower()
    if not t.strip():
        return False
    if any(
        x in t
        for x in (
            "车载充电器",
            "车充",
            "点烟器",
            "汽车充电器",
            "车载快充",
            "车载USB",
            "车充头",
            "一拖三车充",
        )
    ):
        return False
    if "车" in t and any(x in t for x in ("充电", "快充", "USB", "点烟")):
        return False
    if any(x in t for x in ("智能手机", "游戏本", "笔记本电脑", "轻薄本", "ThinkBook", "ThinkPad", "拯救者")):
        return True
    if "笔记本" in t and any(x in t for x in ("固态", "内存", "独显", "酷睿", "锐龙", "英寸")):
        return True
    if "手机" in t and any(x in t for x in ("全网通", "5G", "折叠", "英寸", "骁龙", "天玑", "旗舰")):
        return True
    if any(x in t for x in ("英特尔", "酷睿i5", "酷睿i7", "锐龙R5", "锐龙R7", "组装电脑", "DIY组装", "diy组装", "14600", "14700", "14900")):
        return True
    if "ipad" in low or "平板" in t:
        return True
    return False


def path_is_cat_food_leaf(path_names: List[str]) -> bool:
    if not path_names:
        return False
    if (path_names[-1] or "").strip() != "猫粮":
        return False
    chain = ">".join(path_names)
    return "宠物" in chain or "农宠" in chain or "猫" in chain


def title_pollutes_cat_food_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(x in t for x in ("猫粮", "猫主食", "成猫粮", "幼猫粮", "冻干猫粮", "全价猫")):
        return False
    if any(
        x in t
        for x in (
            "鸡肉肠",
            "火腿肠",
            "午餐肉",
            "即食肠",
            "代餐零食",
            "追剧零食",
            "豆皮肉卷",
            "鸡胸肉肠",
            "休闲零食",
            "解馋",
            "人类零食",
            "收纳箱",
            "收纳盒",
            "百纳箱",
            "整理箱",
            "储物箱",
            "衣服收纳",
            "棉被收纳",
        )
    ):
        return True
    return False


def path_is_mouse_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "鼠标"


def path_is_keyboard_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "键盘"


def title_pollutes_monitor_listing_on_peripheral_leaf(title: str, leaf_name: str) -> bool:
    """键鼠叶子：挡纯显示器；鼠标/键盘叶子互斥（键盘叶里有鼠标名、鼠标叶里纯键盘）。"""
    t = title or ""
    if not t.strip():
        return False
    ln = (leaf_name or "").strip()
    if ln == "鼠标":
        if any(x in t for x in ("鼠标", "鼠標", "无线鼠", "蓝牙鼠", "毒蝰", "蝰蛇", "巴塞利斯", "G502", "GPW")):
            return False
        if "键盘" in t and "鼠标" not in t and "键鼠" not in t:
            return True
    if ln == "键盘":
        if any(x in t for x in ("键盘", "键帽", "机械轴", "青轴", "红轴", "茶轴")):
            return False
        if "鼠标" in t and "键盘" not in t and "键鼠" not in t:
            return True
    if any(x in t for x in ("显示器", "显示屏", "带鱼屏", "电竞屏")):
        if "鼠标" not in t and "键盘" not in t and "键鼠" not in t:
            return True
    return False


def path_is_phone_battery_leaf(path_names: List[str]) -> bool:
    if not path_names:
        return False
    if (path_names[-1] or "").strip() != "手机电池":
        return False
    chain = ">".join(path_names)
    return any(x in chain for x in ("手机配件", "手机通讯", "数码配件", "数码", "智能设备"))


def title_pollutes_phone_battery_leaf(title: str) -> bool:
    t = title or ""
    low = t.lower()
    if not t.strip():
        return False
    bat = any(
        x in t
        for x in (
            "手机电池",
            "电板",
            "电池板",
            "换电池",
            "原装电池",
            "内置电池",
            "电池更换",
            "扩容电池",
            "续航电池",
        )
    )
    if bat and not re.search(r"(?:拍照|游戏|折叠|旗舰).{0,25}手机", t):
        return False
    if re.search(
        r"(?:智能手机|5G手机|拍照手机|游戏手机|折叠|国家补贴).{0,80}手机",
        t,
    ):
        return True
    if re.search(r"(华为|小米|vivo|OPPO|荣耀|一加|iqoo|iPhone).{0,12}手机", t, re.I):
        if "电池" not in t and "电板" not in t:
            return True
    if "手机" in t and any(x in t for x in ("骁龙", "天玑", "全网通", "英寸直屏", "曲面屏", "珠峰屏")):
        if not bat:
            return True
    if "iphone" in low and "电池" not in t and "电板" not in t:
        if any(x in t for x in ("全网通", "国行", "新品", "旗舰")):
            return True
    return False


def path_is_central_ac_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "中央空调"


def title_pollutes_central_ac_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(
        x in t
        for x in (
            "中央空调",
            "多联机",
            "风管机",
            "天花机",
            "一拖多",
            "家用中央空调",
        )
    ):
        return False
    if any(x in t for x in ("鲨鱼裤", "瑜伽裤", "打底裤", "紧身裤", "芭比裤", "空调裤")):
        return True
    if any(x in t for x in ("电热水器", "燃气热水器", "即热热水器", "储水式热水器")) and "中央空调" not in t:
        return True
    if any(x in t for x in ("元气森林", "饮料整箱", "苏打水", "气泡水")):
        return True
    return False


def path_is_fridge_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "冰箱"


def title_pollutes_fridge_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(
        x in t
        for x in (
            "冰箱",
            "冷柜",
            "冰柜",
            "对开门",
            "双开门冰箱",
            "三门冰箱",
            "风冷冰箱",
            "变频冰箱",
        )
    ):
        return False
    if any(x in t for x in ("电热水器", "燃气热水器", "热水器")) and "冰箱" not in t and "冷柜" not in t:
        return True
    if any(x in t for x in ("元气森林", "饮料整箱", "鲨鱼裤", "瑜伽裤")):
        return True
    return False


def path_is_sunscreen_leaf(path_names: List[str]) -> bool:
    return bool(path_names) and (path_names[-1] or "").strip() == "防晒霜"


def title_pollutes_sunscreen_leaf(title: str) -> bool:
    t = title or ""
    low = t.lower()
    if not t.strip():
        return False
    if any(x in t for x in ("防晒", "防晒霜", "防晒乳", "隔离防晒")) or re.search(r"\bSPF\d+", t, re.I) or "pa++" in low:
        return False
    if any(x in t for x in ("火腿肠", "香肠", "双汇", "泡面搭档", "玉米肠", "热狗肠", "肉肠")):
        return True
    return False


def path_is_furniture_chair_leaf(path_names: List[str]) -> bool:
    if not path_names:
        return False
    if (path_names[-1] or "").strip() != "椅子":
        return False
    chain = ">".join(path_names)
    return "家具" in chain


def title_pollutes_furniture_chair_leaf(title: str) -> bool:
    t = title or ""
    if not t.strip():
        return False
    if any(
        x in t
        for x in (
            "椅子",
            "餐椅",
            "办公椅",
            "电脑椅",
            "电竞椅",
            "人体工学椅",
            "靠背椅",
            "折叠椅",
            "实木椅",
            "书椅",
        )
    ):
        return False
    if any(x in t for x in ("浴缸", "台上盆", "水龙头", "面盆龙头", "免安装浴缸", "TOVOO", "一体盆")):
        return True
    if any(x in t for x in ("纱窗", "压条", "压纱窗", "纱窗网", "钩子起钩")):
        return True
    if any(x in t for x in ("筷子筒", "筷笼", "餐具筒", "餐厨具收纳")):
        return True
    if any(x in t for x in ("菜刀", "刀具套装", "大马士革", "砍骨", "切肉片", "厨房全套刀具")):
        return True
    return False


def path_is_laptop_product_leaf(path_names: List[str]) -> bool:
    if not path_names:
        return False
    last = (path_names[-1] or "").strip()
    if last != "笔记本电脑":
        return False
    if len(path_names) < 2:
        return False
    return "笔记本" in (path_names[-2] or "")


def title_pollutes_laptop_product_leaf(title: str) -> bool:
    t = title or ""
    low = t.lower()
    if not t.strip():
        return False
    strong = any(
        x in t or x in low
        for x in (
            "游戏本",
            "轻薄本",
            "商务本",
            "手提电脑",
            "超极本",
            "MacBook",
            "macbook",
            "MateBook",
            "ThinkBook",
            "ThinkPad",
            "thinkpad",
            "拯救者",
            "灵越",
            "无畏",
            "天选",
        )
    )
    if "笔记本" in t and any(x in t for x in ("酷睿", "锐龙", "Ultra", "i5-", "i7-", "R5-", "R7-")):
        strong = True
    if any(x in t for x in ("联想", "惠普", "华硕", "戴尔", "宏碁", "神舟", "机械革命")) and (
        "笔记本" in t or "Book" in t or "book" in low
    ):
        strong = True
    if re.search(r"\d+\s*(?:GB|G|TB)\s*内存|\d+\s*(?:GB|G)\s*固态|1TB固态|512G固态", t, re.I):
        strong = True
    if "英寸" in t and any(x in t for x in ("屏", "2.5K", "2.8K", "120Hz", "144Hz", "165Hz", "240Hz")):
        strong = True
    if strong:
        return False
    if any(x in t for x in ("台式电脑", "电脑主机", "组装电脑", "DIY组装", "diy组装", "台式机", "整机全套")):
        return True
    if "鼠标" in t or "键盘" in t or "键鼠" in t:
        return True
    return False


# ---------- 统一判定 ----------


def should_drop_row_for_keyword(keyword: str, title: str) -> bool:
    q = _q(keyword)
    t = title or ""
    if not q:
        return False

    if query_wants_handset(q) and title_looks_handset_accessory_only(t):
        return True
    if query_wants_digital_apple(q) and title_looks_fresh_produce_apple(t):
        return True
    if query_wants_fresh_fruit(q) and title_looks_digital_gadget(t):
        return True
    if query_wants_tablet(q) and title_looks_tablet_accessory_only(t):
        return True
    if query_wants_laptop(q) and title_looks_laptop_accessory_only(t):
        return True
    if query_wants_earphone(q) and title_looks_earphone_accessory_only(t):
        return True
    if query_wants_watch(q) and title_looks_watch_accessory_only(t):
        return True
    if query_suggests_phone_line(q) and title_looks_handset_accessory_only(t):
        return True
    return False


def filter_product_rows(keyword: str, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """对已与 keyword 粗匹配的商品行做精化过滤。"""
    if not is_enabled() or not rows:
        return rows
    kw = _q(keyword)
    if len(kw) < 1:
        return rows
    out: List[Dict[str, Any]] = []
    for r in rows:
        title = r.get("title") or ""
        if should_drop_row_for_keyword(kw, title):
            continue
        out.append(r)
    return out

