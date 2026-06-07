"""
淘宝WOFF字体反爬解析模块
========================

淘宝使用自定义字体（WOFF格式）来混淆价格等关键数字信息。
每个商品页面可能使用不同的字体文件，字符与实际数字的映射关系隐藏在字体中。

字体反爬原理：
1. 淘宝服务端生成随机映射的自定义字体
2. 页面显示的是字体中的字形（glyph），而非真实字符
3. 例如：字体中"uniE123"这个字符看起来像"5"，但实际编码不是"5"
4. 需要解析字体文件，建立字形与真实数字的映射关系

解析流程：
1. 从页面CSS中提取字体文件URL（通常是base64编码或woff链接）
2. 下载并解析WOFF字体文件
3. 提取每个字符的字形轮廓
4. 通过OCR或轮廓比对识别真实数字
5. 建立字符编码与真实数字的映射表

依赖库：
- fonttools: 解析字体文件
- PIL/Pillow: 图像处理
- numpy: 数值计算
"""

import os
import re
import json
import base64
import hashlib
import tempfile
from io import BytesIO
from typing import Dict, List, Optional, Tuple, Any
from collections import defaultdict

# 尝试导入requests
try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False
    print("警告: requests未安装，请运行: pip install requests")

# 尝试导入字体处理库
try:
    from fontTools.ttLib import TTFont
    from fontTools.pens.recordingPen import RecordingPen
    FONTTOOLS_AVAILABLE = True
except ImportError:
    FONTTOOLS_AVAILABLE = False
    print("警告: fonttools未安装，请运行: pip install fonttools")

# 尝试导入图像处理库
try:
    from PIL import Image, ImageDraw, ImageFont
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False
    print("警告: Pillow未安装，请运行: pip install Pillow")

# 尝试导入numpy
try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    NUMPY_AVAILABLE = False


