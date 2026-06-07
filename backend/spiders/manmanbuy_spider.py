"""慢慢买历史价格采集（浏览器 + 图表 OCR，可选环境变量见配置说明）。"""
import os
import re
import json
import base64
import socket
import time
import statistics
import logging
import tempfile
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional, Tuple, Any
from difflib import SequenceMatcher
from urllib.parse import urljoin

logger = logging.getLogger(__name__)

# 入库/展示前至少需要的最少价格点
# 允许先返回少量价格点，后续轮询再补全
_MIN_PRICE_POINTS_STRICT = 1
_MIN_PRICE_POINTS_OK = 1
# 匹配度过低时直接拦截，避免把明显无关推荐商品（如把万元 ThinkPad 错配到
# 10 元小商品）当作目标商品历史价。0.30 在 SequenceMatcher 上对常见电子产品
# 标题是「品牌一致 + 半数关键词共享」的下界；低于此阈值时即便 sanity 通过，
# 也几乎可以确定不是同款商品。
_MIN_MATCH_SCORE_ACCEPT = float(
    (os.environ.get("MANMANBUY_MIN_MATCH_SCORE") or "0.30").strip() or "0.30",
)
# 与 ORM price_history_external.price DECIMAL(10,2) 一致；排除误把毫秒时间轴当初价格（如 1778368741479）
_MAX_CHART_PRICE_CNY = 99_999_999
_TIMESTAMP_LIKE_MIN = 1_000_000_000  # >= 约 10 亿元或 Unix 秒级以上，均非正常单品成交价
# 慢慢买走势图纵轴误识别、截距等常出现个位数「假价格」
_MIN_MANMANBUY_YUAN = float(
    (os.environ.get("MANMANBUY_MIN_PRICE_YUAN") or "8").strip() or "8",
)
# 慢慢买走势图合理日期窗：避免 HTML/时间戳误解析出 2094 年等
_MMB_DATE_PAST_MAX_DAYS = 5 * 365
_MMB_DATE_FUTURE_MAX_DAYS = 14


def _is_plausible_mmb_date(ds: str) -> bool:
    """横轴日期应在「近几年」内，略可超前几天（站点时区）。"""
    try:
        d = datetime.strptime(str(ds).strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return False
    today = date.today()
    if d > today + timedelta(days=_MMB_DATE_FUTURE_MAX_DAYS):
        return False
    if d < today - timedelta(days=_MMB_DATE_PAST_MAX_DAYS):
        return False
    return True


def _parse_detail_price_updated_at(body: str, html: str = "") -> Optional[date]:
    """
    商品主图右侧「时间」——该爆料商品价格的最后更新时间，用作走势横轴年份锚点。
    常见：时间：2025-08-13 19:44
    """
    blob = f"{body or ''}\n{html or ''}"
    patterns = [
        re.compile(
            r"(?:爆料\s*)?时间\s*[：:\s]+\s*(\d{4})[-/](\d{1,2})[-/](\d{1,2})"
            r"(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?",
            re.I,
        ),
        re.compile(
            r"更新(?:时)?间\s*[：:\s]+\s*(\d{4})[-/](\d{1,2})[-/](\d{1,2})",
            re.I,
        ),
    ]
    for pat in patterns:
        m = pat.search(blob)
        if not m:
            continue
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if _is_plausible_mmb_date(d.isoformat()):
            return d
    return None


def _safe_date(y: int, month: int, day: int) -> Optional[date]:
    try:
        return date(y, month, day)
    except ValueError:
        return None


def _snap_dates_to_price_update_anchor(
    items: List[Dict],
    anchor: Optional[date],
) -> List[Dict]:
    """
    在详情页「时间」锚点附近校准日期：
    - 若解析结果已是完整公历且落在合理窗口内，**保留原日期**（避免把图中晚于锚点的合法月份压成去年）。
    - 否则用 (月,日) 与 anchor 年/前年拼接，纠正仅有 MM-DD 时的年份偏差。
    """
    if not anchor or not items:
        return items
    out: List[Dict] = []
    seen: set = set()
    today = date.today()
    lo = anchor - timedelta(days=370)
    hi = max(anchor + timedelta(days=200), today + timedelta(days=7))
    for it in items:
        praw = it.get("price")
        d_raw = it.get("date")
        if praw is None or not d_raw:
            continue
        try:
            d0 = datetime.strptime(str(d_raw)[:10], "%Y-%m-%d").date()
            fp = float(praw)
        except (ValueError, TypeError):
            continue
        if not _is_plausible_chart_price(fp):
            continue

        if lo <= d0 <= hi and _is_plausible_mmb_date(d0.isoformat()):
            cand = d0
        else:
            m, dday = d0.month, d0.day
            cand = _safe_date(anchor.year, m, dday)
            if cand is not None and cand > anchor + timedelta(days=2):
                cand = _safe_date(anchor.year - 1, m, dday)
            if cand is None or cand > hi:
                continue
        if cand < lo:
            continue
        if not _is_plausible_mmb_date(cand.isoformat()):
            continue
        key = (cand.isoformat(), round(fp, 4))
        if key in seen:
            continue
        seen.add(key)
        out.append({"date": cand.isoformat(), "price": fp})
    out.sort(key=lambda x: x["date"])
    return out


def _is_plausible_chart_price(x: Any) -> bool:
    """拒绝将 ECharts 横轴毫秒时间戳等误当作人民币价格。"""
    if x is None:
        return False
    try:
        v = float(x)
    except (TypeError, ValueError):
        return False
    if v <= 0 or v > _MAX_CHART_PRICE_CNY:
        return False
    if v >= _TIMESTAMP_LIKE_MIN:
        return False
    if v < _MIN_MANMANBUY_YUAN:
        return False
    return True


def _chart_points_sanity_check(
    items: List[Dict],
    ref_price: Optional[float],
    *,
    min_points: int = 3,
    band_lo_ratio: float = 0.3,
    band_hi_ratio: float = 3.0,
) -> List[Dict]:
    """
    在做完所有解析、合并、日期对齐之后的最后一道闸：
    - 点数 < min_points：判定数据不够支撑趋势，整组丢弃
    - 中位价偏离参考价 [band_lo_ratio, band_hi_ratio] 区间：判定整组 OCR 系统性错读
      （如把 Y 轴刻度数字当价格、把毫秒时间戳当价格等），整组丢弃
    返回原列表或空列表，不做"挑挑捡捡"——避免给前端留下半残的曲线。
    """
    if not items:
        return []
    try:
        rp = float(ref_price) if ref_price is not None else 0.0
    except (TypeError, ValueError):
        rp = 0.0
    if rp <= 0:
        return items
    prices: List[float] = []
    for it in items:
        try:
            prices.append(float(it.get("price")))
        except (TypeError, ValueError):
            continue
    if len(prices) < min_points:
        logger.info(
            "[manmanbuy] sanity 检查：仅 %s 个点 (<%s)，整组丢弃",
            len(prices), min_points,
        )
        return []
    med = statistics.median(prices)
    if med < rp * band_lo_ratio or med > rp * band_hi_ratio:
        logger.info(
            "[manmanbuy] sanity 检查：中位价 %.2f 偏离参考 %.2f 区间 [%.2f, %.2f]，整组丢弃",
            med, rp, rp * band_lo_ratio, rp * band_hi_ratio,
        )
        return []
    return items


def _filter_points_by_reference_price(items: List[Dict], ref_price: Optional[float]) -> List[Dict]:
    """
    基于候选商品当前价做异常值过滤，抑制 OCR 将纵轴刻度识别为价格点（如 2w）。
    """
    if not items:
        return []
    try:
        rp = float(ref_price) if ref_price is not None else 0.0
    except (TypeError, ValueError):
        rp = 0.0
    # 点数较少时不做强过滤，优先保证可视化可落地
    if rp <= 0 or len(items) <= 3:
        return items
    # 放宽参考价过滤范围：仅过滤极端离谱点
    lo = max(_MIN_MANMANBUY_YUAN, rp * 0.03)
    hi = max(rp * 20.0, rp + 30000.0)
    out: List[Dict] = []
    for it in items:
        p = it.get("price")
        try:
            fp = float(p)
        except (TypeError, ValueError):
            continue
        if lo <= fp <= hi:
            out.append(it)
    if out and len(out) < len(items):
        logger.info(
            "[manmanbuy] 参考价过滤异常点: %s -> %s (ref=%.2f, range=[%.2f, %.2f])",
            len(items),
            len(out),
            rp,
            lo,
            hi,
        )
        return out
    return items


def _allocate_local_cdp_port(preferred: Optional[int]) -> int:
    """绑定 0 由系统分配空闲端口，避免误用 DrissionPage 默认/全局 9222。"""
    if preferred is not None:
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])

def _configure_tesseract_executable() -> bool:
    """设置 pytesseract 调用的 tesseract.exe；返回是否找到可执行文件。"""
    try:
        import pytesseract
        from PIL import Image  # noqa: F401
    except ImportError:
        return False
    cmd = (os.environ.get("TESSERACT_CMD") or "").strip().strip('"')
    candidates = []
    if cmd:
        candidates.append(cmd)
    candidates.extend(
        [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ]
    )
    for p in candidates:
        if p and os.path.isfile(p):
            pytesseract.pytesseract.tesseract_cmd = p
            return True
    try:
        import shutil

        w = shutil.which("tesseract")
        if w:
            pytesseract.pytesseract.tesseract_cmd = w
            return True
    except Exception:
        pass
    return False


