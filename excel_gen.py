"""
Excel 生成模块 - 将发票数据导出为横排格式的 Excel 文件

格式: 第 1 行 = 列标题，第 2 行起每张发票一行
"""
import io
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import (
    Alignment,
    Border,
    Font,
    PatternFill,
    Side,
)
from openpyxl.utils import get_column_letter


# === 29 列定义 ===
# (列标识, 标题文本, 数据字段, 是否金额列)
COLUMNS = [
    # 固定信息 (12 列)
    ("A", "发票类型", "invoice_type", False),
    ("B", "发票代码", "invoice_code", False),
    ("C", "发票号码", "invoice_number", False),
    ("D", "开票日期", "invoice_date", False),
    ("E", "购买方名称", "buyer_name", False),
    ("F", "购买方税号", "buyer_tax_id", False),
    ("G", "购买方地址及电话", "buyer_address", False),
    ("H", "购买方开户行及账号", "buyer_bank", False),
    ("I", "销售方名称", "seller_name", False),
    ("J", "销售方税号", "seller_tax_id", False),
    ("K", "销售方地址及电话", "seller_address", False),
    ("L", "销售方开户行及账号", "seller_bank", False),
    # 货物明细（最多 3 行展开，每行 3 字段: 名称/规格/金额）
    ("M", "货物1名称", "item1_name", False),
    ("N", "货物1规格型号", "item1_spec", False),
    ("O", "货物1金额", "item1_amount", True),
    ("P", "货物2名称", "item2_name", False),
    ("Q", "货物2规格型号", "item2_spec", False),
    ("R", "货物2金额", "item2_amount", True),
    ("S", "货物3名称", "item3_name", False),
    ("T", "货物3规格型号", "item3_spec", False),
    ("U", "货物3金额", "item3_amount", True),
    # 金额汇总 + 其他 (8 列)
    ("V", "合计金额（不含税）", "total_amount", True),
    ("W", "合计税额", "total_tax", True),
    ("X", "价税合计（小写）", "grand_total", True),
    ("Y", "价税合计（大写）", "grand_total_cn", False),
    ("Z", "备注", "remarks", False),
    ("AA", "收款人", "payee", False),
    ("AB", "复核人", "reviewer", False),
    ("AC", "开票人", "drawer", False),
]

NUM_COLS = len(COLUMNS)


def _get_invoice_row(invoice: dict) -> list:
    """
    从发票数据字典中取出一行的数据值。

    Args:
        invoice: 发票数据字典

    Returns:
        29 个值的列表，按 COLUMNS 顺序排列
    """
    items = invoice.get("items", []) if isinstance(invoice.get("items"), list) else []
    row = []

    for _, _, field, is_amount in COLUMNS:
        if field.startswith("item"):
            # 展开货物明细: item1_name, item1_spec, item1_amount 等
            try:
                idx = int(field[4]) - 1  # "item1_name" → 0
                sub_field = field[6:]     # "item1_name" → "name"
            except (ValueError, IndexError):
                row.append("")
                continue

            if idx < len(items):
                val = items[idx].get(sub_field, "")
            else:
                val = ""

            if is_amount:
                row.append(_fmt_number(val))
            else:
                row.append(str(val) if val else "")
        else:
            val = invoice.get(field, "")
            if is_amount:
                row.append(_fmt_number(val))
            else:
                row.append(str(val) if val else "")

    return row


def generate_excel(invoices: list[dict]) -> io.BytesIO:
    """
    生成横排格式的 Excel 文件。

    - 第 1 行: 列标题（蓝底白字）
    - 第 2 行起: 每张发票一行
    - 冻结表头行，启用自动筛选

    Args:
        invoices: 发票数据字典列表

    Returns:
        包含 .xlsx 文件内容的 BytesIO 对象
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "发票数据"

    # === 定义样式 ===
    header_font = Font(name="微软雅黑", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    data_font = Font(name="微软雅黑", size=10)
    data_alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    number_alignment = Alignment(horizontal="right", vertical="center")

    thin_border = Border(
        left=Side(style="thin", color="D1D5DB"),
        right=Side(style="thin", color="D1D5DB"),
        top=Side(style="thin", color="D1D5DB"),
        bottom=Side(style="thin", color="D1D5DB"),
    )

    # === 写入标题行 ===
    ws.row_dimensions[1].height = 28
    for col_idx, (_, title, _, _) in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=title)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border

    # === 写入数据行 ===
    for row_idx, invoice in enumerate(invoices, start=2):
        ws.row_dimensions[row_idx].height = 22
        row_data = _get_invoice_row(invoice)
        for col_idx, value in enumerate(row_data, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.font = data_font
            cell.border = thin_border

            # 金额列右对齐
            _, _, _, is_amount = COLUMNS[col_idx - 1]
            if is_amount:
                cell.alignment = number_alignment
            else:
                cell.alignment = data_alignment

    # === 设置列宽 ===
    col_widths = {
        "A": 14, "B": 16, "C": 14, "D": 14,           # 基本信息
        "E": 22, "F": 20, "G": 26, "H": 24,            # 购买方
        "I": 22, "J": 20, "K": 26, "L": 24,            # 销售方
        "M": 18, "N": 14, "O": 14,                     # 货物1
        "P": 18, "Q": 14, "R": 14,                     # 货物2
        "S": 18, "T": 14, "U": 14,                     # 货物3
        "V": 16, "W": 14, "X": 16, "Y": 22,            # 金额汇总
        "Z": 18, "AA": 10, "AB": 10, "AC": 10,         # 其他
    }
    for col_letter, width in col_widths.items():
        ws.column_dimensions[col_letter].width = width

    # === 冻结表头 + 自动筛选 ===
    ws.freeze_panes = "A2"
    if len(invoices) > 0:
        last_col = get_column_letter(NUM_COLS)
        ws.auto_filter.ref = f"A1:{last_col}{len(invoices) + 1}"

    # === 保存到 BytesIO ===
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    return output


def _fmt_number(value) -> str:
    """将数值格式化为 2 位小数字符串，空值返回空字符串"""
    if value is None or value == "" or value == 0:
        return ""
    try:
        return f"{float(value):.2f}"
    except (ValueError, TypeError):
        return str(value)