class WOFFParser:
    """
    WOFF字体文件解析器
    
    用于解析淘宝的自定义WOFF字体文件，提取字符映射关系。
    
    使用方法：
    1. 从页面提取字体URL或base64数据
    2. 调用parse_from_url或parse_from_base64解析
    3. 获取字符映射表
    4. 使用decode_text方法解码混淆文本
    """
    
    # 标准数字的字形特征（用于比对识别）
    # 这些是常见数字的轮廓特征点
    STANDARD_DIGIT_FEATURES = {
        '0': {'top_curve': True, 'bottom_curve': True, 'middle_hole': True},
        '1': {'vertical_line': True, 'top_hook': False},
        '2': {'top_curve': True, 'middle_horizontal': True, 'bottom_horizontal': True},
        '3': {'top_curve': True, 'middle_curve': True, 'bottom_curve': True},
        '4': {'vertical_line': True, 'horizontal_line': True, 'right_vertical': True},
        '5': {'top_horizontal': True, 'middle_horizontal': True, 'bottom_curve': True},
        '6': {'top_curve': True, 'middle_hole': True, 'bottom_curve': True},
        '7': {'top_horizontal': True, 'diagonal': True},
        '8': {'top_hole': True, 'bottom_hole': True},
        '9': {'top_curve': True, 'middle_hole': True, 'bottom_curve': False},
    }
    
    def __init__(self):
        """初始化字体解析器"""
        self.font = None
        self.cmap = {}  # 字符编码到字形名称的映射
        self.glyph_map = {}  # 字形名称到真实字符的映射
        self.reverse_map = {}  # 真实字符到字形编码的映射（解码用）
    
    def parse_from_url(self, font_url: str) -> bool:
        """
        从URL下载并解析字体文件
        
        参数:
            font_url: 字体文件的URL地址
            
        返回:
            是否解析成功
        """
        if not FONTTOOLS_AVAILABLE:
            print("错误: fonttools库未安装")
            return False

        if not REQUESTS_AVAILABLE:
            print("错误: requests库未安装")
            return False

        try:
            # 下载字体文件
            response = requests.get(font_url, timeout=10)
            if response.status_code != 200:
                print(f"下载字体失败: HTTP {response.status_code}")
                return False
            
            # 保存到临时文件并解析
            with tempfile.NamedTemporaryFile(suffix='.woff', delete=False) as f:
                f.write(response.content)
                temp_path = f.name
            
            result = self.parse_from_file(temp_path)
            
            # 清理临时文件
            os.unlink(temp_path)
            
            return result
            
        except Exception as e:
            print(f"解析字体URL失败: {e}")
            return False
    
    def parse_from_base64(self, base64_data: str) -> bool:
        """
        从base64编码数据解析字体
        
        淘宝有时会将字体数据直接嵌入CSS中（base64编码）
        
        参数:
            base64_data: base64编码的字体数据
            
        返回:
            是否解析成功
        """
        if not FONTTOOLS_AVAILABLE:
            print("错误: fonttools库未安装")
            return False
        
        try:
            # 移除可能的data URL前缀
            if 'base64,' in base64_data:
                base64_data = base64_data.split('base64,')[1]
            
            # 解码base64
            font_data = base64.b64decode(base64_data)
            
            # 保存到临时文件并解析
            with tempfile.NamedTemporaryFile(suffix='.woff', delete=False) as f:
                f.write(font_data)
                temp_path = f.name
            
            result = self.parse_from_file(temp_path)
            
            # 清理临时文件
            os.unlink(temp_path)
            
            return result
            
        except Exception as e:
            print(f"解析base64字体失败: {e}")
            return False
    
    def parse_from_file(self, font_path: str) -> bool:
        """
        从本地文件解析字体
        
        参数:
            font_path: 字体文件路径
            
        返回:
            是否解析成功
        """
        if not FONTTOOLS_AVAILABLE:
            print("错误: fonttools库未安装")
            return False
        
        try:
            # 使用fonttools加载字体
            self.font = TTFont(font_path)
            
            # 获取字符映射表（cmap表）
            # cmap表定义了字符编码到字形名称的映射
            self.cmap = self.font.getBestCmap()
            
            # 提取所有字形
            self._extract_glyphs()
            
            return True
            
        except Exception as e:
            print(f"解析字体文件失败: {e}")
            return False
    
    def _extract_glyphs(self):
        """
        提取字体中的所有字形信息
        
        遍历字体中的每个字形，提取其轮廓信息用于后续识别
        """
        if not self.font:
            return
        
        glyph_set = self.font.getGlyphSet()
        
        for glyph_name in glyph_set.keys():
            if glyph_name.startswith('.'):  # 跳过特殊字形
                continue
            
            try:
                # 记录字形的绘制路径
                pen = RecordingPen()
                glyph_set[glyph_name].draw(pen)
                
                # 存储字形数据
                self.glyph_map[glyph_name] = {
                    'path': pen.value,
                    'bounds': self._get_glyph_bounds(pen.value)
                }
            except Exception:
                continue
    
    def _get_glyph_bounds(self, path_data: List) -> Dict:
        """
        计算字形的边界框
        
        参数:
            path_data: 字形路径数据
            
        返回:
            包含min_x, max_x, min_y, max_y的字典
        """
        if not path_data:
            return {'min_x': 0, 'max_x': 0, 'min_y': 0, 'max_y': 0}
        
        x_coords = []
        y_coords = []
        
        for cmd in path_data:
            if cmd[0] in ['moveTo', 'lineTo']:
                x_coords.append(cmd[1][0])
                y_coords.append(cmd[1][1])
            elif cmd[0] == 'curveTo':
                # 贝塞尔曲线的控制点和终点
                for point in cmd[1]:
                    x_coords.append(point[0])
                    y_coords.append(point[1])
            elif cmd[0] == 'qCurveTo':
                # 二次贝塞尔曲线
                for point in cmd[1]:
                    if point:  # 有些点可能是None
                        x_coords.append(point[0])
                        y_coords.append(point[1])
        
        if not x_coords or not y_coords:
            return {'min_x': 0, 'max_x': 0, 'min_y': 0, 'max_y': 0}
        
        return {
            'min_x': min(x_coords),
            'max_x': max(x_coords),
            'min_y': min(y_coords),
            'max_y': max(y_coords)
        }
    
    def recognize_digits_by_ocr(self) -> Dict[str, str]:
        """
        使用OCR方法识别数字字形
        
        将每个字形渲染为图像，然后通过图像比对识别数字
        
        返回:
            字形名称到识别结果的映射
        """
        if not PIL_AVAILABLE or not self.font:
            print("错误: Pillow库未安装或字体未加载")
            return {}
        
        results = {}
        
        # 创建一个临时字体文件用于渲染
        with tempfile.NamedTemporaryFile(suffix='.woff', delete=False) as f:
            self.font.save(f.name)
            temp_font_path = f.name
        
        try:
            # 加载字体用于渲染
            pil_font = ImageFont.truetype(temp_font_path, 50)
            
            # 标准数字字体用于比对
            standard_font = ImageFont.load_default()
            
            for glyph_name, glyph_data in self.glyph_map.items():
                # 获取字形的Unicode编码
                unicode_val = self._get_unicode_from_glyph_name(glyph_name)
                if not unicode_val:
                    continue
                
                # 渲染字形为图像
                char = chr(unicode_val)
                glyph_image = self._render_char(char, pil_font)
                
                # 与标准数字进行比对
                recognized = self._compare_with_standard(glyph_image, standard_font)
                
                if recognized:
                    results[glyph_name] = recognized
                    self.reverse_map[chr(unicode_val)] = recognized
            
        finally:
            os.unlink(temp_font_path)
        
        return results
    
    def _get_unicode_from_glyph_name(self, glyph_name: str) -> Optional[int]:
        """
        从字形名称获取Unicode编码
        
        淘宝字体中字形名称通常是 "uniE123" 格式
        
        参数:
            glyph_name: 字形名称
            
        返回:
            Unicode编码值
        """
        # 检查cmap反向映射
        for code, name in self.cmap.items():
            if name == glyph_name:
                return code
        
        # 尝试从名称解析（如 "uniE123" -> 0xE123）
        if glyph_name.startswith('uni') and len(glyph_name) == 7:
            try:
                return int(glyph_name[3:], 16)
            except ValueError:
                pass
        
        return None
    
    def _render_char(self, char: str, font: ImageFont.FreeTypeFont) -> Image.Image:
        """
        将字符渲染为图像
        
        参数:
            char: 要渲染的字符
            font: PIL字体对象
            
        返回:
            渲染后的图像
        """
        # 创建白色背景图像
        image = Image.new('L', (60, 60), color=255)
        draw = ImageDraw.Draw(image)
        
        # 绘制黑色字符
        draw.text((5, 5), char, font=font, fill=0)
        
        return image
    
    def _compare_with_standard(self, glyph_image: Image.Image, 
                                standard_font: ImageFont.FreeTypeFont) -> Optional[str]:
        """
        将字形图像与标准数字进行比对
        
        参数:
            glyph_image: 待识别的字形图像
            standard_font: 标准字体
            
        返回:
            识别结果（数字字符），如果无法识别则返回None
        """
        if not NUMPY_AVAILABLE:
            return None
        
        glyph_arr = np.array(glyph_image)
        best_match = None
        best_score = 0.5  # 最小匹配阈值
        
        for digit in '0123456789':
            # 渲染标准数字
            standard_image = self._render_char(digit, standard_font)
            standard_arr = np.array(standard_image)
            
            # 计算相似度
            # 使用归一化互相关
            if glyph_arr.shape == standard_arr.shape:
                score = np.corrcoef(glyph_arr.flatten(), standard_arr.flatten())[0, 1]
            else:
                # 如果大小不同，调整后再比较
                resized = np.array(standard_image.resize(glyph_arr.shape[::-1]))
                score = np.corrcoef(glyph_arr.flatten(), resized.flatten())[0, 1]
            
            if not np.isnan(score) and score > best_score:
                best_score = score
                best_match = digit
        
        return best_match
    
    def build_mapping_from_known(self, known_pairs: Dict[str, str]) -> Dict[str, str]:
        """
        根据已知的字符对建立映射
        
        有时候可以从页面中获取一些已知的映射关系
        
        参数:
            known_pairs: 已知的 {混淆字符: 真实字符} 对
            
        返回:
            完整的映射表
        """
        self.reverse_map.update(known_pairs)
        return self.reverse_map
    
    def decode_text(self, text: str) -> str:
        """
        解码被字体混淆的文本
        
        参数:
            text: 混淆后的文本
            
        返回:
            解码后的真实文本
        """
        if not self.reverse_map:
            return text
        
        result = []
        for char in text:
            # 查找映射
            decoded = self.reverse_map.get(char, char)
            result.append(decoded)
        
        return ''.join(result)
    
    def decode_price(self, price_text: str) -> Optional[float]:
        """
        解码价格文本
        
        参数:
            price_text: 混淆的价格文本（如 "¥."）
            
        返回:
            解码后的价格数值
        """
        # 移除货币符号
        price_text = re.sub(r'[¥￥$]', '', price_text)
        
        # 解码
        decoded = self.decode_text(price_text)
        
        # 提取数字
        try:
            # 移除非数字字符（保留小数点）
            clean = re.sub(r'[^\d.]', '', decoded)
            return float(clean) if clean else None
        except ValueError:
            return None


