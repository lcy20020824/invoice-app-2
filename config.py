"""
配置管理模块 - 读取环境变量和应用配置
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# 加载 .env 文件
load_dotenv()

# 项目根目录
BASE_DIR = Path(__file__).resolve().parent

# 临时文件目录
TEMP_DIR = BASE_DIR / "temp"
TEMP_DIR.mkdir(exist_ok=True)

# DeepSeek API 配置
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")

# DNS 劫持绕过：DeepSeek API 的真实 IP（通过 Cloudflare DNS 解析获得）
# 如果设置了此项，程序将绕过运营商 DNS 直连此 IP
DEEPSEEK_FORCED_IP = os.getenv("DEEPSEEK_FORCED_IP", "")
DEEPSEEK_FORCED_HOSTS = {
    "api.deepseek.com": DEEPSEEK_FORCED_IP or "",
}

# 上传文件限制（MB 转字节）
MAX_UPLOAD_SIZE = int(os.getenv("MAX_UPLOAD_SIZE_MB", "10")) * 1024 * 1024

# 支持的文件类型
ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"}
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/bmp",
    "image/tiff",
}
