"""
淘宝Sign加密算法Python实现
===========================

淘宝H5接口的sign参数生成算法，用于API请求签名。

算法原理：
1. 获取m_h5_tk（从Cookie中获取，格式为 "token_timestamp"）
2. 将token、timestamp、appKey、请求参数拼接
3. 对拼接字符串进行MD5加密
4. 返回32位小写MD5字符串

参数说明：
- token: 从Cookie的_m_h5_tk中提取，登录后获取
- t: 当前时间戳（毫秒级）
- appKey: 淘宝H5应用固定key，通常为 12574478
- data: 请求参数JSON字符串

签名公式：
sign = MD5(token + "&" + t + "&" + appKey + "&" + data)

示例：
    token = "e6a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2"
    t = "1704067200000"
    appKey = "12574478"
    data = '{"keyword":"iPhone"}'
    
    sign_str = "e6a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2&1704067200000&12574478&{\"keyword\":\"iPhone\"}"
    sign = md5(sign_str)  # 返回32位小写MD5
"""

import hashlib
import time
import json
import re
from typing import Optional, Dict, Any, Tuple
from urllib.parse import urlencode


class TaobaoSignGenerator:
    """
    淘宝Sign签名生成器
    
    用于生成淘宝H5接口请求所需的sign参数。
    淘宝使用此签名来验证请求的合法性，防止接口被恶意调用。
    
    使用流程：
    1. 首次访问淘宝页面，从响应Cookie中获取 _m_h5_tk
    2. 解析token值（格式：token_timestamp，取前半部分）
    3. 构造请求参数
    4. 调用generate_sign方法生成签名
    5. 将sign加入请求参数中发送请求
    """
    
    # 淘宝H5应用固定AppKey
    # 这个key是淘宝H5端固定的，用于标识应用来源
    APP_KEY = "12574478"
    
    # 备用AppKey（不同接口可能使用不同的key）
    APP_KEYS = {
        'h5': '12574478',      # H5端主key
        'search': '12574478',   # 搜索接口
        'detail': '12574478',   # 商品详情
        'cart': '12574478',     # 购物车
    }
    
    def __init__(self, token: Optional[str] = None):
        """
        初始化签名生成器
        
        参数:
            token: m_h5_tk的token部分，如果为None需要后续设置
        """
        self.token = token
        self._token_timestamp = None
    
    def set_token_from_cookie(self, cookie_string: str) -> bool:
        """
        从Cookie字符串中解析并设置token
        
        淘宝的_m_h5_tk Cookie格式为：token_timestamp
        例如：e6a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2_1704067200000
        
        参数:
            cookie_string: 完整的Cookie字符串
            
        返回:
            是否成功解析并设置token
        """
        # 使用正则表达式匹配 _m_h5_tk 的值
        match = re.search(r'_m_h5_tk=([^;]+)', cookie_string)
        if match:
            m_h5_tk = match.group(1)
            # 分割获取token部分
            parts = m_h5_tk.split('_')
            if len(parts) >= 1:
                self.token = parts[0]
                if len(parts) >= 2:
                    self._token_timestamp = parts[1]
                return True
        return False
    
    def set_token(self, token: str) -> None:
        """
        直接设置token值
        
        参数:
            token: m_h5_tk的token部分
        """
        self.token = token
    
    def get_timestamp(self) -> str:
        """
        获取当前时间戳（毫秒级）
        
        淘宝API要求使用毫秒级时间戳
        
        返回:
            13位毫秒级时间戳字符串
        """
        return str(int(time.time() * 1000))
    
    def _md5(self, text: str) -> str:
        """
        计算字符串的MD5哈希值
        
        参数:
            text: 待哈希的字符串
            
        返回:
            32位小写MD5哈希字符串
        """
        return hashlib.md5(text.encode('utf-8')).hexdigest()
    
    def generate_sign(self, 
                      data: Dict[str, Any], 
                      t: Optional[str] = None,
                      app_key: Optional[str] = None) -> Tuple[str, str]:
        """
        生成淘宝API签名
        
        签名算法：
        1. 将请求参数按key排序并拼接成字符串
        2. 构造签名字符串：token + "&" + timestamp + "&" + appKey + "&" + data
        3. 对签名字符串进行MD5加密
        
        参数:
            data: 请求参数字典
            t: 时间戳（毫秒），如果为None则自动生成
            app_key: AppKey，如果为None则使用默认值
            
        返回:
            (sign, timestamp) 签名和时间戳的元组
            
        异常:
            ValueError: 当token未设置时抛出
        """
        if not self.token:
            raise ValueError("Token未设置，请先调用set_token或set_token_from_cookie")
        
        # 生成或使用传入的时间戳
        timestamp = t if t else self.get_timestamp()
        
        # 使用默认或指定的AppKey
        app_key = app_key or self.APP_KEY
        
        # 将参数按key排序并拼接
        # 淘宝要求参数按字母顺序排序
        sorted_params = sorted(data.items(), key=lambda x: x[0])
        data_str = '&'.join([f'{k}={v}' for k, v in sorted_params if v is not None])
        
        # 构造签名字符串
        # 格式：token + "&" + timestamp + "&" + appKey + "&" + data
        sign_str = f"{self.token}&{timestamp}&{app_key}&{data_str}"
        
        # 计算MD5
        sign = self._md5(sign_str)
        
        return sign, timestamp
    
    def generate_sign_with_json(self,
                                 data_json: str,
                                 t: Optional[str] = None,
                                 app_key: Optional[str] = None) -> Tuple[str, str]:
        """
        使用JSON字符串生成签名
        
        某些接口的data参数是JSON字符串格式
        
        参数:
            data_json: JSON格式的请求参数
            t: 时间戳
            app_key: AppKey
            
        返回:
            (sign, timestamp) 元组
        """
        if not self.token:
            raise ValueError("Token未设置")
        
        timestamp = t if t else self.get_timestamp()
        app_key = app_key or self.APP_KEY
        
        # 直接使用JSON字符串构造签名
        sign_str = f"{self.token}&{timestamp}&{app_key}&{data_json}"
        sign = self._md5(sign_str)
        
        return sign, timestamp
    
    def build_request_params(self, 
                              api: str,
                              data: Dict[str, Any],
                              version: str = "1.0") -> Dict[str, Any]:
        """
        构建完整的请求参数（包含签名）
        
        参数:
            api: API接口名称，如 "mtop.taobao.search.search"
            data: 业务参数字典
            version: API版本，默认 "1.0"
            
        返回:
            包含签名的完整请求参数字典
        """
        # 构造标准请求参数
        request_data = {
            "api": api,
            "v": version,
            "type": "json",
            "dataType": "json",
            "timeout": "20000",
            "AntiCreep": "true",
            "AntiFlood": "true",
            "H5Request": "true",
            "data": json.dumps(data, ensure_ascii=False)
        }
        
        # 生成签名
        sign, timestamp = self.generate_sign(request_data)
        
        # 添加签名和时间戳
        request_data["sign"] = sign
        request_data["t"] = timestamp
        
        return request_data