class TaobaoFontAntiCrawler:
    """
    淘宝字体反爬综合处理类
    
    整合字体提取、解析、映射构建等功能
    """
    
    def __init__(self):
        self.font_parsers: Dict[str, WOFFParser] = {}  # 缓存已解析的字体
        self.current_parser: Optional[WOFFParser] = None
    
    def extract_font_from_html(self, html_content: str) -> Optional[str]:
        """
        从HTML页面中提取字体URL或base64数据
        
        淘宝通常在CSS中通过@font-face定义字体
        
        参数:
            html_content: HTML页面内容
            
        返回:
            字体URL或base64数据，如果未找到则返回None
        """
        # 方法1：查找woff/woff2文件URL
        url_pattern = r'url\(["\']?(https?://[^"\')]+\.woff2?)["\']?\)'
        match = re.search(url_pattern, html_content)
        if match:
            return match.group(1)
        
        # 方法2：查找base64编码的字体
        base64_pattern = r'url\(data:application/x-font-woff;base64,([A-Za-z0-9+/=]+)\)'
        match = re.search(base64_pattern, html_content)
        if match:
            return f"data:application/x-font-woff;base64,{match.group(1)}"
        
        # 方法3：查找其他格式的base64字体
        base64_pattern2 = r'url\(data:font/woff2?;base64,([A-Za-z0-9+/=]+)\)'
        match = re.search(base64_pattern2, html_content)
        if match:
            return f"data:font/woff;base64,{match.group(1)}"
        
        return None
    
    def get_parser_for_page(self, html_content: str) -> Optional[WOFFParser]:
        """
        获取适用于当前页面的字体解析器
        
        参数:
            html_content: HTML页面内容
            
        返回:
            WOFFParser实例，如果解析失败则返回None
        """
        # 提取字体数据
        font_data = self.extract_font_from_html(html_content)
        if not font_data:
            return None
        
        # 检查缓存
        cache_key = hashlib.md5(font_data.encode()).hexdigest()
        if cache_key in self.font_parsers:
            return self.font_parsers[cache_key]
        
        # 创建新解析器
        parser = WOFFParser()
        
        # 根据数据类型解析
        if font_data.startswith('http'):
            success = parser.parse_from_url(font_data)
        else:
            success = parser.parse_from_base64(font_data)
        
        if success:
            # 尝试OCR识别
            parser.recognize_digits_by_ocr()
            
            # 缓存
            self.font_parsers[cache_key] = parser
            self.current_parser = parser
            return parser
        
        return None
    
    def decode_price_from_page(self, price_element_text: str, 
                                html_content: str) -> Optional[float]:
        """
        从页面元素中解码价格
        
        参数:
            price_element_text: 价格元素的文本内容
            html_content: 完整的HTML内容（用于提取字体）
            
        返回:
            解码后的价格
        """
        parser = self.get_parser_for_page(html_content)
        if parser:
            return parser.decode_price(price_element_text)
        return None


