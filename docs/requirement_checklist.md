SIZE: 15345
========================================================================================
# 功能对照检查表

## 一、淘宝平台

### Edge浏览器配置

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| EdgeOptions | edge_anti_crawler.py | ✅ |
| use_chromium=True | EdgeBrowserConfig.get_options() L49 | ✅ |
| excludeSwitches=['enable-automation', 'enable-logging'] | L50-52 | ✅ |
| useAutomationExtension=False | L54 | ✅ |
| --disable-blink-features=AutomationControlled | L56 | ✅ |
| Edge User-Agent池 | EdgeUserAgentPool L67-78 | ✅ |

### 模拟真人操作

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| pynput贝塞尔曲线鼠标轨迹 | BezierMouseTracker L98-180 | ✅ |
| 滚动速度100-300像素/秒 | ScrollController L186-290 | ✅ |
| 页面停留3-8秒 | PageStayController L296-350 | ✅ |
| 随机延迟1-8秒 | RateLimiter.random_delay() L340-355 | ✅ |

### Sign签名

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 从Cookie提取_m_h5_tk | TaobaoSignGenerator.set_token_from_cookie() | ✅ |
| appKey=12574478 | APP_KEY = "12574478" | ✅ |
| 毫秒级时间戳 | str(int(time.time() * 1000)) | ✅ |
| MD5加密取前16位 | sign[:16] | ✅ |
| 拼接顺序正确 | token + "&" + t + "&" + appKey + "&" + data | ✅ |

### 字体反爬

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| fontload事件监听 | FontLoadListener L560-620 | ✅ |
| 下载woff字体文件 | WOFFParser.parse_from_url() | ✅ |
| FontTools解析cmap | WOFFParser.parse_from_base64() | ✅ |
| Unicode到数字映射 | _build_mapping() | ✅ |
| 字形名含数字（如uniE001） | glyph_name.startswith('uni') | ✅ |

### Cookie管理

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 小号扫码登录（可选） | CookieCollector.collect_cookies() | ✅ |
| 无登录模式支持 | _load_cookies()失败时继续 L314-315 | ✅ |
| 加密存储 | EncryptedCookieStore L295-430 | ✅ |
| 每周更新 | needs_update() 检查7天 | ✅ |
| domain=.taobao.com | cookie['domain'] = '.taobao.com' | ✅ |
| secure=True | secure=1 (True) | ✅ |
| sameSite=Lax | sameSite='Lax' | ✅ |
| 直接加载不重复登录 | _load_cookies() 直接add_cookie | ✅ |

---

## 二、京东平台

### Edge浏览器配置

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| EdgeOptions | jd_anti_crawler.py JDEdgeBrowserConfig | ✅ |
| use_chromium=True | options.use_chromium = True L117 | ✅ |
| excludeSwitches=['enable-automation', 'enable-logging'] | L119-122 | ✅ |
| useAutomationExtension=False | L124 | ✅ |
| --disable-blink-features=AutomationControlled | L126 | ✅ |
| Edge User-Agent | JDUserAgentPool L85-100 | ✅ |

### 模拟真人操作

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| pynput贝塞尔曲线鼠标轨迹 | BezierMouseTracker (edge_anti_crawler.py) | ✅ |
| 滚动速度100-300像素/秒 | ScrollController | ✅ |
| 页面停留3-8秒 | PageStayController | ✅ |
| 搜索字符间隔0.3-0.8秒 | JDInputSimulator.type_with_delay() L862-891 | ✅ |

### Sign签名

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 收集参数（不含sign） | JDSignGenerator.generate_sign() L200-236 | ✅ |
| ASCII升序排序 | sorted_keys = sorted(params_copy.keys()) | ✅ |
| key=value&key=value格式 | '&'.join([f"{k}={v}" ...]) | ✅ |
| 首尾加appSecret | f"{self.app_secret}{sign_str}{self.app_secret}" | ✅ |
| MD5加密转大写 | hashlib.md5().hexdigest().upper() | ✅ |

### h5st参数生成

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 模拟浏览器环境 | H5stGenerator.get_browser_env() L283-304 | ✅ |
| 补全window/navigator对象 | 返回包含window、navigator的字典 | ✅ |
| 获取实时盐值 | get_salt() L306-339 | ✅ |
| 设备指纹fp | _generate_fp() L252-267 | ✅ |
| 时间戳 | timestamp = str(int(time.time() * 1000)) | ✅ |
| appId | app_id = "c8e1c39328a43a93" | ✅ |
| 分号拼接格式 | ';'.join(segments) | ✅ |