class ManmanbuySpider:
    """慢慢买历史价格爬虫"""

    # 主站入口（与常见浏览器书签一致）；失败时再试 home 子域
    HOME_URL = "https://www.manmanbuy.com/"
    HOME_URL_FALLBACK = "https://home.manmanbuy.com/"

    # 支持的平台映射
    PLATFORM_MAP = {
        "jingdong": "京东",
        "taobao": "淘宝",
        "tmall": "天猫",
        "pinduoduo": "拼多多",
        "suning": "苏宁",
        "douyin": "抖音",
        "vip": "唯品会",
    }

    def __init__(self, headless: bool = True, ocr_engine: str = "tesseract"):
        self.headless = headless
        self.ocr_engine = ocr_engine
        self._page = None

    # ------------------------------------------------------------------
    # 浏览器管理
    # ------------------------------------------------------------------

    def _get_page(self):
        """获取或创建浏览器页面（复用项目已有的 DrissionBrowserSession 逻辑）"""
        if self._page is not None:
            try:
                self._page.title
                return self._page
            except Exception:
                self._page = None

        from DrissionPage import ChromiumPage, ChromiumOptions

        # 不读全局 dp_configs.ini / configs.ini，避免 address 被钉死在 9222；
        # 再显式 set_local_port，比仅 auto_port 更可靠（部分环境下 auto_port 未生效仍会连 9222）。
        co = ChromiumOptions(read_file=False)
        headless_run = self.headless
        env_h = (os.environ.get("MANMANBUY_HEADLESS") or "").strip().lower()
        if env_h in ("0", "false", "no", "off"):
            headless_run = False
            logger.info("[manmanbuy] MANMANBUY_HEADLESS=%s → 有头模式", env_h or "0")
        if headless_run:
            co.headless()

        manual = (os.environ.get("MANMANBUY_DEBUG_PORT") or "").strip()
        pref = int(manual) if manual.isdigit() else None
        cdp_port = _allocate_local_cdp_port(pref)
        co.set_local_port(cdp_port)
        logger.info("[manmanbuy] CDP 调试端口 %s（由本进程独占，非全局 9222）", cdp_port)

        # 优先环境变量（与手动在 Edge 下验证的 DOM 保持一致），其次常见 Edge 安装路径
        browser_override = (os.environ.get("MANMANBUY_BROWSER_PATH") or "").strip()
        if browser_override and os.path.isfile(browser_override):
            co.set_browser_path(browser_override)
            logger.info("[manmanbuy] 使用 MANMANBUY_BROWSER_PATH: %s", browser_override)
        else:
            edge_paths = [
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            ]
            for p in edge_paths:
                if os.path.exists(p):
                    co.set_browser_path(p)
                    logger.info("[manmanbuy] 使用 Edge: %s", p)
                    break
            else:
                logger.warning(
                    "[manmanbuy] 未找到 Edge，将使用 DrissionPage 默认浏览器；"
                    "若页面与验证环境不一致请设置 MANMANBUY_BROWSER_PATH",
                )

        co.set_argument("--disable-blink-features=AutomationControlled")
        co.set_argument("--disable-gpu")
        co.set_argument("--no-sandbox")
        co.set_argument("--disable-dev-shm-usage")
        co.set_argument("--window-size=1920,1080")
        co.set_argument(
            "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        co.set_timeouts(base=10, page_load=30, script=15)
        # eager：DOM 可交互即继续，避免首页大量静态资源拖住「整页 complete」
        co.set_load_mode("eager")

        self._page = ChromiumPage(co)
        logger.info("[manmanbuy] 浏览器已启动")
        return self._page

    def _close(self):
        if self._page:
            try:
                self._page.quit()
            except Exception:
                pass
            self._page = None

    # ------------------------------------------------------------------
    # 页面交互辅助
    # ------------------------------------------------------------------

    def _close_login_iframe(self, page):
        """移除慢慢买登录 iframe 弹窗"""
        try:
            page.run_js("""
                var iframes = document.querySelectorAll('iframe');
                for (var i = 0; i < iframes.length; i++) {
                    if (iframes[i].src && iframes[i].src.indexOf('login') > -1) {
                        iframes[i].parentNode.removeChild(iframes[i]);
                    }
                }
            """)
        except Exception:
            pass

    @staticmethod
    def _price_from_text(text: str) -> Optional[float]:
        m = re.search(r"(\d+(?:\.\d+)?)\s*元", text or "")
        if not m:
            return None
        try:
            return float(m.group(1))
        except ValueError:
            return None

    def _row_text_for_go_btn(self, btn) -> str:
        """从「去看看」按钮向上找一个信息量足够的容器文本，用于标题与价格。"""
        p = btn
        for _ in range(18):
            try:
                t = (p.text or "").strip()
                if len(t) > 60:
                    return t
                par = p.parent()
                if par is None:
                    break
                p = par
            except Exception:
                break
        try:
            return (btn.text or "").strip()
        except Exception:
            return ""

    def _infer_title_near_go_see(self, btn) -> str:
        blob = self._row_text_for_go_btn(btn)
        lines = [x.strip() for x in blob.split("\n") if len(x.strip()) > 12]
        if not lines:
            return (blob or "")[:400]
        for line in lines:
            if line.startswith("http"):
                continue
            if line.replace(" ", "") in ("去看看", "去看看>"):
                continue
            if line.startswith("去看看"):
                continue
            return line[:400]
        return lines[0][:400]

    def _collect_products_from_results(self, page) -> List[Dict]:
        """
        在搜索结果页收集候选条目：优先「去看看」真实点击路径；否则 fallback 爆料直链。

        每项可能包含 go_btn（DrissionPage 元素，仅进程内使用）。
        """
        out: List[Dict] = []
        seen_key = set()

        try:
            buttons = page.eles(
                'xpath://a[contains(normalize-space(.), "去看看")]',
                timeout=3,
            ) or []
        except Exception:
            buttons = []

        for btn in buttons[:25]:
            try:
                href_raw = (btn.attr("href") or "").strip()
            except Exception:
                href_raw = ""
            if href_raw in ("javascript:;", "javascript:void(0)", "#", ""):
                abs_url = ""
            else:
                abs_url = urljoin(page.url, href_raw)

            title = self._infer_title_near_go_see(btn)
            if not title or len(title) < 5:
                continue
            key = abs_url or title[:160]
            if key in seen_key:
                continue
            seen_key.add(key)
            price = self._price_from_text(self._row_text_for_go_btn(btn))
            out.append({
                "title": title,
                "price": price,
                "url": abs_url,
                "go_btn": btn,
            })

        if not out:
            for sel in (
                "css:a[href*='discuixiao']",
                "css:a[href*='discuxiao']",
                "css:a[href*='cu.manmanbuy.com']",
            ):
                try:
                    links = page.eles(sel, timeout=2) or []
                except Exception:
                    links = []
                for link in links[:20]:
                    href = link.attr("href") or ""
                    if not href:
                        continue
                    abs_u = urljoin(page.url, href)
                    if abs_u in seen_key:
                        continue
                    seen_key.add(abs_u)
                    text = (link.text or "").strip()
                    title = text.split("元")[0] if "元" in text else text
                    # 拿不到可读 title 时直接跳过，不要把 URL 当 title——后续
                    # 会被前端 P3 提示展示成"最近候选：https://..."很丑
                    if len(title) < 5:
                        continue
                    out.append({
                        "title": title[:400],
                        "price": self._price_from_text(text),
                        "url": abs_u,
                        "go_btn": None,
                    })
                if out:
                    break

        return out

    def _open_detail_via_go_see(
        self,
        page,
        go_btn: Any,
        fallback_url: str,
    ) -> Tuple[Any, str]:
        """
        与真实用户一致：点击「去看看」。站点新开标签时由 for_new_tab 接管；
        同页跳转则继续用原 page；再不行才 goto fallback_url。
        """
        list_url = ""
        try:
            list_url = page.url or ""
        except Exception:
            pass

        tabs_before = []
        try:
            tabs_before = list(getattr(page, "tab_ids", None) or [])
        except Exception:
            pass

        detail_tab: Any = None
        if go_btn is not None:
            try:
                detail_tab = go_btn.click.for_new_tab()
            except Exception as e:
                # 站点常在当前页打开详情，不一定新开标签；属预期路径之一
                logger.info("[manmanbuy] for_new_tab 无新标签（多为同页跳转），改用普通点击: %s", e)
                try:
                    go_btn.click()
                    time.sleep(2.5)
                except Exception as e2:
                    logger.warning("[manmanbuy] 普通点击去看看失败: %s", e2)

        if detail_tab is not None:
            for _ in range(8):
                try:
                    if hasattr(detail_tab, "wait"):
                        detail_tab.wait.load_start(timeout=20)
                except Exception:
                    pass
                time.sleep(0.9)
                try:
                    u = (detail_tab.url or "").strip()
                    if u and "manmanbuy.com" in u:
                        return detail_tab, u
                except Exception:
                    pass
            if fallback_url:
                try:
                    detail_tab.get(fallback_url)
                    time.sleep(2)
                    u3 = (detail_tab.url or "").strip()
                    return detail_tab, u3 or fallback_url
                except Exception as e:
                    logger.warning("[manmanbuy] 新标签页内 fallback get 失败: %s", e)

        try:
            tabs_after = list(getattr(page, "tab_ids", None) or [])
            new_ids = [x for x in tabs_after if x not in tabs_before]
            if new_ids and detail_tab is None:
                gt = page.get_tab(new_ids[-1])
                if gt is not None:
                    for _ in range(6):
                        try:
                            if hasattr(gt, "wait"):
                                gt.wait.load_start(timeout=20)
                        except Exception:
                            pass
                        time.sleep(0.8)
                        u2 = (gt.url or "").strip()
                        if u2 and "manmanbuy.com" in u2:
                            return gt, u2
                    if fallback_url:
                        try:
                            gt.get(fallback_url)
                            time.sleep(2)
                            return gt, (gt.url or "").strip() or fallback_url
                        except Exception:
                            pass
        except Exception:
            pass

        try:
            cur = page.url or ""
            if list_url and cur != list_url and "manmanbuy.com" in cur:
                return page, cur
        except Exception:
            pass

        if fallback_url:
            try:
                page.get(fallback_url)
                time.sleep(2)
                return page, (page.url or "").strip() or fallback_url
            except Exception as e:
                logger.warning("[manmanbuy] 详情页 fallback get 失败: %s", e)

        return page, fallback_url or ""

    def _search(self, page, keyword: str) -> Dict:
        """
        在慢慢买首页搜索关键词，返回搜索结果信息。

        Returns:
            {
                "recommended": bool,   # 是否触发了"推荐相关爆料"
                "products": [          # 候选列表（进程内可含 go_btn 元素）
                    {"title": ..., "price": ..., "url": ..., "go_btn": ...},
                    ...
                ],
            }
        """
        # 访问首页（可能阻塞至 page_load 超时；须重启 Flask 后日志才会出现下面各步）
        logger.info("[manmanbuy] 请求首页: %s", self.HOME_URL)
        ok = page.get(self.HOME_URL, timeout=45)
        if not ok:
            logger.warning("[manmanbuy] 主首页未就绪，尝试: %s", self.HOME_URL_FALLBACK)
            ok = page.get(self.HOME_URL_FALLBACK, timeout=45)
        if not ok:
            logger.error("[manmanbuy] 首页两次加载均失败（超时或被拦截）")
            return {"recommended": False, "products": []}
        logger.info("[manmanbuy] 首页就绪, url=%s", getattr(page, "url", "")[:120])
        time.sleep(1.5)

        # 输入关键词
        logger.info("[manmanbuy] 查找搜索框…")
        search_input = page.ele("css:input[type='text']", timeout=8)
        if not search_input:
            logger.warning("[manmanbuy] 未找到搜索输入框，可能结构与选择器不符或页面未完全渲染")
            return {"recommended": False, "products": []}
        search_input.clear()
        logger.info("[manmanbuy] 输入关键词并搜索: %s", (keyword or "")[:80])
        search_input.input(keyword)
        time.sleep(0.5)

        # 点击搜索
        search_btn = page.ele("css:button:contains(搜索)", timeout=3)
        if not search_btn:
            search_btn = page.ele("css:input[type='submit']", timeout=2)
        if search_btn:
            search_btn.click()
            logger.info("[manmanbuy] 已点击搜索，等待结果页…")
            time.sleep(3)
        else:
            logger.warning("[manmanbuy] 未找到搜索按钮")

        result = {"recommended": False, "products": []}

        # 检测"没有符合条件的爆料"
        try:
            body_text = page.ele("tag:body").text
            if "没有符合条件的爆料" in body_text or "推荐相关爆料" in body_text:
                result["recommended"] = True
        except Exception:
            pass

        try:
            logger.info("[manmanbuy] 解析搜索结果列表…")
            result["products"] = self._collect_products_from_results(page)
            logger.info("[manmanbuy] 候选商品数: %s", len(result["products"]))
        except Exception as e:
            logger.warning("[manmanbuy] 解析搜索结果失败: %s", e)

        return result

    # ------------------------------------------------------------------
    # 核心关键词提取 & 相似度
    # ------------------------------------------------------------------

    @staticmethod
    def extract_core_keywords(product_name: str) -> str:
        """
        从冗长商品名中提取核心关键词。

        "狼蛛S20鼠标电竞游戏宏编程有线机械轻音电竞台式笔记本通用滑鼠白色"
        -> "狼蛛 S20 鼠标"
        """
        brand = ""
        m = re.match(r"^([\u4e00-\u9fa5]{2,4}|[a-zA-Z]+)", product_name)
        if m:
            brand = m.group(1)

        model = ""
        m = re.search(r"(?:^|\s)([A-Z]*\d+[A-Z]*\d*)", product_name, re.IGNORECASE)
        if m:
            model = m.group(1)

        category = ""
        for kw in ("鼠标", "键盘", "耳机", "手机", "电脑", "电视", "空调", "冰箱", "洗衣机",
                    "显示器", "音箱", "平板", "路由器", "充电宝", "数据线"):
            if kw in product_name:
                category = kw
                break

        parts = [p for p in (brand, model, category) if p]
        return " ".join(parts) if parts else product_name[:20]

    @staticmethod
    def similarity(a: str, b: str) -> float:
        a0 = (a or "").strip().lower()
        b0 = (b or "").strip().lower()
        raw = SequenceMatcher(None, a0, b0).ratio()

        # 去除标点/空白后再算一次，降低电商标题噪声对比对分数的影响
        a1 = re.sub(r"[\W_]+", "", a0, flags=re.UNICODE)
        b1 = re.sub(r"[\W_]+", "", b0, flags=re.UNICODE)
        compact = SequenceMatcher(None, a1, b1).ratio() if a1 and b1 else 0.0
        return max(raw, compact)

    @staticmethod
    def _build_search_queries(
        product_name: str,
        core_kw: str,
        product_id: str = "",
    ) -> List[str]:
        """
        生成 **由短到长** 的搜索词序列。

        实测慢慢买 PC 端对超长商品标题（带"32G 2T 2.8K 4G版 Win11专"等堆词）
        的相关性匹配极差，几乎是 "字面命中=0 → 返回任意推荐"。把短词
        （品牌+核心型号 / 核心关键词）放前面、把长全标题留作 fallback，
        显著提高首条候选与目标商品的实际相关性。
        """
        full = (product_name or "").strip()
        core = (core_kw or "").strip()

        # 去掉括号内容、常见营销噪声词，保留主体信息
        cleaned = re.sub(r"[（(【\[].*?[）)】\]]", " ", full)
        cleaned = re.sub(
            r"(官方旗舰店|旗舰店|自营|赠品|赠|包邮|到手价|限时|特价|热卖|新品|现货)",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        pid = re.sub(r"\D+", "", (product_id or "").strip())
        model_tokens = re.findall(
            r"(iphone\s*\d+\w*|pd\d+w|type-?c|usb[-\s]?c|lightning|[A-Za-z]{2,}\d+[A-Za-z0-9]*)",
            full,
            flags=re.IGNORECASE,
        )
        model_kw = " ".join(dict.fromkeys([t.strip() for t in model_tokens if t and len(t.strip()) >= 3]))

        # 中文品牌 + 型号短语：从核心词 + 第一个型号 token 拼出，例 "ThinkPad X1"、"联想 拯救者R7000P"
        brand_model = ""
        if core and model_tokens:
            brand_model = f"{core.split()[0]} {model_tokens[0]}".strip()

        queries: List[str] = []
        # 由短到长：精炼词在前，长串在后兜底
        for q in (
            brand_model[:30],
            core[:30],
            model_kw[:40],
            cleaned[:40],
            cleaned[:80],
            full[:200],
            pid[:20],
        ):
            qq = (q or "").strip()
            if qq and qq not in queries:
                queries.append(qq)
        return queries

    @staticmethod
    def _extract_signal_tokens(product_name: str, core_kw: str) -> List[str]:
        full = f"{product_name or ''} {core_kw or ''}".lower()
        tokens: List[str] = []
        for m in re.findall(
            r"(iphone\s*\d+\w*|pd\d+w|type-?c|usb[-\s]?c|lightning|[a-z]{2,}\d+[a-z0-9]*)",
            full,
            flags=re.IGNORECASE,
        ):
            t = re.sub(r"\s+", "", (m or "").strip().lower())
            if len(t) >= 3 and t not in tokens:
                tokens.append(t)
        for zh in ("充电器", "充电线", "数据线", "耳机", "鼠标", "键盘", "手机"):
            if zh in full and zh not in tokens:
                tokens.append(zh)
        return tokens

    @staticmethod
    def _token_overlap_score(title: str, tokens: List[str]) -> float:
        if not title or not tokens:
            return 0.0
        t = re.sub(r"\s+", "", title.lower())
        hit = 0
        for tk in tokens:
            tt = re.sub(r"\s+", "", (tk or "").lower())
            if tt and tt in t:
                hit += 1
        return float(hit) / float(len(tokens))

    @staticmethod
    def extract_prices_from_page_html(
        html: str,
        anchor_year: Optional[int] = None,
    ) -> List[Dict]:
        """
        尝试从详情页 HTML 中解析 ECharts / 内联脚本里的 [日期, 价格] 数据（比 OCR 稳定）。
        """
        by_date: Dict[str, float] = {}
        if not html:
            return []

        def note_pair(d: str, price: float) -> None:
            if not d or not _is_plausible_chart_price(price):
                return
            ds = d.replace("/", "-").strip()[:10]
            if len(ds) < 10 or not _is_plausible_mmb_date(ds):
                return
            by_date[ds] = float(price)

        year_guess = int(anchor_year) if anchor_year is not None else datetime.now().year

        def note_pair_md(mm: str, dd: str, price: float) -> None:
            """慢慢买图轴常见 MM-DD，补全年份（优先详情页「时间」所在年）。"""
            if not _is_plausible_chart_price(price):
                return
            try:
                mo, day = int(mm), int(dd)
                y = year_guess
                ds = date(y, mo, day).isoformat()
                if not _is_plausible_mmb_date(ds):
                    return
                by_date[ds] = float(price)
            except (ValueError, OverflowError):
                return

        pat1 = re.compile(
            r'["\'](\d{4}-\d{2}-\d{2})["\']\s*,\s*(\d+(?:\.\d+)?)',
        )
        for m in pat1.finditer(html):
            try:
                note_pair(m.group(1), float(m.group(2)))
            except ValueError:
                continue

        pat_md = re.compile(
            r'["\'](\d{1,2})-(\d{1,2})["\']\s*,\s*(\d+(?:\.\d+)?)',
        )
        for m in pat_md.finditer(html):
            try:
                note_pair_md(m.group(1), m.group(2), float(m.group(3)))
            except ValueError:
                continue

        pat2 = re.compile(
            r'\[\s*(\d{4}-\d{2}-\d{2})\s*,\s*(\d+(?:\.\d+)?)\s*\]',
        )
        for m in pat2.finditer(html):
            try:
                note_pair(m.group(1), float(m.group(2)))
            except ValueError:
                continue

        pat_md_bracket = re.compile(
            r'\[\s*["\'](\d{1,2})-(\d{1,2})["\']\s*,\s*(\d+(?:\.\d+)?)\s*\]',
        )
        for m in pat_md_bracket.finditer(html):
            try:
                note_pair_md(m.group(1), m.group(2), float(m.group(3)))
            except ValueError:
                continue

        # ["YYYY-MM-DD", millis, price] — 单列正则曾把 millis 误当人民币
        pat_triple = re.compile(
            r'\[\s*["\']?(\d{4}-\d{2}-\d{2})["\']?\s*,\s*\d{10,15}(?:\.\d+)?\s*,\s*(\d+(?:\.\d+)?)\s*\]',
        )
        for m in pat_triple.finditer(html):
            try:
                note_pair(m.group(1), float(m.group(2)))
            except ValueError:
                continue

        def note_ts_ms(ms_str: str, price: float) -> None:
            if not _is_plausible_chart_price(price):
                return
            try:
                ms = int(ms_str)
                if ms > 1_000_000_000_000:
                    sec = ms / 1000.0
                elif ms > 1_000_000_000:
                    sec = float(ms)
                else:
                    return
                ds = datetime.utcfromtimestamp(sec).date().isoformat()
                if not _is_plausible_mmb_date(ds):
                    return
                by_date[ds] = float(price)
            except (ValueError, OSError, OverflowError):
                return

        pat_ts_ms = re.compile(r"(?:[^\d]|^)(\d{13})\D+(\d+(?:\.\d+)?)")
        for m in pat_ts_ms.finditer(html):
            try:
                note_ts_ms(m.group(1), float(m.group(2)))
            except ValueError:
                continue

        pat_ts_s = re.compile(r"(?:[^\d]|^)(\d{10})\D+(\d+(?:\.\d+)?)")
        for m in pat_ts_s.finditer(html):
            try:
                note_ts_ms(str(int(m.group(1)) * 1000), float(m.group(2)))
            except ValueError:
                continue

        return [{"date": d, "price": v} for d, v in sorted(by_date.items())]

    @staticmethod
    def _merge_price_lists(*lists: List[Dict]) -> List[Dict]:
        merged: Dict[str, float] = {}
        for lst in lists:
            for it in lst or []:
                d = it.get("date")
                p = it.get("price")
                if not d or p is None:
                    continue
                d10 = str(d)[:10]
                if not _is_plausible_mmb_date(d10):
                    continue
                try:
                    fv = float(p)
                    if _is_plausible_chart_price(fv):
                        merged[d10] = fv
                except (TypeError, ValueError):
                    continue
        return [{"date": d, "price": v} for d, v in sorted(merged.items())]

    def extract_prices_from_echarts_runtime(
        self,
        page,
        anchor_year: Optional[int] = None,
    ) -> List[Dict]:
        """在已加载页面中读取 echarts.getInstanceByDom 的 series.data（最可靠）。"""
        ay = int(anchor_year) if anchor_year is not None else date.today().year
        js = r"""
(function () {
  var ANCHOR_Y = __ANCHOR_Y__;
  function pad(n) { return String(n).padStart(2, '0'); }
  function normX(x) {
    if (x == null) return null;
    if (typeof x === 'number') {
      var ms = x;
      if (x > 0 && x < 1e11) ms = x * 1000;
      if (ms > 1e11) {
        var d = new Date(ms);
        if (!isNaN(d.getTime()))
          return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
      }
    }
    if (typeof x === 'string') {
      var m = x.match(/^(\d{4}-\d{2}-\d{2})/);
      if (m) return m[1];
      m = x.match(/^(\d{1,2})-(\d{1,2})$/);
      if (m) {
        var y = ANCHOR_Y;
        return y + '-' + pad(parseInt(m[1], 10)) + '-' + pad(parseInt(m[2], 10));
      }
    }
    return null;
  }
  var out = [];
  function add(ds, pr) {
    if (!ds || typeof pr !== 'number' || pr <= 0) return;
    if (pr >= 1e9) return;
    out.push({ date: ds, price: pr });
  }
  try {
    if (!window.echarts || typeof echarts.getInstanceByDom !== 'function') {
      return out;
    }
      var nodes = document.getElementsByTagName('*');
      for (var i = 0; i < nodes.length; i++) {
        var el = nodes[i];
        var inst = null;
        try { inst = echarts.getInstanceByDom(el); } catch (e) { inst = null; }
        if (!inst) continue;
        var opt = inst.getOption();
        var series = opt && opt.series;
        if (!series || !series.length) continue;
        var xAxisOpt = opt.xAxis;
        if (Array.isArray(xAxisOpt) && xAxisOpt.length) xAxisOpt = xAxisOpt[0];
        var xCats = null;
        if (xAxisOpt && Array.isArray(xAxisOpt.data) && xAxisOpt.data.length)
          xCats = xAxisOpt.data;
        for (var si = 0; si < series.length; si++) {
          var s = series[si];
          var st = s && s.type;
          if (st && st !== 'line' && st !== 'scatter') continue;
          var data = s && s.data;
          if (!data || !data.length) continue;
          for (var j = 0; j < data.length; j++) {
            var item = data[j];
            var xv, yv;
            if (typeof item === 'number' && isFinite(item)) {
              if (!xCats || j >= xCats.length) continue;
              xv = xCats[j];
              yv = item;
            } else if (typeof item === 'string' && /^-?\\d+(\\.\\d+)?$/.test(String(item).trim())) {
              if (!xCats || j >= xCats.length) continue;
              xv = xCats[j];
              yv = parseFloat(item);
              if (isNaN(yv)) continue;
            } else if (Array.isArray(item)) {
              xv = item[0];
              yv = item.length >= 3 ? item[2] : item[1];
            } else if (item && typeof item === 'object') {
              xv = item.name != null ? item.name : item.axisValue;
              yv = item.value;
              if (Array.isArray(yv)) yv = yv.length > 1 ? yv[1] : yv[0];
            } else continue;
            if (typeof yv !== 'number') {
              yv = parseFloat(yv);
              if (isNaN(yv)) continue;
            }
            var ds = normX(xv);
            if (ds) add(ds, yv);
          }
        }
      }
  } catch (e) {}
  return out;
})()
""".replace("__ANCHOR_Y__", str(ay))
        try:
            res = page._run_cdp(
                "Runtime.evaluate",
                expression=js,
                returnByValue=True,
                awaitPromise=True,
            )
            if not isinstance(res, dict) or res.get("exceptionDetails"):
                return []
            data = (res.get("result") or {}).get("value")
            if data is None:
                return []
            if not isinstance(data, list):
                return []
            out: List[Dict] = []
            for it in data:
                if not isinstance(it, dict):
                    continue
                d = it.get("date")
                p = it.get("price")
                if d and p is not None:
                    try:
                        fp = float(p)
                        if (
                            _is_plausible_mmb_date(str(d)[:10])
                            and _is_plausible_chart_price(fp)
                        ):
                            out.append({"date": str(d)[:10], "price": fp})
                    except (TypeError, ValueError):
                        continue
            if out:
                logger.info("[manmanbuy] ECharts Runtime.evaluate 得到 %s 个价格点", len(out))
            return out
        except Exception as e:
            logger.debug("[manmanbuy] ECharts 运行时读取跳过: %s", e)
            return []

    # ------------------------------------------------------------------
    # 详情页操作
    # ------------------------------------------------------------------

    def _prepare_detail_page(self, page) -> Dict:
        """
        详情页已加载后：关弹窗并抽取标题/店铺等平台信息（不发起导航）。
        """
        self._close_login_iframe(page)
        time.sleep(1)
        try:
            has_ec = page.run_js(
                "return typeof echarts !== 'undefined' && !!window.echarts;",
                timeout=5,
            )
            if has_ec:
                time.sleep(1.2)
            else:
                time.sleep(0.5)
        except Exception:
            time.sleep(0.8)

        info = {"title": "", "platform": "unknown", "shop": ""}
        body_text = ""
        html_full = ""
        try:
            h1 = page.ele("css:h1", timeout=3)
            if h1:
                info["title"] = h1.text.strip()
        except Exception:
            pass

        try:
            body_text = page.ele("tag:body").text or ""
            # 提取店铺名（如 "Apple产品京东自营旗舰店"）
            shop_m = re.search(r"([\u4e00-\u9fa5\w]+(?:旗舰店|官方店|专营店|自营))", body_text)
            if shop_m:
                info["shop"] = shop_m.group(1)

            # 从店铺名推断平台
            shop_text = info["shop"]
            for key, val in ManmanbuySpider.PLATFORM_MAP.items():
                if val in shop_text:
                    info["platform"] = key
                    break
        except Exception:
            pass

        try:
            html_full = page.html or ""
        except Exception:
            html_full = ""

        anchor_d = _parse_detail_price_updated_at(body_text, html_full)
        if anchor_d:
            info["price_updated_at"] = anchor_d.isoformat()
            logger.info(
                "[manmanbuy] 详情页价格更新时间（走势锚点）: %s",
                info["price_updated_at"],
            )

        return info

    @staticmethod
    def _is_anti_bot_challenge_page(page, opened_url: str = "") -> bool:
        """检测是否命中慢慢买验证码/风控页。"""
        u = (opened_url or "").strip().lower()
        if "alival.manmanbuy.com" in u:
            return True
        try:
            cur = (page.url or "").strip().lower()
            if "alival.manmanbuy.com" in cur:
                return True
        except Exception:
            pass
        try:
            body = (page.ele("tag:body").text or "").strip()
        except Exception:
            body = ""
        if not body:
            return False
        anti_signals = (
            "刷新验证码",
            "请完成验证",
            "滑块",
            "人机验证",
            "captcha",
        )
        b = body.lower()
        return any((s.lower() in b) for s in anti_signals)

    def _enter_detail(self, page, url: str) -> Dict:
        """兼容旧逻辑：先 goto 再解析详情页。"""
        if url:
            page.get(url)
            time.sleep(2)
        return self._prepare_detail_page(page)

    # ------------------------------------------------------------------
    # 截图 & OCR
    # ------------------------------------------------------------------

    def _download_pre_rendered_trend_image(self, page, save_path: str) -> bool:
        """
        最优路径：cu.manmanbuy.com 详情页右侧"折线图"实际上是服务端预渲染的
        600x300 PNG（apapia-history-weblogic 子域，路径含 trendChartImage），
        并以 <img> 标签嵌入。直接在浏览器内 fetch 该 src，base64 回传，省去 canvas
        截图（DrissionPage 对 rect=0 的 canvas 拍不到）这一不稳定步骤。

        命中即把原图字节写入 save_path 并返回 True。
        """
        js = r"""
(async function () {
  try {
    var imgs = Array.from(document.getElementsByTagName('img'));
    var cand = imgs.filter(function (e) {
      var s = e.currentSrc || e.src || '';
      return s.indexOf('apapia-history-weblogic') >= 0
          || s.indexOf('trendChartImage') >= 0
          || s.indexOf('trendchartimage') >= 0;
    });
    if (!cand.length) return null;
    cand.sort(function (a, b) {
      return (b.naturalWidth * b.naturalHeight) - (a.naturalWidth * a.naturalHeight);
    });
    var url = cand[0].currentSrc || cand[0].src;
    var resp = await fetch(url, { credentials: 'include' });
    if (!resp.ok) return null;
    var buf = new Uint8Array(await resp.arrayBuffer());
    if (!buf || !buf.length) return null;
    var s = '';
    var chunk = 0x8000;
    for (var i = 0; i < buf.length; i += chunk) {
      s += String.fromCharCode.apply(null, buf.subarray(i, i + chunk));
    }
    return { src: url, b64: btoa(s), len: buf.length };
  } catch (e) {
    return null;
  }
})()
"""
        try:
            res = page._run_cdp(
                "Runtime.evaluate",
                expression=js,
                returnByValue=True,
                awaitPromise=True,
            )
        except Exception as e:
            logger.debug("[manmanbuy] 拉取预渲染 PNG 调用失败: %s", e)
            return False
        if not isinstance(res, dict) or res.get("exceptionDetails"):
            return False
        result = res.get("result") or {}
        if result.get("subtype") in ("null", "error"):
            return False
        val = result.get("value")
        if not isinstance(val, dict):
            return False
        b64 = val.get("b64")
        src_url = (val.get("src") or "").strip()
        if not isinstance(b64, str) or len(b64) < 200:
            return False
        try:
            data = base64.b64decode(b64)
        except Exception as e:
            logger.debug("[manmanbuy] 预渲染 PNG base64 解码失败: %s", e)
            return False
        # PNG/JPEG 文件头快速校验，避免拿到错误内容
        if len(data) < 400:
            return False
        head = data[:8]
        if not (head.startswith(b"\x89PNG\r\n\x1a\n") or head[:3] == b"\xff\xd8\xff"):
            logger.debug("[manmanbuy] 预渲染图字节头非 PNG/JPEG，跳过")
            return False
        try:
            with open(save_path, "wb") as f:
                f.write(data)
        except OSError as e:
            logger.debug("[manmanbuy] 写入预渲染图失败: %s", e)
            return False
        logger.info(
            "[manmanbuy] 已直接下载预渲染走势图 PNG（%s bytes，src=%s）",
            len(data),
            src_url[:140],
        )
        return True

    def _export_largest_canvas_via_data_url(self, page, save_path: str) -> bool:
        """
        无头/布局折叠时元素截图常失败；优先用 ECharts「离屏导出」getDataURL，再退化到最大
        canvas 的 toDataURL。

        注意：page.run_js 走 callFunctionOn + returnByValue=False，大块 base64 易拿不到；
        这里用 Runtime.evaluate + returnByValue=True，与 DrissionPage 内部读 UA 的方式一致。
        """
        js_expr = r"""
(function () {
    function tryEcharts() {
        if (!window.echarts || !echarts.getInstanceByDom) return '';
        var all = document.getElementsByTagName('*');
        var bestUrl = '', bestScore = 0;
        for (var i = 0; i < all.length; i++) {
            try {
                var inst = echarts.getInstanceByDom(all[i]);
                if (!inst) continue;
                var w = inst.getWidth() || 0, h = inst.getHeight() || 0;
                var score = Math.max(w * h, 100);
                var url = inst.getDataURL({
                    type: 'jpeg',
                    pixelRatio: 1.25,
                    backgroundColor: '#ffffff'
                });
                if (url && url.indexOf('data:image') === 0 && url.length > 120 && score >= bestScore) {
                    bestScore = score;
                    bestUrl = url;
                }
            } catch (e) {}
        }
        return bestUrl;
    }
    function tryCanvas() {
        var nodes = document.querySelectorAll('canvas');
        var best = null, bestA = 0;
        for (var j = 0; j < nodes.length; j++) {
            var c = nodes[j];
            var r = c.getBoundingClientRect();
            var aLayout = r.width * r.height;
            var aBuf = (c.width || 0) * (c.height || 0);
            var a = Math.max(aLayout, aBuf);
            if (a > bestA) { bestA = a; best = c; }
        }
        if (!best || bestA < 2000) return '';
        try {
            return best.toDataURL('image/jpeg', 0.92);
        } catch (e1) {
            try {
                return best.toDataURL('image/png');
            } catch (e2) {
                return '';
            }
        }
    }
    var u = tryEcharts();
    if (u) return { src: 'echarts', dataUrl: u };
    u = tryCanvas();
    if (u) return { src: 'canvas', dataUrl: u };
    return null;
})()
"""
        try:
            res = page._run_cdp(
                "Runtime.evaluate",
                expression=js_expr,
                returnByValue=True,
                awaitPromise=True,
            )
        except Exception as e:
            logger.debug("[manmanbuy] Runtime.evaluate 导出走势图失败: %s", e)
            return False

        if not isinstance(res, dict):
            return False
        if res.get("exceptionDetails"):
            logger.debug(
                "[manmanbuy] 导出走势图 JS 异常: %s",
                res.get("exceptionDetails"),
            )
            return False
        result = res.get("result") or {}
        if result.get("subtype") == "error":
            logger.debug("[manmanbuy] Runtime.evaluate result error: %s", result)
            return False

        if result.get("subtype") == "null":
            logger.debug("[manmanbuy] 导出走势图 JS 返回 null（无 ECharts 实例或无可导出 canvas）")
            return False
        raw = result.get("value")
        if raw is None:
            logger.debug("[manmanbuy] 导出走势图无返回值")
            return False
        if not isinstance(raw, dict):
            logger.debug(
                "[manmanbuy] 导出走势图返回值类型异常: %s",
                type(raw).__name__,
            )
            return False
        src = (raw.get("src") or "").strip()
        data_url = raw.get("dataUrl")
        if (
            not isinstance(data_url, str)
            or not data_url.startswith("data:image")
        ):
            logger.debug(
                "[manmanbuy] 导出走势图缺少 dataUrl（src=%s）",
                src or "?",
            )
            return False

        comma = data_url.find(",")
        if comma < 0:
            return False
        try:
            data = base64.b64decode(data_url[comma + 1 :])
        except Exception as ex:
            logger.debug("[manmanbuy] base64 解码失败: %s", ex)
            return False
        if len(data) < 80:
            logger.debug("[manmanbuy] 解码后图像过小，放弃")
            return False
        try:
            with open(save_path, "wb") as f:
                f.write(data)
        except OSError as ex:
            logger.debug("[manmanbuy] 写入截图文件失败: %s", ex)
            return False

        label = "ECharts.getDataURL" if src == "echarts" else "canvas.toDataURL"
        logger.info(
            "[manmanbuy] 已通过 %s 导出走势图（Runtime.evaluate + returnByValue）",
            label,
        )
        return True

    def _screenshot_chart(self, page, save_path: str) -> bool:
        """
        获取价格走势图字节。优先级：
          1. 直接 fetch 服务端预渲染的 PNG（apapia-history-weblogic / trendChartImage）
          2. ECharts.getDataURL / canvas.toDataURL（历史兜底，目前 cu 详情页其实不走这条）
          3. DrissionPage 元素截图
          4. 整页截图
        详情页常见多个 canvas（含 0×0 离屏缓冲），直接 ele('canvas') 截图会报
        「该元素没有位置及大小」，所以走"主动挑面积最大"的策略。
        """
        try:
            try:
                cur = (page.url or "").strip()
                if cur:
                    logger.info("[manmanbuy] 截图时 URL: %s", cur[:160])
                if cur and "cu.manmanbuy.com" not in cur and "discu" not in cur.lower():
                    logger.warning(
                        "[manmanbuy] 当前 URL 可能不是爆料详情页（无走势图或需先点「去看看」）: %s",
                        cur[:120],
                    )
            except Exception:
                pass

            # 1) 最优路径：拉服务端预渲染 PNG。如果命中就直接返回。
            #    实测 cu.manmanbuy.com 详情页"折线图"是 600x300 PNG，
            #    既无 ECharts 也无 canvas，截图/getDataURL 一定拿不到内容。
            if self._download_pre_rendered_trend_image(page, save_path):
                return True

            # 将最可能的走势图滚入视口（按可视面积选最大的 canvas/svg）
            try:
                page.run_js(r"""
                    (function () {
                        var nodes = document.querySelectorAll('canvas, svg');
                        var best = null, bestA = 0;
                        for (var i = 0; i < nodes.length; i++) {
                            var n = nodes[i];
                            var r = n.getBoundingClientRect();
                            var w = r.width, h = r.height;
                            if (w < 50 || h < 40) continue;
                            var st = window.getComputedStyle(n);
                            if (st.display === 'none' || st.visibility === 'hidden') continue;
                            var a = w * h;
                            if (a > bestA) { bestA = a; best = n; }
                        }
                        if (best) {
                            try { best.scrollIntoView({ block: 'center', inline: 'nearest' }); } catch (e) {}
                        }
                    })();
                """)
                time.sleep(0.45)
            except Exception:
                pass

            time.sleep(1.2)

            if self._export_largest_canvas_via_data_url(page, save_path):
                return True

            try:
                page.run_js(r"""
                    (function () {
                        var o = document.getElementById('mmb-auto-chart-canvas');
                        if (o) o.removeAttribute('id');
                        var nodes = document.querySelectorAll('canvas');
                        var best = null, bestA = 0;
                        for (var i = 0; i < nodes.length; i++) {
                            var c = nodes[i];
                            var r = c.getBoundingClientRect();
                            var a = Math.max(r.width * r.height, (c.width || 0) * (c.height || 0));
                            if (a > bestA) { bestA = a; best = c; }
                        }
                        if (best && bestA >= 2000) {
                            best.id = 'mmb-auto-chart-canvas';
                            return 1;
                        }
                        return 0;
                    })();
                """)
            except Exception:
                pass
            try:
                cap = page.ele("#mmb-auto-chart-canvas", timeout=2)
                if cap:
                    cap.get_screenshot(save_path)
                    logger.info("[manmanbuy] 已截取主走势图（面积最大 canvas）")
                    return True
            except Exception as ex:
                logger.debug("[manmanbuy] 主 canvas 截图失败，将尝试遍历: %s", ex)

            for sel in ("css:canvas", "css:svg"):
                try:
                    candidates = page.eles(sel, timeout=2) or []
                except Exception:
                    candidates = []
                for el in candidates:
                    # 勿用 el.rect 预筛：DrissionPage 对 canvas 的 rect 常为 0，但元素实际可截图
                    try:
                        el.get_screenshot(save_path)
                        logger.info("[manmanbuy] 已截取走势图元素 (%s)", sel)
                        return True
                    except Exception as ex:
                        logger.debug("[manmanbuy] 跳过不可用 %s: %s", sel, ex)
                        continue

            try:
                diag = page.run_js(
                    r"return JSON.stringify(Array.from(document.querySelectorAll('canvas')).map(function (c) {"
                    r"var r=c.getBoundingClientRect();return {w:Math.round(r.width),h:Math.round(r.height),"
                    r"cw:c.clientWidth,ch:c.clientHeight,iw:c.width,ih:c.height};}));"
                )
                logger.info("[manmanbuy] canvas 布局诊断(兜底前): %s", (diag or "")[:500])
            except Exception:
                pass

            # 无可用元素：整页截图（OCR 仍可勉强读折线区）
            page.get_screenshot(save_path)
            logger.info("[manmanbuy] 无合格 canvas/svg，已使用整页截图兜底")
            return True
        except Exception as e:
            logger.error("[manmanbuy] 截图失败: %s", e)
            return False

    @staticmethod
    def _is_chart_line_pixel(rgb: Tuple[int, int, int]) -> bool:
        """慢慢买走势图常见红/橙色线条像素判定。"""
        r, g, b = rgb
        if r < 120:
            return False
        # 红色/橙色主导，排除白底与灰网格
        if r - g < 22:
            return False
        if r - b < 28:
            return False
        if g > 205 and b > 205:
            return False
        return True

    @staticmethod
    def _fit_linear(xs: List[float], ys: List[float]) -> Optional[Tuple[float, float]]:
        """最小二乘直线拟合 y = a*x + b。"""
        if len(xs) != len(ys) or len(xs) < 2:
            return None
        n = float(len(xs))
        sx = sum(xs)
        sy = sum(ys)
        sxx = sum(x * x for x in xs)
        sxy = sum(x * y for x, y in zip(xs, ys))
        den = n * sxx - sx * sx
        if abs(den) < 1e-9:
            return None
        a = (n * sxy - sx * sy) / den
        b = (sy - a * sx) / n
        return (a, b)

    def _extract_prices_from_chart_image(
        self,
        image_path: str,
        anchor_date: Optional[date] = None,
    ) -> List[Dict]:
        """
        从走势图图片中反演价格点：
        1) 识别折线像素轨迹
        2) OCR 轴刻度并做像素->值映射
        3) 生成 {date, price} 序列
        """
        try:
            from PIL import Image
        except ImportError:
            return []

        if not _configure_tesseract_executable():
            return []
        try:
            import pytesseract
        except ImportError:
            return []

        try:
            img = Image.open(image_path)
            # 慢慢买预渲染 PNG 是 RGBA + 透明背景：直接 convert("RGB") 会把 alpha=0
            # 像素压成 (0,0,0)，整张图变全黑，OCR 与折线像素判定全部失效。
            # 因此先把透明像素合成到白底，得到「白底彩色折线 + 灰字刻度」的可识别布局。
            if img.mode in ("RGBA", "LA") or (
                img.mode == "P" and "transparency" in img.info
            ):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                alpha = img.convert("RGBA").split()[-1]
                bg.paste(img, mask=alpha)
                img = bg
            else:
                img = img.convert("RGB")
        except Exception:
            return []
        w, h = img.size
        if w < 120 or h < 80:
            return []

        px = img.load()
        line_pixels: List[Tuple[int, int]] = []
        for y in range(h):
            for x in range(w):
                if self._is_chart_line_pixel(px[x, y]):
                    line_pixels.append((x, y))
        if len(line_pixels) < 40:
            return []

        xs = [p[0] for p in line_pixels]
        ys = [p[1] for p in line_pixels]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        pad_x = max(8, int((max_x - min_x) * 0.06))
        pad_y = max(6, int((max_y - min_y) * 0.08))
        x0 = max(0, min_x - pad_x)
        x1 = min(w - 1, max_x + pad_x)
        y0 = max(0, min_y - pad_y)
        y1 = min(h - 1, max_y + pad_y)
        if x1 - x0 < 60 or y1 - y0 < 28:
            return []

        # 1) Y 轴：左侧标签 OCR，建立 pixel_y -> price 映射
        y_crop_l = max(0, x0 - int(max(40, 0.25 * (x1 - x0))))
        y_crop_r = min(w, x0 + 8)
        y_crop_t = max(0, y0 - 6)
        y_crop_b = min(h, y1 + 6)
        y_labels: List[Tuple[float, float]] = []
        if y_crop_r - y_crop_l >= 18 and y_crop_b - y_crop_t >= 20:
            y_img = img.crop((y_crop_l, y_crop_t, y_crop_r, y_crop_b))
            try:
                d = pytesseract.image_to_data(
                    y_img,
                    lang="eng",
                    # 慢慢买 Y 轴只有 4~6 位整数，加字符白名单显著提升 OCR 准确率；
                    # psm 6 把一列文字当作均匀块，效果优于 psm 11 的稀疏假设
                    config=(
                        "--oem 3 --psm 6 "
                        "-c tessedit_char_whitelist=0123456789.,"
                    ),
                    output_type=pytesseract.Output.DICT,
                )
                for i in range(len(d.get("text", []))):
                    txt = (d["text"][i] or "").strip().replace(",", "")
                    m = re.fullmatch(r"\d{2,6}(?:\.\d+)?", txt)
                    if not m:
                        continue
                    try:
                        val = float(m.group(0))
                    except ValueError:
                        continue
                    if not _is_plausible_chart_price(val):
                        continue
                    cy = y_crop_t + float(d["top"][i]) + float(d["height"][i]) / 2.0
                    y_labels.append((cy, val))
            except Exception:
                pass

        y_map = None
        if len(y_labels) >= 2:
            # 折线图应满足 y 越大价格越低（斜率应为负）
            y_labels.sort(key=lambda z: z[0])
            fy = [v[0] for v in y_labels]
            fp = [v[1] for v in y_labels]
            fit = self._fit_linear(fy, fp)
            if fit and fit[0] < 0:
                y_map = fit

        # 2) X 轴：底部标签 OCR，建立 pixel_x -> date_ordinal 映射
        x_crop_l = x0
        x_crop_r = x1 + 1
        x_crop_t = min(h - 1, y1 + 1)
        x_crop_b = h
        x_labels: List[Tuple[float, int]] = []
        year_guess = (anchor_date.year if anchor_date else date.today().year)
        if x_crop_b - x_crop_t >= 14:
            x_img = img.crop((x_crop_l, x_crop_t, x_crop_r, x_crop_b))
            try:
                d = pytesseract.image_to_data(
                    x_img,
                    lang="eng",
                    # 慢慢买 X 轴是 MM-DD / MM/DD 形式，白名单收窄到纯数字与分隔符
                    config=(
                        "--oem 3 --psm 6 "
                        "-c tessedit_char_whitelist=0123456789-/."
                    ),
                    output_type=pytesseract.Output.DICT,
                )
                for i in range(len(d.get("text", []))):
                    txt = (d["text"][i] or "").strip()
                    m = re.search(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})(?!\d)", txt)
                    if not m:
                        continue
                    mo, dd = int(m.group(1)), int(m.group(2))
                    try:
                        dt = date(year_guess, mo, dd)
                        if anchor_date and dt > anchor_date + timedelta(days=2):
                            dt = date(year_guess - 1, mo, dd)
                    except ValueError:
                        continue
                    if not _is_plausible_mmb_date(dt.isoformat()):
                        continue
                    cx = x_crop_l + float(d["left"][i]) + float(d["width"][i]) / 2.0
                    x_labels.append((cx, dt.toordinal()))
            except Exception:
                pass

        x_map = None
        if len(x_labels) >= 2:
            x_labels.sort(key=lambda z: z[0])
            fx = [v[0] for v in x_labels]
            fo = [float(v[1]) for v in x_labels]
            fit = self._fit_linear(fx, fo)
            if fit and fit[0] > 0:
                x_map = fit

        # 3) 沿 x 方向采样折线
        col_map: Dict[int, List[int]] = {}
        for x, y in line_pixels:
            if x0 <= x <= x1 and y0 <= y <= y1:
                col_map.setdefault(x, []).append(y)
        if not col_map:
            return []
        step = max(1, int((x1 - x0) / 80))

        points: List[Dict] = []
        for x in range(x0, x1 + 1, step):
            ys_col = col_map.get(x)
            if not ys_col:
                continue
            y_med = float(statistics.median(ys_col))
            if y_map is not None:
                price = y_map[0] * y_med + y_map[1]
            else:
                continue
            if not _is_plausible_chart_price(price):
                continue

            if x_map is not None:
                ord_v = int(round(x_map[0] * float(x) + x_map[1]))
                try:
                    dt = date.fromordinal(ord_v)
                except ValueError:
                    continue
                ds = dt.isoformat()
                if not _is_plausible_mmb_date(ds):
                    continue
            else:
                # 无法识别 X 轴刻度时，退化为围绕 anchor_date 的均匀时间轴
                if not anchor_date:
                    continue
                ratio = 0.0 if x1 == x0 else (x - x0) / float(x1 - x0)
                span = 35
                di = int(round((ratio - 1.0) * span))
                ds = (anchor_date + timedelta(days=di)).isoformat()
                if not _is_plausible_mmb_date(ds):
                    continue

            points.append({"date": ds, "price": round(float(price), 2)})

        # 4) 同日去重并排序
        by_date: Dict[str, float] = {}
        for it in points:
            d0 = it["date"]
            p0 = float(it["price"])
            by_date[d0] = p0
        out = [{"date": d0, "price": by_date[d0]} for d0 in sorted(by_date.keys())]
        if out:
            logger.info("[manmanbuy] 图像反演得到 %s 个价格点", len(out))
        return out

    def _ocr_prices(
        self, image_path: str, anchor_date: Optional[date] = None
    ) -> List[Dict]:
        """OCR 识别图片中的价格数据"""
        if self.ocr_engine == "paddleocr":
            return self._ocr_paddleocr(image_path, anchor_date=anchor_date)
        return self._ocr_tesseract(image_path, anchor_date=anchor_date)

    def _ocr_tesseract(self, image_path: str, anchor_date: Optional[date] = None) -> List[Dict]:
        try:
            import pytesseract
            from PIL import Image
        except ImportError:
            logger.warning(
                "[manmanbuy] 未导入 pytesseract/Pillow：请在「启动 Flask 的同一 Python/venv」中执行 "
                "pip install pytesseract pillow（requirements.txt 已列出）。",
            )
            return []
        if not _configure_tesseract_executable():
            logger.warning(
                "[manmanbuy] 未找到 tesseract 可执行文件。Windows 可安装 "
                "https://github.com/UB-Mannheim/tesseract/wiki 后设 TESSERACT_CMD="
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            )
            return []
        try:
            _src = Image.open(image_path)
            if _src.mode in ("RGBA", "LA") or (
                _src.mode == "P" and "transparency" in _src.info
            ):
                _bg = Image.new("RGB", _src.size, (255, 255, 255))
                _bg.paste(_src, mask=_src.convert("RGBA").split()[-1])
                img0 = _bg.convert("L")
            else:
                img0 = _src.convert("L")
            blobs: List[str] = []
            try:
                t1 = pytesseract.image_to_string(
                    img0,
                    lang="chi_sim+eng",
                    config="--oem 3 --psm 6",
                )
                blobs.append(t1 or "")
            except Exception:
                pass
            img1 = img0.point(lambda x: 255 if x > 150 else 0)
            try:
                t2 = pytesseract.image_to_string(
                    img1,
                    lang="chi_sim+eng",
                    config="--oem 3 --psm 11",
                )
                blobs.append(t2 or "")
            except Exception:
                pass
            merged = "\n".join(blobs)
            return self._parse_ocr_text(merged, anchor_date=anchor_date)
        except Exception as e:
            logger.error("[manmanbuy] Tesseract OCR 失败: %s", e)
            return []

    def _ocr_paddleocr(
        self, image_path: str, anchor_date: Optional[date] = None
    ) -> List[Dict]:
        try:
            from paddleocr import PaddleOCR
            ocr = PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)
            result = ocr.ocr(image_path, cls=True)
            texts = []
            if result and result[0]:
                for line in result[0]:
                    if line and len(line) >= 2:
                        texts.append(line[1][0])
            return self._parse_ocr_text("\n".join(texts), anchor_date=anchor_date)
        except ImportError:
            return self._ocr_tesseract(image_path, anchor_date=anchor_date)
        except Exception as e:
            logger.error("[manmanbuy] PaddleOCR 失败: %s", e)
            return []

    @staticmethod
    def _strip_likely_y_axis_ticks(vals: List[float]) -> List[float]:
        """
        OCR 常把纵轴等差刻度当成数据点（如 20,40,60,…,100），真价多在数百～数千。
        若在低位且步长近似恒定，整段丢弃。
        """
        u = sorted(set(round(v, 2) for v in vals if v > 0))
        if len(u) < 3:
            return u
        mx, mn = u[-1], u[0]
        if mx > 350:
            return u
        diffs = [u[i + 1] - u[i] for i in range(len(u) - 1)]
        if not diffs or min(diffs) <= 0:
            return u
        mean_d = sum(diffs) / len(diffs)
        steady = sum(1 for d in diffs if abs(d - mean_d) <= max(2.0, mean_d * 0.45))
        if steady >= max(2, len(diffs) - 1) and mx <= 220 and mean_d >= 5:
            logger.info(
                "[manmanbuy] OCR 价格疑似纵轴刻度（约 %s～%s，步长 %.1f），已忽略",
                mn,
                mx,
                mean_d,
            )
            return []
        return u

    @staticmethod
    def _ocr_prices_synthetic_dates(
        prices: List[float],
        anchor_date: Optional[date] = None,
    ) -> List[Dict]:
        """
        OCR 常读出 Y 轴价签但读不出横轴日期。将无法配对的价格去重后，在锚点日前回溯均分（弱兜底）。
        """
        vals: List[float] = []
        for p in prices:
            try:
                fv = float(p)
            except (TypeError, ValueError):
                continue
            if 30 <= fv <= 2_000_000:
                vals.append(round(fv, 2))
        vals = ManmanbuySpider._strip_likely_y_axis_ticks(vals)
        if len(vals) < 2:
            return []
        uniq = sorted(set(vals))
        if len(uniq) < 2:
            return []
        n = len(uniq)
        span = min(380, max(14, (n - 1) * 7))
        base = anchor_date or date.today()
        out: List[Dict] = []
        for i, p in enumerate(uniq):
            if n <= 1:
                days_ago = 0
            else:
                days_ago = int(round(span * (n - 1 - i) / (n - 1)))
            di = base - timedelta(days=days_ago)
            out.append({"date": di.isoformat(), "price": p})
        logger.info(
            "[manmanbuy] OCR 未识别日期，已按 %s 个价签合成时间轴（跨度约 %s 天）",
            n,
            span,
        )
        return out

    @staticmethod
    def _parse_ocr_text(text: str, anchor_date: Optional[date] = None) -> List[Dict]:
        results = []
        year_ref = anchor_date.year if anchor_date else datetime.now().year
        price_pat = re.compile(r"[¥￥]?\s*(\d+(?:\.\d{1,2})?)\s*元?")
        date_full = re.compile(r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)")
        date_md = re.compile(r"(?<!\d)(\d{1,2})[-.](\d{1,2})(?!\d)")
        date_ymd_slash = re.compile(r"(?<!\d)(\d{4})/(\d{1,2})/(\d{1,2})(?!\d)")

        def norm_full(ds: str) -> Optional[str]:
            x = ds.replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-")
            if len(x) == 5:
                x = f"{year_ref}-{x}"
            try:
                datetime.strptime(x[:10], "%Y-%m-%d")
            except ValueError:
                return None
            s = x[:10]
            if not _is_plausible_mmb_date(s):
                return None
            return s

        prices: List[float] = []
        dates: List[str] = []
        for raw_line in text.split("\n"):
            line = raw_line.strip()
            if not line:
                continue
            for p in price_pat.findall(line):
                try:
                    fv = float(p)
                    if fv > 0:
                        prices.append(fv)
                except ValueError:
                    pass
            for m in date_full.finditer(line):
                n = norm_full(m.group(1))
                if n:
                    dates.append(n)
            for m in date_md.finditer(line):
                try:
                    ds = date(year_ref, int(m.group(1)), int(m.group(2))).isoformat()
                    if _is_plausible_mmb_date(ds):
                        dates.append(ds)
                except ValueError:
                    pass
            for m in date_ymd_slash.finditer(line):
                try:
                    ds = date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
                    if _is_plausible_mmb_date(ds):
                        dates.append(ds)
                except ValueError:
                    pass

        if prices and dates:
            for i in range(min(len(prices), len(dates))):
                results.append({"date": dates[i], "price": prices[i]})
        elif len(prices) >= 2:
            results = ManmanbuySpider._ocr_prices_synthetic_dates(
                prices, anchor_date=anchor_date,
            )
        return results

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------

    def query(self, product_name: str, product_id: str = "",
              platform: str = "jingdong", source_url: str = "",
              reference_price: Optional[float] = None) -> Dict:
        """
        查询商品历史价格（完整流程）。

        Args:
            product_name:    商品名称（用于搜索慢慢买）
            product_id:      平台商品ID（用于数据库存储）
            platform:        来源平台标识
            source_url:      原始商品URL
            reference_price: 站内商品当前价。**强烈建议传入**：用作 sanity check
                             的基准，避免慢慢买搜出的"不相关推荐"（如 10 元小商品）
                             把全错的历史数据塞进库。若不传，回退到候选自身的爆料价，
                             那种情况下 sanity 形同虚设。

        Returns:
            {
                "success": bool,
                "product_name": str,
                "product_id": str,
                "platform": str,
                "is_recommended": bool,
                "recommended_note": str,
                "matched_name": str,
                "mmb_detail_url": str,
                "prices": [{"date": "2024-01-01", "price": 199.0}, ...],
                "error": str | None
            }
        """
        result = {
            "success": False,
            "product_name": product_name,
            "product_id": product_id,
            "platform": platform,
            "is_recommended": False,
            "recommended_note": "",
            "matched_name": "",
            "mmb_detail_url": "",
            "mmb_price_updated_at": None,
            "anti_bot_challenge": False,
            "prices": [],
            "error": None,
        }

        try:
            page = self._get_page()

            # 1. 提取核心关键词
            core_kw = self.extract_core_keywords(product_name)
            logger.info("[manmanbuy] 核心关键词: %s", core_kw)

            # 2. 搜索：由"短"到"长"逐个跑完，再统一按相似度排序选 top 1。
            #    旧逻辑「凑齐 N 个候选就 break」会让 ThinkPad 等长标题第一轮搜回
            #    8 个 garbage 后立即 break，永远没机会用核心词重搜。改成全跑 +
            #    最后排序，能显著提高首选候选相关性。
            products: List[Dict] = []
            is_recommended = False
            dedup_keys = set()
            queries = self._build_search_queries(product_name, core_kw, product_id=product_id)
            logger.info("[manmanbuy] 搜索词序列: %s", " | ".join(queries))
            for q in queries:
                search = self._search(page, q)
                is_recommended = is_recommended or bool(search.get("recommended"))
                got = 0
                for p in search.get("products") or []:
                    key = ((p.get("url") or "").strip() or (p.get("title") or "").strip())[:220]
                    if not key or key in dedup_keys:
                        continue
                    dedup_keys.add(key)
                    products.append(p)
                    got += 1
                logger.info("[manmanbuy] 关键词 '%s' 新增 %s 个候选（累计 %s）", q[:40], got, len(products))

            if not products:
                result["error"] = "慢慢买未找到任何相关商品"
                return result

            # 3. 仅按相似度排序，选最高匹配候选
            for p in products:
                p["similarity"] = self.similarity(product_name, p["title"])
            products.sort(key=lambda x: float(x.get("similarity", 0) or 0), reverse=True)

            top_score = float(products[0].get("similarity", 0) or 0) if products else 0.0
            logger.info(
                "[manmanbuy] 候选最高相似度 %.4f（阈值 %.2f）: %s",
                top_score,
                _MIN_MATCH_SCORE_ACCEPT,
                (products[0].get("title") or "")[:80] if products else "(none)",
            )
            if top_score < _MIN_MATCH_SCORE_ACCEPT:
                result["matched_name"] = products[0].get("title", "")
                result["match_score"] = round(top_score, 4)
                result["error"] = (
                    f"慢慢买未匹配到与本商品足够相关的爆料"
                    f"（最高相似度 {top_score:.2f} < 阈值 {_MIN_MATCH_SCORE_ACCEPT:.2f}）"
                )
                return result

            # 4. 仅尝试最高匹配候选，避免策略过于保守导致不落地
            filtered = products[:1]
            last_err = "未能从页面或 OCR 解析到足够的历史价格点"
            best_seen = filtered[0]
            best_points = -1
            for selected in filtered:
                fallback_url = (selected.get("url") or "").strip()
                go_btn = selected.get("go_btn")
                detail_page, opened_url = self._open_detail_via_go_see(page, go_btn, fallback_url)
                if not opened_url and not fallback_url:
                    try:
                        opened_url = (detail_page.url or "").strip()
                    except Exception:
                        opened_url = ""
                if not opened_url and not fallback_url:
                    last_err = "无法进入慢慢买详情页"
                    continue

                detail_info = self._prepare_detail_page(detail_page)
                if self._is_anti_bot_challenge_page(detail_page, opened_url or fallback_url):
                    result["error"] = "慢慢买触发人机验证，请先在浏览器完成验证后重试"
                    result["anti_bot_challenge"] = True
                    return result

                matched_name = detail_info.get("title", selected.get("title", ""))
                result["matched_name"] = matched_name
                result["mmb_detail_url"] = opened_url or fallback_url
                result["match_score"] = round(float(selected.get("similarity", 0) or 0), 4)

                price_anchor: Optional[date] = None
                raw_pu = (detail_info.get("price_updated_at") or "").strip()
                if raw_pu:
                    try:
                        price_anchor = datetime.strptime(raw_pu[:10], "%Y-%m-%d").date()
                    except ValueError:
                        price_anchor = None
                anchor_year = price_anchor.year if price_anchor else None
                if price_anchor:
                    result["mmb_price_updated_at"] = price_anchor.isoformat()

                if is_recommended or float(selected.get("similarity", 0) or 0.0) < 0.8:
                    result["is_recommended"] = True
                    result["recommended_note"] = (
                        f"注意：未找到「{product_name}」的历史价格，"
                        f"以下是为您挑选的推荐商品「{matched_name}」的历史价格，仅供参考。"
                    )

                html = ""
                try:
                    html = detail_page.html or ""
                except Exception:
                    pass
                parsed_html = self.extract_prices_from_page_html(html, anchor_year=anchor_year)
                parsed_js = self.extract_prices_from_echarts_runtime(detail_page, anchor_year=anchor_year)
                parsed = self._merge_price_lists(parsed_html, parsed_js)
                if parsed_js:
                    logger.info("[manmanbuy] ECharts 运行时得到 %s 个价格点", len(parsed_js))

                ocr_pts: List[Dict] = []
                if len(parsed) < _MIN_PRICE_POINTS_STRICT:
                    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                        screenshot_path = tmp.name
                    try:
                        shot_ok = self._screenshot_chart(detail_page, screenshot_path)
                        if shot_ok:
                            img_pts = self._extract_prices_from_chart_image(
                                screenshot_path,
                                anchor_date=price_anchor,
                            )
                            ocr_pts = self._ocr_prices(screenshot_path, anchor_date=price_anchor)
                            if img_pts:
                                ocr_pts = self._merge_price_lists(img_pts, ocr_pts)
                    finally:
                        if os.path.exists(screenshot_path):
                            os.unlink(screenshot_path)

                merged = self._merge_price_lists(parsed, ocr_pts)
                merged = _snap_dates_to_price_update_anchor(merged, price_anchor)
                # sanity 基准优先使用站内商品真实价格，没传才退到候选自身爆料价。
                # 用站内参考价能拦截"慢慢买把万元 ThinkPad 匹配到 10 元小商品"这种
                # 跨数量级错配——34 个 10 元点 vs 站内参考 17000 元，ratio 0.0006，
                # 远低于 [0.3, 3.0] 区间 → 整组被 sanity 拒绝。
                ref_for_sanity = (
                    reference_price
                    if (reference_price is not None and float(reference_price) > 0)
                    else selected.get("price")
                )
                merged = _filter_points_by_reference_price(merged, ref_for_sanity)
                merged = _chart_points_sanity_check(merged, ref_for_sanity)
                n_m = len(merged)

                if n_m > best_points:
                    best_points = n_m
                    best_seen = selected
                    result["prices"] = merged

                if n_m >= _MIN_PRICE_POINTS_OK:
                    src = []
                    if parsed_html:
                        src.append("html")
                    if parsed_js:
                        src.append("echarts")
                    if ocr_pts:
                        src.append("ocr")
                    result["price_source"] = "+".join(src) if src else "merged"
                    result["success"] = True
                    logger.info("[manmanbuy] 最终入库点数: %s（来源 %s）", n_m, result["price_source"])
                    return result

                last_err = "未能从页面或 OCR 解析到足够的历史价格点"

            result["match_score"] = round(float(best_seen.get("similarity", 0) or 0), 4)
            result["error"] = last_err
            result["success"] = False

        except Exception as e:
            result["error"] = str(e)
            logger.error("[manmanbuy] 查询异常: %s", e)
        finally:
            self._close()

        return result