class TaobaoTokenManager:
    """
    淘宝Token管理器
    
    用于管理m_h5_tk token的获取、刷新和存储。
    Token通常在首次访问淘宝页面时从Cookie中获取。
    """
    
    def __init__(self):
        self.token = None
        self.timestamp = None
        self.expire_time = None
    
    def extract_from_response(self, response_headers: Dict) -> bool:
        """
        从响应头中提取token
        
        参数:
            response_headers: HTTP响应头字典
            
        返回:
            是否成功提取
        """
        # 从Set-Cookie中提取
        set_cookie = response_headers.get('Set-Cookie', '')
        if not set_cookie:
            set_cookie = response_headers.get('set-cookie', '')
        
        if '_m_h5_tk' in set_cookie:
            match = re.search(r'_m_h5_tk=([^;]+)', set_cookie)
            if match:
                m_h5_tk = match.group(1)
                parts = m_h5_tk.split('_')
                if len(parts) >= 2:
                    self.token = parts[0]
                    self.timestamp = parts[1]
                    # Token通常有效期2小时
                    self.expire_time = time.time() + 7200
                    return True
        return False
    
    def is_valid(self) -> bool:
        """
        检查token是否有效（未过期）
        
        返回:
            token是否有效
        """
        if not self.token:
            return False
        if self.expire_time and time.time() > self.expire_time:
            return False
        return True
    
    def get_token(self) -> Optional[str]:
        """
        获取当前token
        
        返回:
            token字符串，如果无效则返回None
        """
        if self.is_valid():
            return self.token
        return None


# 使用示例
if __name__ == "__main__":
    # 示例1：基本使用
    print("=" * 60)
    print("淘宝Sign签名生成示例")
    print("=" * 60)
    
    # 创建签名生成器
    # token需要从淘宝Cookie中获取，这里使用示例值
    generator = TaobaoSignGenerator()
    generator.set_token("e6a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2")
    
    # 示例请求参数
    search_params = {
        "keyword": "iPhone 15",
        "pageNo": "1",
        "pageSize": "20"
    }
    
    # 生成签名
    sign, timestamp = generator.generate_sign(search_params)
    
    print(f"\n请求参数: {search_params}")
    print(f"时间戳: {timestamp}")
    print(f"签名: {sign}")
    
    # 示例2：从Cookie解析token
    print("\n" + "=" * 60)
    print("从Cookie解析Token示例")
    print("=" * 60)
    
    example_cookie = "_m_h5_tk=abc123def456_1704067200000; other_cookie=value;"
    generator2 = TaobaoSignGenerator()
    
    if generator2.set_token_from_cookie(example_cookie):
        print(f"成功解析Token: {generator2.token}")
    else:
        print("Token解析失败")
    
    # 示例3：构建完整请求参数
    print("\n" + "=" * 60)
    print("构建完整请求参数示例")
    print("=" * 60)
    
    generator3 = TaobaoSignGenerator()
    generator3.set_token("test_token_abc123")
    
    full_params = generator3.build_request_params(
        api="mtop.taobao.search.search",
        data={"keyword": "MacBook Pro"}
    )
    
    print("\n完整请求参数:")
    for key, value in full_params.items():
        print(f"  {key}: {value[:50]}..." if len(str(value)) > 50 else f"  {key}: {value}")