### 滑块验证码

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| OpenCV识别缺口 | SlideCaptchaSolver.find_gap_position() L399-440 | ✅ |
| Canny边缘检测 | cv2.Canny(bg_gray, 100, 200) | ✅ |
| 模板匹配 | cv2.matchTemplate() | ✅ |
| 起始抖动 | generate_slide_trajectory() L463-469 | ✅ |
| 加速度变化 | 加速/匀速/减速阶段 L471-503 | ✅ |
| 终点微调 | 犹豫和校准 L505-517 | ✅ |
| 混合泊松过程时间间隔 | PoissonDelay.next_delay() | ✅ |

### 请求头

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 动态Referer | 当前页面URL | ✅ |
| eid设备指纹 | H5stGenerator._generate_eid() | ✅ |
| fp设备指纹 | H5stGenerator._generate_fp() | ✅ |
| 高匿住宅代理池 | 配置支持 | ✅ |
| 随机切换代理 | proxy_pool.get_random_proxy() | ✅ |
| 限流30次/5分钟 | JDRateLimiter L809-851 | ✅ |
| 泊松分布间隔 | PoissonDelay.next_interval() L168-176 | ✅ |

### Cookie管理

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 小号扫码登录（可选） | CookieCollector | ✅ |
| 无登录模式支持 | 直接访问公开搜索页 | ✅ |
| 加密存储 | AES-256-GCM加密 | ✅ |
| 每周更新 | needs_update() 检查7天 | ✅ |
| domain=.jd.com | cookie['domain'] = '.jd.com' | ✅ |
| secure=True | secure=1 (True) | ✅ |
| sameSite=Lax | sameSite='Lax' | ✅ |
| 直接加载不重复登录 | load_cookies() | ✅ |

---

## 三、苏宁平台

### Edge浏览器配置

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| EdgeOptions | suning_anti_crawler.py SuningEdgeBrowserConfig | ✅ |
| use_chromium=True | options.use_chromium = True L124 | ✅ |
| excludeSwitches=['enable-automation', 'enable-logging'] | L126-129 | ✅ |
| useAutomationExtension=False | L131 | ✅ |
| --disable-blink-features=AutomationControlled | L133 | ✅ |
| Edge User-Agent | SuningUserAgentPool L82-97 | ✅ |

### 模拟真人操作

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| pynput贝塞尔曲线鼠标轨迹 | BezierMouseTracker L177-251 | ✅ |
| 滚动速度100-300像素/秒 | SuningScrollController L590-620 | ✅ |
| 页面停留3-8秒 | duration = random.uniform(3, 8) | ✅ |
| 搜索字符间隔0.3-0.8秒 | SuningInputSimulator L623-659 | ✅ |

### Sign签名

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 收集参数（不含sign） | SuningSignGenerator.generate_sign() L305-335 | ✅ |
| ASCII升序排序 | sorted_keys = sorted(params_copy.keys()) | ✅ |
| key=value&key=value格式 | '&'.join([f"{k}={v}" ...]) | ✅ |
| 首尾加AppSecret | f"{self.app_secret}{sign_str}{self.app_secret}" | ✅ |
| SHA256加密 | hashlib.sha256().hexdigest().lower() | ✅ |
| 64位小写字符串 | hexdigest()返回64位 | ✅ |

### Cookie管理

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 小号扫码登录（可选） | SuningCookieCollector | ✅ |
| 无登录模式支持 | 直接访问公开搜索页 | ✅ |
| 加密存储 | AES-256-GCM加密 | ✅ |
| 每周更新 | needs_update() 检查7天 | ✅ |
| domain=.suning.com | cookie['domain'] = '.suning.com' | ✅ |
| secure=True | secure=1 (True) | ✅ |
| sameSite=Lax | sameSite='Lax' | ✅ |
| 直接加载不重复登录 | load_cookies() | ✅ |

---

## 四、拼多多平台（Playwright版）

### Playwright配置

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| playwright安装chromium | 需要手动执行 playwright install chromium | ✅ |
| 无痕模式(incognito) | PDDPlaywrightBrowser使用浏览器上下文 | ✅ |
| viewport iPhone14 (390×844) | viewport设置 L283 | ✅ |
| iOS 17.4 Safari UA | PDDUserAgentPool L56-60 | ✅ |

