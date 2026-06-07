"""
商品分类：大规模关键词优先 + 可选 bert-base-chinese 向量召回 + 可选本地微调 BERT 权重。

- 设置 HF_ENDPOINT（默认 https://hf-mirror.com）后再加载 HuggingFace 模型。
- 未安装 torch/transformers 时自动跳过向量/BERT 推理，仅关键词。
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_MODEL_DIR = _PROJECT_ROOT / "models" / "category_classifier"
_LOCK = threading.Lock()
_INSTANCE: Optional["ProductBERTClassifier"] = None
_CLASSIFIER_LOAD_FAILED = False
_KEYWORD_INDEX: Optional[Dict[str, Tuple[str, str, str]]] = None
_EMB_LOCK = threading.Lock()
_EMB_INSTANCE: Optional["_ChineseBERTEmbedder"] = None
_EMBEDDER_LOAD_FAILED = False

# ----- 文档用：与业务对齐的三级体系概要（实际匹配以 DB categories 为准）-----
DEFAULT_CATEGORIES: Dict[str, Any] = {
    "手机数码": {
        "手机": ["华为", "苹果", "小米", "OPPO", "vivo", "三星", "荣耀", "一加", "其他"],
        "手机配件": ["壳", "膜", "充电器", "数据线", "耳机", "移动电源", "支架", "其他"],
        "数码配件": [],
    },
    "电脑办公": {
        "笔记本": ["游戏本", "轻薄本", "商务本", "平板"],
        "电脑配件": ["鼠标", "键盘", "显示器", "硬盘", "内存", "显卡", "主板", "CPU", "机箱", "电源", "散热器", "其他"],
        "办公设备": [],
        "文具": [],
    },
    "家用电器": {
        "大家电": ["空调", "冰箱", "洗衣机", "电视", "热水器", "油烟机", "燃气灶", "消毒柜"],
        "生活电器": [],
        "厨房电器": [],
        "个护健康": [],
    },
    "服饰鞋包": {"女装": [], "男装": [], "鞋靴": [], "箱包": [], "配饰": []},
    "美妆护肤": {"面部护肤": [], "彩妆": [], "身体护理": [], "美容工具": []},
    "食品饮料": {"休闲食品": [], "饮料": [], "粮油调味": [], "生鲜": []},
    "家居日用": {"家纺": [], "家具": [], "灯具": [], "日用百货": []},
    "运动户外": {"运动服饰": [], "运动鞋包": [], "健身器材": [], "户外装备": []},
    "母婴用品": {"奶粉": [], "尿裤": [], "洗护": [], "玩具": [], "童装": []},
    "汽车用品": {"车载电器": [], "汽车装饰": [], "汽车配件": [], "养护用品": []},
}


def _taxonomy_keyword_rows() -> List[Tuple[str, str, str, Tuple[str, ...]]]:
    """(一级, 二级, 三级叶子名, 关键词元组) — 累计 200+ 关键词触发点。"""
    rows: List[Tuple[str, str, str, Tuple[str, ...]]] = []

    def R(l1: str, l2: str, l3: str, *kws: str) -> None:
        rows.append((l1, l2, l3, kws))

    # 手机数码
    R("手机数码", "手机", "智能手机", "手机", "智能手机", "5g手机", "4g手机", "双卡", "全网通")
    R("手机数码", "手机", "华为", "华为", "huawei", "mate", "nova", "p60", "p70", "畅享")
    R("手机数码", "手机", "苹果", "iphone", "苹果", "apple", "ipad", "airpods")
    R("手机数码", "手机", "小米", "小米", "xiaomi", "红米", "redmi", "mi ")
    R("手机数码", "手机", "OPPO", "oppo", "reno", "find x")
    R("手机数码", "手机", "vivo", "vivo", "iqoo", "x100")
    R("手机数码", "手机", "三星", "三星", "samsung", "galaxy")
    R("手机数码", "手机", "荣耀", "荣耀", "honor", "magic")
    R("手机数码", "手机", "一加", "一加", "oneplus")
    R("手机数码", "手机配件", "保护壳", "手机壳", "保护壳", "硅胶壳", "透明壳")
    R("手机数码", "手机配件", "贴膜", "钢化膜", "水凝膜", "贴膜", "手机膜")
    R("手机数码", "手机配件", "充电器", "充电器", "充电头", "快充", "pd快充", "氮化镓")
    R("手机数码", "手机配件", "数据线", "数据线", "type-c", "typec", "lightning线")
    R("手机数码", "手机配件", "耳机", "蓝牙耳机", "无线耳机", "降噪耳机", "airpods pro")
    R("手机数码", "手机配件", "移动电源", "充电宝", "移动电源", "mah")
    R("手机数码", "手机配件", "支架", "手机支架", "车载支架", "懒人支架")
    R("手机数码", "数码配件", "存储卡", "tf卡", "sd卡", "读卡器", "u盘", "固态u盘")
    R("手机数码", "数码配件", "三脚架", "自拍杆", "云台", "稳定器")
    # 电脑办公
    R("电脑办公", "笔记本", "游戏本", "游戏本", "rtx", "独显", "机械革命", "拯救者")
    R("电脑办公", "笔记本", "轻薄本", "轻薄本", "超极本", "ultrabook", "macbook", "surface")
    R("电脑办公", "笔记本", "商务本", "商务本", "昭阳", "thinkpad", "latitude")
    R("电脑办公", "笔记本", "平板", "平板电脑", "平板", "ipad", "matepad")
    R("电脑办公", "电脑配件", "鼠标", "鼠标", "无线鼠标", "游戏鼠标", "罗技")
    R("电脑办公", "电脑配件", "游戏手柄", "游戏手柄", "xbox手柄", "ps5手柄", "switch手柄", "蓝牙手柄", "无线手柄", "有线手柄", "摇杆", "手柄")
    R("电脑办公", "电脑配件", "键盘", "键盘", "机械键盘", "青轴", "茶轴")
    R("电脑办公", "电脑配件", "显示器", "显示器", "2k显示器", "4k显示器", "电竞屏", "带鱼屏")
    R("电脑办公", "电脑配件", "硬盘", "固态硬盘", "ssd", "nvme", "机械硬盘", "移动硬盘")
    R("电脑办公", "电脑配件", "内存", "内存条", "ddr4", "ddr5", "台式机内存")
    R("电脑办公", "电脑配件", "显卡", "显卡", "rtx ", "gtx", "amd显卡")
    R("电脑办公", "电脑配件", "主板", "主板", "b550", "z790", "am5")
    R("电脑办公", "电脑配件", "CPU", "处理器", "cpu", "酷睿", "锐龙", "英特尔", "amd")
    R("电脑办公", "电脑配件", "机箱", "机箱", "中塔", "itx机箱")
    R("电脑办公", "电脑配件", "电源", "电源", "金牌电源", "全模组")
    R("电脑办公", "电脑配件", "散热器", "散热器", "水冷", "风冷", "cpu散热")
    R("电脑办公", "办公设备", "打印机", "打印机", "喷墨", "激光打印机", "硒鼓")
    R("电脑办公", "办公设备", "投影仪", "投影仪", "家用投影")
    R("电脑办公", "文具", "中性笔", "签字笔", "文具", "笔记本")
    # 家电
    R("家用电器", "大家电", "空调", "空调", "变频", "挂机", "柜机", "新风")
    R("家用电器", "大家电", "冰箱", "冰箱", "双开门", "风冷", "法式")
    R("家用电器", "大家电", "洗衣机", "洗衣机", "滚筒", "波轮", "洗烘一体")
    R("家用电器", "大家电", "电视", "电视机", "oled", "qled", "75寸", "85寸")
    R("家用电器", "大家电", "热水器", "热水器", "电热水器", "燃气热水器")
    R("家用电器", "大家电", "油烟机", "油烟机", "侧吸", "顶吸")
    R("家用电器", "厨房电器", "电饭煲", "电饭煲", "压力锅", "空气炸锅", "电磁炉")
    R("家用电器", "生活电器", "吸尘器", "吸尘器", "扫地机器人", "洗地机")
    R("家用电器", "个护健康", "剃须刀", "电动剃须刀", "理发器", "电吹风", "吹风机")
    # 服饰鞋包
    R("服饰鞋包", "女装", "连衣裙", "连衣裙", "半身裙", "女士外套", "羽绒服女")
    R("服饰鞋包", "男装", "夹克", "夹克男", "男士外套", "牛仔裤男", "西裤")
    R("服饰鞋包", "鞋靴", "运动鞋", "耐克鞋", "nike", "阿迪达斯", "adidas", "跑步鞋", "篮球鞋")
    R("服饰鞋包", "鞋靴", "休闲鞋", "板鞋帆布鞋")
    R("服饰鞋包", "箱包", "双肩包", "背包", "拉杆箱", "行李箱")
    R("服饰鞋包", "配饰", "腰带", "帽子", "围巾", "太阳镜")
    # 美妆
    R("美妆护肤", "面部护肤", "面膜", "面膜", "补水面膜", "泥膜")
    R("美妆护肤", "面部护肤", "精华", "精华液", "面霜", "乳液", "化妆水", "爽肤水")
    R("美妆护肤", "彩妆", "口红", "唇膏", "粉底液", "眼影", "睫毛膏")
    R("美妆护肤", "身体护理", "沐浴露", "身体乳", "护手霜")
    R("美妆护肤", "美容工具", "化妆刷", "美容仪")
    # 食品
    R("食品饮料", "休闲食品", "零食", "薯片", "饼干", "坚果", "肉干")
    R("食品饮料", "饮料", "牛奶", "酸奶", "奶茶", "果汁", "矿泉水")
    R("食品饮料", "粮油调味", "大米", "食用油", "酱油", "火锅底料")
    R("食品饮料", "生鲜", "水果", "蔬菜", "海鲜", "牛排")
    # 家居
    R("家居日用", "家纺", "四件套", "床上四件套", "被子", "枕头", "床单")
    R("家居日用", "家具", "书桌", "办公椅", "衣柜", "沙发")
    R("家居日用", "灯具", "台灯", "吸顶灯", "落地灯")
    R("家居日用", "日用百货", "收纳", "垃圾桶", "衣架")
    # 运动户外
    R("运动户外", "运动服饰", "瑜伽服", "运动裤", "速干衣")
    R("运动户外", "运动鞋包", "跑鞋", "登山鞋")
    R("运动户外", "健身器材", "哑铃", "跑步机", "椭圆机", "壶铃")
    R("运动户外", "户外装备", "帐篷", "睡袋", "登山杖")
    # 母婴
    R("母婴用品", "奶粉", "婴幼儿奶粉", "一段奶粉", "二段奶粉")
    R("母婴用品", "尿裤", "纸尿裤", "拉拉裤", "尿不湿")
    R("母婴用品", "洗护", "婴儿沐浴露", "宝宝霜")
    R("母婴用品", "玩具", "积木", "拼图", "毛绒玩具")
    R("母婴用品", "童装", "童装", "婴儿服")
    # 汽车
    R("汽车用品", "车载电器", "行车记录仪", "车载充电器", "车载吸尘器")
    R("汽车用品", "汽车装饰", "脚垫", "座套", "贴膜")
    R("汽车用品", "汽车配件", "雨刮器", "机油", "滤芯")
    R("汽车用品", "养护用品", "玻璃水", "车蜡", "洗车液")
    return rows


def _build_keyword_index() -> Dict[str, Tuple[str, str, str]]:
    global _KEYWORD_INDEX
    if _KEYWORD_INDEX is not None:
        return _KEYWORD_INDEX
    idx: Dict[str, Tuple[str, str, str]] = {}
    for l1, l2, l3, kws in _taxonomy_keyword_rows():
        for kw in kws:
            k = kw.strip().lower()
            if len(k) < 2:
                continue
            if k not in idx:
                idx[k] = (l1, l2, l3)
    # 从 DEFAULT_CATEGORIES 再扫一遍名称
    for l1, subs in DEFAULT_CATEGORIES.items():
        if not isinstance(subs, dict):
            continue
        for l2, l3s in subs.items():
            if isinstance(l3s, list):
                for l3 in l3s:
                    if not l3:
                        continue
                    k = l3.strip().lower()
                    if len(k) >= 2 and k not in idx:
                        idx[k] = (l1, l2, l3)
    _KEYWORD_INDEX = idx
    logger.info("bert_classifier: keyword index size=%s", len(idx))
    return idx


_GAMING_TITLE_MARKERS = ("游戏手柄", "手柄", "摇杆", "游戏机", "电竞", "任天堂", "索尼")
_LAW_PATH_MARKERS = ("法律", "法学", "图书", "司法", "法考", "教辅", "政法")


def _title_strong_gaming(title: str) -> bool:
    t = title or ""
    tl = t.lower()
    if any(m in t for m in _GAMING_TITLE_MARKERS):
        return True
    return any(x in tl for x in ("xbox", "ps5", "switch", "steam", "controller", "gamepad"))


def _title_strong_law(title: str) -> bool:
    return any(m in (title or "") for m in ("法律", "法学", "律师", "法硕", "法考", "民法", "刑法", "宪法"))


def _path_lawish(path: str) -> bool:
    p = path or ""
    return any(m in p for m in _LAW_PATH_MARKERS)


def _path_gaming_gear(path: str) -> bool:
    p = path or ""
    return any(m in p for m in ("游戏", "手柄", "电竞", "游戏机"))


def _filter_keyword_domain_rows(title: str, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not rows:
        return rows
    g, law = _title_strong_gaming(title), _title_strong_law(title)
    if g and not law:
        kept = [x for x in rows if not _path_lawish(x.get("path") or "")]
        return kept if kept else rows
    if law and not g:
        kept = [x for x in rows if not _path_gaming_gear(x.get("path") or "")]
        return kept if kept else rows
    return rows


class BERTClassifier:
    """
    关键词优先；关键词弱匹配时再尝试 bert-base-chinese 向量与类目文本相似度。
    注意：与库内微调分类器 ProductBERTClassifier 不同，本类为零样本语义兜底。
    """

    def __init__(self, keyword_confidence: float = 0.72) -> None:
        self.keyword_confidence = keyword_confidence
        _build_keyword_index()

    def predict(self, title: str, description: str = "") -> Optional[Dict[str, Any]]:
        top = self.predict_topk(title, description, k=1)
        return top[0] if top else None

    def predict_topk(self, title: str, description: str = "", k: int = 3) -> List[Dict[str, Any]]:
        from services.categorization_service import match_leaf_by_path_hints

        _max = int((os.environ.get("EPC_CLASSIFY_TITLE_MAX_CHARS") or "4096").strip())
        if _max < 256:
            _max = 4096
        t0 = (title or "")[:_max]
        rest = max(0, _max - len(t0))
        d0 = ((description or "").strip()[:rest]) if rest else ""
        combo = f"{t0} {d0}".strip().lower()
        if not combo:
            return []

        index = _build_keyword_index()
        hits: List[Tuple[str, float]] = []
        # 长词优先，减少误触
        for kw in sorted(index.keys(), key=len, reverse=True):
            if kw in combo:
                hits.append((kw, 0.55 + min(0.35, len(kw) * 0.02)))
        out_map: Dict[int, float] = {}
        paths: Dict[int, str] = {}
        for match_kw, sc in hits[:60]:
            l1, l2, l3 = index[match_kw]
            cid, path, csc = match_leaf_by_path_hints(l1, l2, l3)
            if cid is None:
                continue
            fused = min(0.97, (sc + csc) / 2)
            if cid not in out_map or fused > out_map[cid]:
                out_map[cid] = fused
                paths[cid] = path or ""

        ranked = sorted(out_map.items(), key=lambda x: -x[1])[:k]
        result = [{"id": cid, "score": round(s, 4), "path": paths.get(cid, "")} for cid, s in ranked]
        if result and result[0]["score"] >= self.keyword_confidence:
            return _filter_keyword_domain_rows(t0, result)

        emb = _embedding_topk(t0, d0, k=k)
        emb = _filter_keyword_domain_rows(t0, emb)
        if not emb:
            return _filter_keyword_domain_rows(t0, result)
        # 合并向量结果：若无高质量关键词，以向量为主
        if not result or result[0]["score"] < self.keyword_confidence:
            return emb
        merged: Dict[int, Dict[str, Any]] = {x["id"]: x for x in result}
        for x in emb:
            if x["id"] not in merged or x["score"] > merged[x["id"]]["score"]:
                merged[x["id"]] = x
        return _filter_keyword_domain_rows(
            t0,
            sorted(merged.values(), key=lambda z: -z["score"])[:k],
        )


def classify_product(title: str, description: str = "", platform: str = "") -> List[Dict[str, Any]]:
    """对外统一：返回 Top3 分类建议（与 categorization_service 行结构一致）。"""
    _ = platform  # 预留平台加权
    return BERTClassifier().predict_topk(title or "", description or "", k=3)


def classify_products_batch(
    items: List[Tuple[str, str]],
    *,
    platform: str = "",
) -> List[List[Dict[str, Any]]]:
    """items: [(title, description), ...]"""
    clf = BERTClassifier()
    return [clf.predict_topk(t, d, k=3) for t, d in items]


def _embedding_topk(title: str, description: str, k: int) -> List[Dict[str, Any]]:
    try:
        embedder = _get_embedder()
        if embedder is None:
            return []
        return embedder.topk(title, description, k=k)
    except Exception as exc:
        logger.warning("bert embedding fallback failed: %s", exc)
        return []


class _ChineseBERTEmbedder:
    """bert-base-chinese CLS/mean 池化 + 与三级类目文本余弦相似度。"""

    def __init__(self) -> None:
        os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
        import torch
        from transformers import AutoModel, AutoTokenizer

        self._torch = torch
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = torch.device(dev)
        logger.info("Loading bert-base-chinese for embedding fallback on %s …", dev)
        self.tokenizer = AutoTokenizer.from_pretrained("bert-base-chinese")
        self.model = AutoModel.from_pretrained("bert-base-chinese")
        self.model.to(self.device)
        self.model.eval()
        self._cat_matrix = None
        self._cat_ids: List[int] = []
        self._cat_paths: List[str] = []

    def _encode_texts(self, texts: List[str]):
        torch = self._torch
        to = self.tokenizer(
            texts,
            padding=True,
            truncation=True,
            max_length=96,
            return_tensors="pt",
        )
        to = {a: b.to(self.device) for a, b in to.items()}
        with torch.no_grad():
            out = self.model(**to).last_hidden_state
        mask = to["attention_mask"].unsqueeze(-1)
        summed = (out * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6)
        return torch.nn.functional.normalize(summed, dim=-1)

    def _ensure_categories(self) -> None:
        if self._cat_matrix is not None:
            return
        from services.categorization_service import _load_category_maps, _path_label

        rows, by_id, _ = _load_category_maps()
        texts: List[str] = []
        ids: List[int] = []
        pths: List[str] = []
        for cat in rows:
            if int(cat.level) != 3:
                continue
            path = _path_label(cat.id, by_id)
            kw = (getattr(cat, "keywords", None) or "").replace("\n", " ")
            blob = f"{path} {kw}"[:512]
            texts.append(blob)
            ids.append(int(cat.id))
            pths.append(path)
        if not texts:
            self._cat_matrix = self._torch.zeros(1, 768, device=self.device)
            self._cat_ids = []
            self._cat_paths = []
            return
        emb = self._encode_texts(texts)
        self._cat_matrix = emb
        self._cat_ids = ids
        self._cat_paths = pths

    def topk(self, title: str, description: str, k: int) -> List[Dict[str, Any]]:
        self._ensure_categories()
        if not self._cat_ids:
            return []
        qtext = f"{title or ''} {description or ''}".strip() or title or "商品"
        q = self._encode_texts([qtext])
        sims = (q @ self._cat_matrix.T).squeeze(0)
        k_eff = min(k, sims.shape[0])
        top = self._torch.topk(sims, k=k_eff)
        out: List[Dict[str, Any]] = []
        for score, idx in zip(top.values.tolist(), top.indices.tolist()):
            cid = self._cat_ids[int(idx)]
            out.append(
                {
                    "id": cid,
                    "score": min(0.96, round(float(score), 4)),
                    "path": self._cat_paths[int(idx)],
                }
            )
        return out


def _get_embedder() -> Optional[_ChineseBERTEmbedder]:
    global _EMB_INSTANCE, _EMBEDDER_LOAD_FAILED
    with _EMB_LOCK:
        if _EMBEDDER_LOAD_FAILED:
            return None
        if _EMB_INSTANCE is not None:
            return _EMB_INSTANCE
        if (os.getenv("EPC_USE_BERT_EMBED_FALLBACK") or "0").strip().lower() not in (
            "1",
            "true",
            "yes",
            "on",
        ):
            return None
        try:
            _EMB_INSTANCE = _ChineseBERTEmbedder()
            return _EMB_INSTANCE
        except Exception as exc:
            logger.warning("Chinese BERT embedder unavailable (install torch+transformers): %s", exc)
            _EMBEDDER_LOAD_FAILED = True
            return None


# ----- 以下为「本地微调」BERT 分类器（models/category_classifier）-----


def _env_model_dir() -> Path:
    raw = os.getenv("BERT_CATEGORY_MODEL_DIR", "").strip()
    return Path(raw) if raw else _DEFAULT_MODEL_DIR


def model_files_ready(model_dir: Path) -> bool:
    if not model_dir.is_dir():
        return False
    if not (model_dir / "config.json").is_file():
        return False
    return any(
        (model_dir / name).is_file()
        for name in (
            "model.safetensors",
            "pytorch_model.bin",
        )
    )


def bert_category_enabled() -> bool:
    v = (os.getenv("EPC_USE_BERT_CATEGORY") or "auto").strip().lower()
    if v in ("0", "false", "no", "off"):
        return False
    if v in ("1", "true", "yes", "on"):
        return True
    return model_files_ready(_env_model_dir())


def _config_id_to_category_id(cfg: Any, class_index: int) -> int:
    m = getattr(cfg, "id2label", None) or {}
    if class_index in m:
        return int(m[class_index])
    if str(class_index) in m:
        return int(m[str(class_index)])
    raise KeyError(f"id2label missing index {class_index}")


class ProductBERTClassifier:
    """加载已微调模型，对标题预测 Top-K 叶子分类（数据库 categories.id）。"""

    def __init__(self, model_dir: Path):
        self.model_dir = Path(model_dir)
        self._tokenizer = None
        self._model = None
        self._torch = None
        self._device = None

    def _ensure_torch(self):
        if self._torch is not None:
            return
        import torch

        self._torch = torch
        self._device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def load(self) -> None:
        if self._model is not None:
            return
        os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
        self._ensure_torch()
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        torch = self._torch
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_dir, local_files_only=True)
        self._model = AutoModelForSequenceClassification.from_pretrained(
            self.model_dir,
            local_files_only=True,
        )
        self._model.to(self._device)
        self._model.eval()

    def predict_topk(self, title: str, k: int = 3) -> List[Dict[str, Any]]:
        if not title or not str(title).strip():
            return []
        self.load()
        torch = self._torch
        assert self._tokenizer is not None and self._model is not None

        inputs = self._tokenizer(
            str(title).strip(),
            return_tensors="pt",
            truncation=True,
            max_length=128,
        )
        inputs = {key: val.to(self._device) for key, val in inputs.items()}

        with torch.no_grad():
            outputs = self._model(**inputs)
            logits = outputs.logits[0]
            probs = torch.softmax(logits, dim=-1)
            k_eff = min(k, probs.shape[-1])
            top = torch.topk(probs, k=k_eff)

        from models.orm_models import Category

        rows, by_id, _ = _load_maps()
        if not rows:
            return []

        out: List[Dict[str, Any]] = []
        for score, idx in zip(top.values.tolist(), top.indices.tolist()):
            try:
                cid = _config_id_to_category_id(self._model.config, int(idx))
            except (KeyError, ValueError, TypeError) as exc:
                logger.warning("BERT id2label mapping failed idx=%s: %s", idx, exc)
                continue
            if not Category.query.get(cid):
                continue
            path = _path_label(cid, by_id)
            out.append(
                {
                    "id": cid,
                    "score": min(0.99, round(float(score), 4)),
                    "path": path,
                }
            )
        return out


def _load_maps():
    from services.categorization_service import _load_category_maps

    return _load_category_maps()


def _path_label(category_id: int, by_id: dict[int, Any]) -> str:
    from services.categorization_service import _path_label as pl

    return pl(category_id, by_id)


def get_bert_classifier() -> Optional[ProductBERTClassifier]:
    global _INSTANCE, _CLASSIFIER_LOAD_FAILED

    if not bert_category_enabled():
        return None

    with _LOCK:
        if _CLASSIFIER_LOAD_FAILED:
            return None
        if _INSTANCE is not None:
            return _INSTANCE
        model_dir = _env_model_dir()
        force = (os.getenv("EPC_USE_BERT_CATEGORY") or "").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        if not force and not model_files_ready(model_dir):
            logger.info("BERT category model not found under %s", model_dir)
            return None
        try:
            clf = ProductBERTClassifier(model_dir)
            clf.load()
            _INSTANCE = clf
            return _INSTANCE
        except Exception as exc:
            logger.warning("BERT classifier load failed: %s", exc)
            _CLASSIFIER_LOAD_FAILED = True
            return None


def reset_classifier_for_tests():
    global _INSTANCE, _EMB_INSTANCE, _KEYWORD_INDEX, _CLASSIFIER_LOAD_FAILED, _EMBEDDER_LOAD_FAILED
    _INSTANCE = None
    _EMB_INSTANCE = None
    _KEYWORD_INDEX = None
    _CLASSIFIER_LOAD_FAILED = False
    _EMBEDDER_LOAD_FAILED = False
