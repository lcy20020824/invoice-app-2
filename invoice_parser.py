"""
发票解析模块 - 文本提取 + DeepSeek AI 结构化解析发票数据

工作流程:
  PDF: PyMuPDF 直接提取文本 → DeepSeek 解析
  图片: 暂提示用户使用 PDF 格式（大多数电子发票为 PDF）
"""
import json
import mimetypes
import socket
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF

from config import DEEPSEEK_API_KEY, DEEPSEEK_MODEL, DEEPSEEK_BASE_URL, TEMP_DIR, DEEPSEEK_FORCED_HOSTS

# === DNS 劫持绕过 ===
# 运营商可能劫持 api.deepseek.com 的 DNS 解析，导致 SSL 握手失败。
# 通过 monkey-patch socket.getaddrinfo，让 TCP 连接走到真实 IP。

_original_getaddrinfo = socket.getaddrinfo


def _patched_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    """在 DNS 解析前将域名替换为配置的真实 IP"""
    forced_ip = DEEPSEEK_FORCED_HOSTS.get(host, "")
    if forced_ip:
        host = forced_ip
    return _original_getaddrinfo(host, port, family, type, proto, flags)


socket.getaddrinfo = _patched_getaddrinfo


# 发票数据提取 Prompt（文本输入版）
INVOICE_EXTRACTION_PROMPT = """你是一个专业的中国发票数据提取助手。下面是从发票 PDF 中提取的原始文本。请仔细分析这些文本，提取所有关键信息。

请严格按照以下 JSON 格式返回提取结果（找不到的字段填空字符串 ""，金额类找不到填 0）：

{
  "invoice_number": "发票号码",
  "invoice_code": "发票代码",
  "invoice_date": "开票日期 (YYYY-MM-DD 格式)",
  "invoice_type": "发票类型 (如: 增值税专用发票, 增值税普通发票, 电子发票 等)",

  "buyer_name": "购买方名称",
  "buyer_tax_id": "购买方纳税人识别号",
  "buyer_address": "购买方地址及电话",
  "buyer_bank": "购买方开户行及账号",

  "seller_name": "销售方名称",
  "seller_tax_id": "销售方纳税人识别号",
  "seller_address": "销售方地址及电话",
  "seller_bank": "销售方开户行及账号",

  "items": [
    {
      "name": "货物或应税劳务名称",
      "spec": "规格型号",
      "unit": "单位",
      "quantity": "数量",
      "unit_price": "单价",
      "amount": "金额",
      "tax_rate": "税率",
      "tax_amount": "税额"
    }
  ],

  "total_amount": "合计金额（不含税，小写数字）",
  "total_tax": "合计税额（小写数字）",
  "grand_total": "价税合计（小写数字）",
  "grand_total_cn": "价税合计大写",

  "remarks": "备注",
  "payee": "收款人",
  "reviewer": "复核人",
  "drawer": "开票人"
}

注意事项：
1. 发票号码通常是 8 位或 10 位数字，发票代码通常是 10 位或 12 位数字
2. 纳税人识别号通常是 15、18 或 20 位字符
3. 日期格式统一为 YYYY-MM-DD
4. 所有金额保留两位小数，去掉千分位逗号
5. 税率如为 13%，请填写 "13%"
6. items 数组必须至少包含一行，多行明细逐行提取
7. 合计金额 = 各项金额之和，请验证
8. 只返回 JSON，不要包含任何其他文字说明"""


def extract_text_from_pdf(file_path: Path) -> str:
    """
    使用 PyMuPDF 从 PDF 中提取文本内容。

    Args:
        file_path: PDF 文件路径

    Returns:
        提取的文本内容
    """
    doc = fitz.open(str(file_path))
    texts = []
    for page in doc:
        text = page.get_text()
        if text.strip():
            texts.append(text.strip())
    doc.close()

    result = "\n".join(texts)
    if not result.strip():
        raise ValueError(
            "该 PDF 文件中未找到可提取的文本，可能是扫描件/图片型 PDF。\n"
            "请尝试使用 OCR 工具先将 PDF 转为可提取文本的格式。"
        )

    return result


def extract_text_per_page(file_path: Path) -> list[str]:
    """
    逐页提取 PDF 文本，每页返回一个字符串。

    Args:
        file_path: PDF 文件路径

    Returns:
        每页文本组成的列表（空页返回空字符串）
    """
    doc = fitz.open(str(file_path))
    page_texts = []
    for page in doc:
        text = page.get_text()
        page_texts.append(text.strip())
    doc.close()
    return page_texts