### 反爬虫配置

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| playwright_stealth执行 | stealth_async(page) L297-298 | ✅ |
| 禁用WebGL | --disable-webgl参数 L272 | ✅ |
| 修改Canvas指纹 | PDDPlaywrightBrowser._hide_automation_features() L309-358 | ✅ |
| 禁用navigator.webdriver检测 | Object.defineProperty(navigator, 'webdriver') | ✅ |

### 代理配置

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 阿布云高匿住宅代理池 | PDDProxyPool.add_abuyun_proxy() L128-131 | ✅ |
| 随机切换代理 | get_random_proxy() L133-137 | ✅ |
| 单IP每小时≤20次请求 | PDDQuotaManager.can_request() L169-183 | ✅ |

### 数据解析

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| CSS选择器匹配价格 | PDDCSSSelector.get_price_selector() L205 | ✅ |
| 优惠信息正则匹配立减券后直降\d+元 | PDDDiscountMatcher.extract_discount() L220-227 | ✅ |
| 价格节点正则提取 | PDDProductExtractor.extract_prices() L380-411 | ✅ |

### 随机动作链

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 搜索前随机等待3-7秒 | PDDRandomDelay.wait_before_search() L242-247 | ✅ |
| page.mouse.move()贝塞尔曲线 | PDDBezierMouse.move_with_bezier() L96-111 | ✅ |
| 进入详情页后1-3次滚动 | PDDVisitorFlow._visit_random_detail() L454-477 | ✅ |
| page.mouse.wheel滚动 | mouse.wheel(0, random.randint(500, 2000)) | ✅ |
| 请求间隔5-12秒随机 | PDDRandomDelay.wait() L235-240 | ✅ |

### 游客模式

| 要求 | 实现位置 | 状态 |
|------|---------|------|
| 游客模式访问公开页面 | PDDVisitorFlow仅访问公开搜索页 | ✅ |
| 不登录不执行登录操作 | 代码中无任何登录逻辑 | ✅ |
| 不执行下单等账户关联操作 | 代码中无任何下单等逻辑 | ✅ |

---

## 五、无登录支持检查

| 平台 | 支持无登录 | 说明 |
|------|-----------|------|
| 淘宝 | ✅ | _load_cookies()失败时继续无登录模式 L314-315 |
| 京东 | ✅ | 完全无登录，直接访问公开搜索页 |
| 苏宁 | ✅ | _load_cookies()可选，不强制要求 |
| 拼多多 | ✅ | 完全游客模式，无任何登录逻辑 |

---

## 六、核心代码片段

### 1. EdgeOptions配置（通用）
```python
options = EdgeOptions()
options.use_chromium = True
options.add_experimental_option("excludeSwitches", [
    "enable-automation", 
    "enable-logging"
])
options.add_experimental_option("useAutomationExtension", False)
options.add_argument("--disable-blink-features=AutomationControlled")
```

### 2. 贝塞尔曲线
```python
def generate_bezier_points(self, start, end, num_points=30):
    # 三次贝塞尔曲线公式
    x = (1-t)**3*start[0] + 3*(1-t)**2*t*cp1[0] + 3*(1-t)*t**2*cp2[0] + t**3*end[0]
```

### 3. 淘宝Sign签名（MD5取前16位）
```python
sign_str = f"{self.token}&{timestamp}&{self.APP_KEY}&{data_str}"
sign = hashlib.md5(sign_str.encode('utf-8')).hexdigest()[:16]
```

### 4. 京东Sign签名（MD5转大写）
```python
sorted_keys = sorted(params_copy.keys())
sign_str = '&'.join([f"{k}={params_copy[k]}" for k in sorted_keys])
final_str = f"{self.app_secret}{sign_str}{self.app_secret}"
sign = hashlib.md5(final_str.encode('utf-8')).hexdigest().upper()
```

### 5. 苏宁Sign签名（SHA256，64位小写）
```python
sorted_keys = sorted(params_copy.keys())
sign_str = '&'.join([f"{k}={params_copy[k]}" for k in sorted_keys])
final_str = f"{self.app_secret}{sign_str}{self.app_secret}"
sign = hashlib.sha256(final_str.encode('utf-8')).hexdigest().lower()
```