# 使用示例
if __name__ == "__main__":
    print("=" * 60)
    print("淘宝字体反爬解析示例")
    print("=" * 60)
    
    if not FONTTOOLS_AVAILABLE:
        print("\n请先安装依赖: pip install fonttools Pillow numpy")
        exit(1)
    
    # 示例1：基本使用
    print("\n1. 基本使用流程:")
    print("-" * 40)
    print("""
    # 创建解析器
    parser = WOFFParser()
    
    # 从URL解析字体
    parser.parse_from_url("https://example.com/font.woff")
    
    # 或从base64解析
    parser.parse_from_base64("base64编码的字体数据")
    
    # 识别数字
    parser.recognize_digits_by_ocr()
    
    # 解码文本
    decoded = parser.decode_text("混淆的文本")
    """)
    
    # 示例2：集成使用
    print("\n2. 集成到爬虫中:")
    print("-" * 40)
    
    anti_crawler = TaobaoFontAntiCrawler()
    
    # 模拟HTML内容（包含base64字体）
    example_html = '''
    <style>
    @font-face {
        font-family: 'price-font';
        src: url(data:application/x-font-woff;base64,d09GRgABAAAAAA...);
    }
    .price { font-family: 'price-font'; }
    </style>
    <span class="price">¥.</span>
    '''
    
    print("模拟从HTML提取字体...")
    font_data = anti_crawler.extract_font_from_html(example_html)
    if font_data:
        print(f"找到字体数据: {font_data[:50]}...")
    else:
        print("未找到字体数据（示例HTML中的base64是截断的）")
    
    # 示例3：已知映射解码
    print("\n3. 使用已知映射解码:")
    print("-" * 40)
    
    parser = WOFFParser()
    
    # 假设我们通过其他方式（如人工识别）获得了映射
    known_mapping = {
        '\ue600': '1',
        '\ue601': '2',
        '\ue602': '3',
        '\ue603': '4',
        '\ue604': '5',
        '\ue605': '6',
        '\ue606': '7',
        '\ue607': '8',
        '\ue608': '9',
        '\ue609': '0',
    }
    
    parser.build_mapping_from_known(known_mapping)
    
    # 解码示例价格
    test_price = "\ue605\ue609\ue609.\ue608\ue601"
    decoded = parser.decode_text(test_price)
    print(f"混淆价格: {repr(test_price)}")
    print(f"解码结果: {decoded}")
    
    print("\n" + "=" * 60)
    print("提示: 实际使用时需要根据具体字体文件调整识别算法")
    print("=" * 60)