def parse_multi_page_pdf(file_path: Path) -> list[dict]:
    """
    解析多页 PDF，每页视为一张独立发票。

    Args:
        file_path: 多页 PDF 文件路径

    Returns:
        发票数据字典列表。解析失败的页包含 "error" 键。
    """
    page_texts = extract_text_per_page(file_path)
    results = []

    for i, text in enumerate(page_texts):
        if not text:
            results.append({"error": f"第{i + 1}页无文本内容", "_page": i + 1})
            continue

        try:
            invoice = call_deepseek_text(text)
            invoice["_page"] = i + 1
            results.append(invoice)
        except Exception as e:
            results.append({
                "error": f"第{i + 1}页解析失败: {str(e)}",
                "_page": i + 1,
            })

    return results


def extract_text_from_image(file_path: Path) -> str:
    """
    从图片中提取文本（基础版，使用 PyMuPDF）。

    Args:
        file_path: 图片文件路径

    Returns:
        提取的文本内容
    """
    # PyMuPDF 可以打开图片并尝试 OCR（需安装额外组件）
    # 对于纯图片，尝试转为 PDF 再提取
    doc = fitz.open(str(file_path))

    # 尝试直接获取文本（可能为空）
    texts = []
    for page in doc:
        text = page.get_text()
        if text.strip():
            texts.append(text.strip())
    doc.close()

    result = "\n".join(texts)
    if not result.strip():
        raise ValueError(
            "无法从该图片中提取文本。\n"
            "建议：1) 使用 PDF 格式的电子发票  2) 安装 Tesseract OCR + pytesseract"
        )

    return result


def call_deepseek_text(invoice_text: str) -> dict:
    """
    调用 DeepSeek API 对发票文本进行结构化解析。

    Args:
        invoice_text: 从发票中提取的原始文本

    Returns:
        结构化的发票数据字典
    """
    if not DEEPSEEK_API_KEY:
        raise ValueError(
            "未配置 DEEPSEEK_API_KEY！\n"
            "请编辑 .env 文件，填入你的 DeepSeek API Key。\n"
            "获取地址: https://platform.deepseek.com/"
        )

    url = f"{DEEPSEEK_BASE_URL}/v1/chat/completions"

    # 截断过长的文本（发票一般不超过 8000 字符）
    if len(invoice_text) > 12000:
        invoice_text = invoice_text[:12000] + "\n... (文本过长已截断)"

    payload = {
        "model": DEEPSEEK_MODEL,
        "max_tokens": 4096,
        "messages": [
            {
                "role": "system",
                "content": INVOICE_EXTRACTION_PROMPT,
            },
            {
                "role": "user",
                "content": f"以下是发票的原始文本内容，请提取结构化数据：\n\n{invoice_text}",
            },
        ],
    }

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"DeepSeek API 返回错误 ({e.code}): {error_body}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"网络连接失败: {e.reason}")

    # 提取响应文本
    response_text = result["choices"][0]["message"]["content"]

    # 解析 JSON（可能被 markdown 代码块包裹）
    return _parse_json_response(response_text)


def _parse_json_response(text: str) -> dict:
    """
    从 AI 响应中解析 JSON，处理可能存在的 markdown 代码块包裹。
    """
    text = text.strip()

    # 移除 markdown 代码块标记
    if text.startswith("```"):
        first_newline = text.find("\n")
        if first_newline != -1:
            text = text[first_newline + 1:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

    return json.loads(text)


def parse_invoice(file_path: Path) -> dict:
    """
    主解析函数：根据文件类型提取文本，调用 DeepSeek 结构化解析。

    Args:
        file_path: 发票文件路径（支持 PDF 和图片）

    Returns:
        解析后的发票数据字典
    """
    suffix = file_path.suffix.lower()

    # 根据文件类型提取文本
    if suffix == ".pdf":
        invoice_text = extract_text_from_pdf(file_path)
    else:
        invoice_text = extract_text_from_image(file_path)

    if not invoice_text.strip():
        raise ValueError("未能从文件中提取到任何文本内容。")

    # 调用 DeepSeek 结构化解析
    result = call_deepseek_text(invoice_text)

    return result