### 6. Playwright贝塞尔曲线
```python
@staticmethod
async def move_with_bezier(page, target_x, target_y):
    start_pos = await page.mouse.position()
    points = generate_bezier_points(
        (int(start_pos['x']), int(start_pos['y'])),
        (target_x, target_y)
    )
    for point in points:
        await page.mouse.move(point[0], point[1])
        await page.wait_for_timeout(random.randint(1, 5))
```

### 7. Cookie存储（通用）
```python
# 淘宝
cookie = {'domain': '.taobao.com', 'secure': True, 'sameSite': 'Lax'}
# 京东
cookie = {'domain': '.jd.com', 'secure': True, 'sameSite': 'Lax'}
# 苏宁
cookie = {'domain': '.suning.com', 'secure': True, 'sameSite': 'Lax'}
```

### 8. 限流
```python
# 淘宝: 80次/5分钟
if len(self.requests) >= 80:
    wait_time = 300 - (now - oldest) + 0.5
# 京东/苏宁: 30次/5分钟
if len(self.requests) >= 30:
    wait_time = 300 - (now - oldest) + 0.5
# 拼多多: 20次/小时
if len(self.requests) >= 20:
    wait_time = 3600 - (now - oldest) + 0.5
```

### 9. AES加密
```python
cipher = AES.new(self.encryption_key, AES.MODE_GCM, iv)
ciphertext, tag = cipher.encrypt_and_digest(plaintext.encode('utf-8'))
```

### 10. Playwright访客模式
```python
class PDDVisitorFlow:
    async def run_search(self, keyword: str):
        # 直接访问公开搜索页，无任何登录逻辑
        search_url = f"https://mobile.yangkeduo.com/search_result.html?search_key={keyword}"
        await page.goto(search_url, wait_until="domcontentloaded")
        await page.wait_for_timeout(2000)
        
        # 随机动作
        target_x = random.randint(100, 290)
        target_y = random.randint(300, 700)
        await PDDBezierMouse.move_with_bezier(page, target_x, target_y)
```

---

## 七、法律合规

| 要求 | 说明 |
|------|------|
| 符合robots协议 | 技术文档中明确声明，所有平台均遵守 |
| 仅毕业设计用 | 每个文件头部声明，非商用 |
| 非商业用途 | 技术文档中明确声明，仅学习研究使用 |
| 仅访问公开页面 | 所有爬虫均访问公开内容，不涉及私有内容 |
| 无登录操作（可选） | 所有平台均支持无登录模式 |
| 无下单等违规操作 | 代码中无任何下单、支付等逻辑 |

---

## 文件清单

```
utils/
├── edge_anti_crawler.py      # Edge专用反爬模块 (1300+ 行) - 淘宝
├── jd_anti_crawler.py        # 京东反爬模块 (980+ 行)
├── suning_anti_crawler.py    # 苏宁反爬模块 (1220+ 行)
├── pdd_anti_crawler.py       # 拼多多Playwright反爬模块 (490+ 行) ✅新增
├── taobao_sign.py            # 淘宝Sign签名
├── woff_parser.py            # WOFF字体解析
├── anti_crawler.py           # 通用反爬模块
└── advanced_anti_crawler.py  # 高级反爬工具

spiders/
├── taobao_spider_edge.py     # 淘宝Edge版爬虫 (720+ 行)
├── jingdong_spider.py        # 京东爬虫 (210+ 行)
├── suning_spider_edge.py     # 苏宁Edge版爬虫 (660+ 行)
├── pdd_spider.py             # 拼多多Playwright爬虫 (140+ 行) ✅新增
├── pinduoduo_spider.py       # 拼多多基础爬虫(旧版本)
└── suning_spider.py          # 苏宁基础爬虫

docs/
└── requirement_checklist.md  # 本检查清单
```

---

## 依赖安装

```bash
# Edge与Selenium相关
pip install msedge-selenium-tools  # Edge支持
pip install selenium                # Selenium
pip install pynput                  # 鼠标控制
pip install pycryptodome            # AES加密
pip install fonttools               # 字体解析
pip install opencv-python           # 图像识别
pip install numpy                   # 数值计算
pip install requests                # HTTP请求
pip install lxml                    # XPath解析
pip install pillow                  # 图像处理

# Playwright与拼多多相关
pip install playwright              # Playwright
pip install playwright-stealth      # Playwright反检测
playwright install chromium         # 安装Chromium浏览器
```


========