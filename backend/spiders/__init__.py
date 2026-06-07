from .jingdong_drission_spider import JingdongDrissionSpider
from .jingdong_spider import JingdongSpider
from .jingdong_spider_fallback import JingdongSpiderWithFallback
from .pinduoduo_spider import PinduoduoSpider
from .pinduoduo_api_spider import PinduoduoAPISpider
from .pdd_spider import PDDSpiderPlaywright
from .suning_spider import SuningSpider
from .suning_spider_edge import SuningSpiderEdge
from .suning_static_spider import SuningStaticSpider
from .taobao_spider import TaobaoSpider
from .taobao_spider_enhanced import TaobaoSpiderEnhanced
from .taobao_spider_lite import TaobaoSpiderLite

try:
    from .taobao_spider_edge import TaobaoSpiderEdge
except ImportError:
    TaobaoSpiderEdge = None  # msedge.selenium_tools 未安装时降级

try:
    from .taobao_spider_v3 import TaobaoSpiderV3
except ImportError:
    TaobaoSpiderV3 = None

__all__ = [
    "TaobaoSpider",
    "TaobaoSpiderEnhanced",
    "TaobaoSpiderEdge",
    "TaobaoSpiderLite",
    "TaobaoSpiderV3",
    "JingdongSpider",
    "JingdongSpiderWithFallback",
    "JingdongDrissionSpider",
    "PinduoduoSpider",
    "PinduoduoAPISpider",
    "PDDSpiderPlaywright",
    "SuningSpider",
    "SuningStaticSpider",
    "SuningSpiderEdge",
]

