"""
FastAPI 应用入口 - 发票数据提取 Web 服务
"""
import shutil
import uuid
from pathlib import Path

from fastapi import FastAPI, File, UploadFile, HTTPException, Form
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

import fitz  # PyMuPDF

from config import MAX_UPLOAD_SIZE, ALLOWED_EXTENSIONS, TEMP_DIR, BASE_DIR
from invoice_parser import parse_invoice, parse_multi_page_pdf
from excel_gen import generate_excel

app = FastAPI(title="发票数据提取工具", version="1.0.0")

# CORS 配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _validate_file(file: UploadFile) -> Path:
    """
    验证上传文件并保存到临时目录。

    Args:
        file: 上传的文件对象

    Returns:
        保存后的文件路径

    Raises:
        HTTPException: 文件验证失败时抛出
    """
    # 检查文件扩展名
    filename = file.filename or "unknown"
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件类型: {suffix}。"
                   f"支持的类型: {', '.join(ALLOWED_EXTENSIONS)}"
        )

    # 生成唯一文件名
    unique_name = f"{uuid.uuid4().hex}{suffix}"
    save_path = TEMP_DIR / unique_name

    # 保存文件（分块读取以支持大文件）
    file_size = 0
    with open(save_path, "wb") as f:
        while chunk := file.file.read(1024 * 1024):  # 1MB 分块
            file_size += len(chunk)
            if file_size > MAX_UPLOAD_SIZE:
                # 清理已保存的文件
                f.close()
                save_path.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=400,
                    detail=f"文件大小超出限制（最大 {MAX_UPLOAD_SIZE // 1024 // 1024}MB）"
                )
            f.write(chunk)

    return save_path


@app.post("/api/upload")
async def upload_invoice(file: UploadFile = File(...)):
    """
    上传单张发票文件并提取数据。

    接收 PDF 或图片格式的发票文件，调用 AI 视觉识别提取结构化数据。

    Returns:
        {
            "success": true,
            "data": { ... 发票数据 ... }
        }
    """
    try:
        # 验证并保存文件
        save_path = _validate_file(file)

        # 解析发票
        invoice_data = parse_invoice(save_path)

        # 清理临时文件
        save_path.unlink(missing_ok=True)

        return {"success": True, "data": invoice_data}

    except ValueError as e:
        # API Key 未配置等配置错误
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        # 其他错误
        raise HTTPException(status_code=500, detail=f"发票解析失败: {str(e)}")


@app.post("/api/upload-batch")
async def upload_batch_invoices(files: list[UploadFile] = File(...)):
    """
    批量上传发票文件并提取数据。

    - 多页 PDF: 每页视为一张独立发票，逐页解析
    - 单页 PDF / 图片: 整体解析
    - 逐文件解析，部分失败不影响其他文件

    Returns:
        {
            "success": true,
            "data": [ { ... }, ... ],
            "errors": [ { "file": "x.pdf", "error": "..." }, ... ],
            "total": N
        }
    """
    if not files:
        raise HTTPException(status_code=400, detail="请至少上传一个文件")

    all_invoices = []
    all_errors = []

    for file in files:
        save_path = None
        try:
            save_path = _validate_file(file)
            suffix = save_path.suffix.lower()

            if suffix == ".pdf":
                # 检查页数，多页 PDF 逐页解析
                doc = fitz.open(str(save_path))
                page_count = doc.page_count
                doc.close()

                if page_count > 1:
                    invoices = parse_multi_page_pdf(save_path)
                    for inv in invoices:
                        inv["_source_file"] = file.filename
                    all_invoices.extend(invoices)
                else:
                    invoice_data = parse_invoice(save_path)
                    invoice_data["_source_file"] = file.filename
                    all_invoices.append(invoice_data)
            else:
                invoice_data = parse_invoice(save_path)
                invoice_data["_source_file"] = file.filename
                all_invoices.append(invoice_data)

        except ValueError as e:
            all_errors.append({"file": file.filename or "unknown", "error": str(e)})
        except Exception as e:
            all_errors.append({"file": file.filename or "unknown", "error": f"解析失败: {str(e)}"})
        finally:
            if save_path is not None:
                save_path.unlink(missing_ok=True)

    return {
        "success": True,
        "data": all_invoices,
        "errors": all_errors,
        "total": len(all_invoices),
    }


@app.post("/api/export")
async def export_excel(data: str = Form(...)):
    """
    接收前端编辑后的发票数据，生成 Excel 文件并返回下载。

    Args:
        data: JSON 字符串格式的发票数据

    Returns:
        Excel 文件流（.xlsx 格式）
    """
    import json

    try:
        parsed = json.loads(data)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="无效的 JSON 数据格式")

    # 兼容单对象和数组
    if isinstance(parsed, dict):
        invoices = [parsed]
    elif isinstance(parsed, list):
        invoices = parsed
    else:
        raise HTTPException(status_code=400, detail="数据格式错误：应为对象或数组")

    try:
        excel_file = generate_excel(invoices)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Excel 生成失败: {str(e)}")

    # 生成文件名（RFC 5987 编码以支持中文）
    from urllib.parse import quote
    if len(invoices) == 1:
        invoice_number = invoices[0].get("invoice_number", "unknown")
        filename = f"发票数据_{invoice_number}.xlsx"
    else:
        filename = f"发票批量导出_{len(invoices)}张.xlsx"
    encoded_filename = quote(filename, safe="")

    return StreamingResponse(
        excel_file,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": (
                f"attachment; filename*=UTF-8''{encoded_filename}"
            )
        },
    )


@app.get("/api/health")
async def health_check():
    """健康检查接口"""
    return {"status": "ok", "service": "发票数据提取工具"}


# === 静态文件托管 ===
static_dir = BASE_DIR / "static"
static_dir.mkdir(exist_ok=True)


@app.get("/")
async def serve_index():
    """托管前端首页"""
    return FileResponse(static_dir / "index.html")


# 挂载静态文件（JS、CSS 等）
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


if __name__ == "__main__":
    import os
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
