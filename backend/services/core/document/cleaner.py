"""
文本清洗器
清理文档解析后的文本，去除噪声和格式问题
"""

import re
from typing import Optional, Dict, Any


class TextCleaner:
    """
    文本清洗器
    处理 OCR 错误、多余空格、特殊字符等问题
    """

    def clean(self, text: str, options: Optional[Dict[str, Any]] = None) -> str:
        """
        清洗文本

        Args:
            text: 原始文本
            options: 清洗选项
                - remove_page_numbers: 是否移除页码（默认 True）
                - remove_headers_footers: 是否移除页眉页脚（默认 True）
                - normalize_whitespace: 是否规范化空白（默认 True）
                - remove_control_chars: 是否移除控制字符（默认 True）
                - fix_common_ocr_errors: 是否修复常见 OCR 错误（默认 False）
                - min_line_length: 最小行长度（小于此长度的行可能被移除，默认 0）

        Returns:
            清洗后的文本
        """
        if not text:
            return ""

        options = options or {}

        # 默认选项
        remove_page_numbers = options.get('remove_page_numbers', True)
        remove_headers_footers = options.get('remove_headers_footers', True)
        normalize_whitespace = options.get('normalize_whitespace', True)
        remove_control_chars = options.get('remove_control_chars', True)
        fix_common_ocr_errors = options.get('fix_common_ocr_errors', False)
        min_line_length = options.get('min_line_length', 0)

        # 1. 移除控制字符
        if remove_control_chars:
            text = self._remove_control_chars(text)

        # 2. 移除页眉页脚
        if remove_headers_footers:
            text = self._remove_headers_footers(text)

        # 3. 移除页码
        if remove_page_numbers:
            text = self._remove_page_numbers(text)

        # 4. 规范化空白
        if normalize_whitespace:
            text = self._normalize_whitespace(text)

        # 5. 修复 OCR 错误
        if fix_common_ocr_errors:
            text = self._fix_ocr_errors(text)

        # 6. 移除过短的行
        if min_line_length > 0:
            text = self._remove_short_lines(text, min_line_length)

        # 7. 通用清理
        text = self._general_clean(text)

        return text.strip()

    def _remove_control_chars(self, text: str) -> str:
        """
        移除控制字符

        Args:
            text: 原始文本

        Returns:
            处理后的文本
        """
        # 保留换行、制表符等必要空白，移除其他控制字符
        return ''.join(char for char in text if ord(char) >= 32 or char in '\n\t\r')

    def _remove_headers_footers(self, text: str) -> str:
        """
        移除页眉页脚
        启发式方法：移除重复出现的短行

        Args:
            text: 原始文本

        Returns:
            处理后的文本
        """
        lines = text.split('\n')
        cleaned_lines = []

        # 统计行出现次数（用于识别重复的页眉页脚）
        line_counts = {}
        for line in lines:
            stripped = line.strip()
            if 0 < len(stripped) < 50:  # 页眉页脚通常较短
                line_counts[stripped] = line_counts.get(stripped, 0) + 1

        # 找出可能重复的页眉页脚
        repeated_lines = {line for line, count in line_counts.items() if count > 2}

        for line in lines:
            stripped = line.strip()
            # 如果行被标记为重复且较短，跳过
            if stripped in repeated_lines and len(stripped) < 30:
                continue
            cleaned_lines.append(line)

        return '\n'.join(cleaned_lines)

    def _remove_page_numbers(self, text: str) -> str:
        """
        移除页码
        匹配常见的页码格式

        Args:
            text: 原始文本

        Returns:
            处理后的文本
        """
        # 页码模式
        page_patterns = [
            r'^\s*第\s*\d+\s*页\s*$',  # 第 N 页
            r'^\s*Page\s+\d+\s*$',  # Page N
            r'^\s*-\s*\d+\s*-\s*$',  # - N -
            r'^\s*\d+\s*/\s*\d+\s*$',  # N / M
            r'^\s*\d+\s*$',  # 单独的数字（在行首或行尾）
        ]

        lines = text.split('\n')
        cleaned_lines = []

        for line in lines:
            stripped = line.strip()
            is_page_number = False

            for pattern in page_patterns:
                if re.match(pattern, stripped, re.IGNORECASE):
                    is_page_number = True
                    break

            if not is_page_number:
                cleaned_lines.append(line)

        return '\n'.join(cleaned_lines)

    def _normalize_whitespace(self, text: str) -> str:
        """
        规范化空白字符

        Args:
            text: 原始文本

        Returns:
            处理后的文本
        """
        # 将多个空格替换为单个空格
        text = re.sub(r' +', ' ', text)
        # 将多个换行替换为两个换行（段落分隔）
        text = re.sub(r'\n\n+', '\n\n', text)
        # 移除行首行尾空格
        text = '\n'.join(line.strip() for line in text.split('\n'))
        return text

    def _fix_ocr_errors(self, text: str) -> str:
        """
        修复常见 OCR 错误
        注意：这是一个启发式方法，可能引入新的错误

        Args:
            text: 原始文本

        Returns:
            处理后的文本
        """
        # 数字上下文中的字母O替换为0
        # 例如：2O25 -> 2025
        text = re.sub(r'(\d)O(\d)', r'\g<1>0\g<2>', text)
        text = re.sub(r'(\d)l(\d)', r'\g<1>1\g<2>', text)

        # 修复常见的字符粘连
        text = re.sub(r'([a-zA-Z])\1{2,}', r'\1\1', text)  # 重复字符最多保留2个

        return text

    def _remove_short_lines(self, text: str, min_length: int) -> str:
        """
        移除过短的行

        Args:
            text: 原始文本
            min_length: 最小行长度

        Returns:
            处理后的文本
        """
        lines = text.split('\n')
        cleaned_lines = []

        for line in lines:
            if len(line.strip()) >= min_length or not line.strip():
                cleaned_lines.append(line)

        return '\n'.join(cleaned_lines)

    def _general_clean(self, text: str) -> str:
        """
        通用清理

        Args:
            text: 原始文本

        Returns:
            处理后的文本
        """
        # 移除零宽字符
        text = text.replace('\u200b', '')  # 零宽空格
        text = text.replace('\ufeff', '')  # BOM

        # 修复中文标点前的空格
        text = re.sub(r' ([，。！？、；：""''（）【】])', r'\1', text)

        # 修复中文标点后缺少空格（英文后）
        text = re.sub(r'([，。！？、；：])([a-zA-Z])', r'\1 \2', text)

        # 移除孤立的中文标点行
        lines = text.split('\n')
        cleaned_lines = []
        for line in lines:
            stripped = line.strip()
            # 如果一行只有标点符号，跳过
            if stripped and not re.search(r'[\u4e00-\u9fa5a-zA-Z0-9]', stripped):
                continue
            cleaned_lines.append(line)

        return '\n'.join(cleaned_lines)

    @staticmethod
    def is_meaningful(text: str, min_length: int = 10) -> bool:
        """
        判断文本是否有意义（不仅仅是噪声）

        Args:
            text: 文本
            min_length: 最小长度

        Returns:
            是否有意义
        """
        if not text or len(text.strip()) < min_length:
            return False

        # 检查是否包含足够的实际内容（中文或英文单词）
        content_chars = len(re.findall(r'[\u4e00-\u9fa5a-zA-Z]', text))
        if content_chars < min_length / 2:
            return False

        return True
