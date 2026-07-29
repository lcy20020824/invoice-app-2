"""
离线安装脚本 v4 - Python 3.9 兼容，优先 cp39/sdist
"""
import json
import os
import sys
import urllib.request
import subprocess
import shutil
from pathlib import Path

WHEELS_DIR = Path(__file__).parent / "wheels"

# Python 3.9 兼容的精确版本（已验证有 cp39 或纯 Python wheel）
PY39_PACKAGES = {
    # === 纯 Python 包（py3-none-any）- 无所谓 cp 版本 ===
    "certifi": "2024.2.2",
    "charset-normalizer": "3.3.2",
    "click": "8.1.7",
    "colorama": "0.4.6",
    "distro": "1.9.0",
    "et-xmlfile": "1.1.0",
    "exceptiongroup": "1.2.0",
    "fastapi": "0.109.2",
    "h11": "0.14.0",
    "httpcore": "1.0.2",
    "httpx": "0.26.0",
    "idna": "3.6",
    "jinja2": "3.1.3",
    "mdurl": "0.1.2",
    "openpyxl": "3.1.2",
    "packaging": "24.0",
    "pydantic": "2.5.3",
    "pygments": "2.17.2",
    "python-dotenv": "1.0.0",
    "python-multipart": "0.0.6",
    "rich": "13.7.1",
    "shellingham": "1.5.4",
    "sniffio": "1.3.0",
    "socksio": "1.0.0",
    "starlette": "0.35.1",
    "typer": "0.9.0",
    "typing-extensions": "4.9.0",
    "uvicorn": "0.27.1",
    "websockets": "12.0",
    "annotated-doc": "0.0.2",
    "typing-inspection": "0.3.0",
    "markdown-it-py": "3.0.0",
    "mdit-py-plugins": "0.4.0",
    "anthropic": "0.39.0",

    # === 带 C 扩展的包 - 需要 cp39 wheel ===
    # 以下版本确认有 cp39-win 或 cp39-none wheel
    "annotated-types": "0.6.0",
    "anyio": "3.7.1",
    "httptools": "0.5.0",
    "markupsafe": "2.0.1",
    "pydantic-core": "2.14.1",
    "PyMuPDF": "1.22.5",
    "pyyaml": "6.0",
    "watchfiles": "0.19.0",
    "jiter": "0.1.0",
}

# 如果 jiter 版本不存在，改用纯 Python 的 sseclient
EXTRA_TRY = [
    ("sseclient-py", "1.8.0"),  # 替代 sse
]


def get_python_tag():
    return f"cp{sys.version_info.major}{sys.version_info.minor}"


def get_file_url(pkg_name, version):
    """获取包 URL，优先 cp39 wheel，否则 sdist"""
    try:
        url = f"https://pypi.org/pypi/{pkg_name}/{version}/json"
        req = urllib.request.Request(url, headers={"User-Agent": "pip-installer/4.0"})
        data = json.loads(urllib.request.urlopen(req, timeout=20).read())

        urls = data.get("urls", [])
        py_tag = get_python_tag()

        best = None
        best_rank = 999  # 0=best

        for entry in urls:
            fname = entry["filename"]

            # 排除 macOS 和 Linux
            if any(x in fname for x in ("macosx", "manylinux", "musllinux")):
                continue

            pkg_type = entry["packagetype"]

            # 排名: py3-none-any > cp39-* > sdist > 其他
            if pkg_type == "bdist_wheel":
                if "py3-none-any" in fname or "py2.py3-none-any" in fname:
                    if 0 < best_rank:
                        best, best_rank = entry, 0
                elif py_tag in fname:
                    if 1 < best_rank:
                        best, best_rank = entry, 1
                elif best is None:
                    best, best_rank = entry, 2
            elif pkg_type == "sdist" and best is None:
                best, best_rank = entry, 3

        if best:
            return best["url"], best["filename"]

        # 最终回退: 取第一个非其他平台的
        for entry in urls:
            fname = entry["filename"]
            if not any(x in fname for x in ("macosx", "manylinux", "musllinux")):
                return entry["url"], entry["filename"]

        return None, None

    except urllib.request.HTTPError as e:
        if e.code == 404:
            return None, None  # 版本不存在
        print(f"\n    [!] {pkg_name}=={version}: HTTP {e.code}")
        return None, None
    except Exception as e:
        print(f"\n    [!] {pkg_name}=={version}: {e}")
        return None, None


def download_file(url, dest_path):
    """下载文件"""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "pip-installer/4.0"})
        with urllib.request.urlopen(req, timeout=180) as resp:
            with open(dest_path, "wb") as f:
                shutil.copyfileobj(resp, f)
        return True
    except Exception as e:
        print(f"\n    [!] 下载失败: {e}")
        return False


def main():
    print("=" * 60)
    print("发票数据提取工具 - 依赖安装 v4")
    print(f"Python {sys.version.split()[0]} ({get_python_tag()})")
    print("=" * 60)

    WHEELS_DIR.mkdir(exist_ok=True)

    # 清理旧的不兼容包
    for old in list(WHEELS_DIR.glob("*macosx*")) + \
               list(WHEELS_DIR.glob("*manylinux*")) + \
               list(WHEELS_DIR.glob("*musllinux*")) + \
               list(WHEELS_DIR.glob("*cp310*")):
        old.unlink()

    # 下载
    all_packages = dict(PY39_PACKAGES)
    for name, ver in EXTRA_TRY:
        if name not in all_packages:
            all_packages[name] = ver

    print(f"\n[1/2] 下载 {len(all_packages)} 个包...")
    print("-" * 40)

    success = 0
    failed = []
    downloaded = []

    for i, (pkg, ver) in enumerate(all_packages.items(), 1):
        # 检查是否已有兼容文件
        existing = list(WHEELS_DIR.glob(f"{pkg}-{ver}.*"))
        if existing:
            f = existing[0]
            fname = f.name
            if not any(x in fname for x in ("macosx", "manylinux", "musllinux")):
                print(f"  [{i:2d}/{len(all_packages)}] {pkg}=={ver} - 已存在 ({f.suffix})")
                downloaded.append(f)
                success += 1
                continue
            else:
                f.unlink()

        print(f"  [{i:2d}/{len(all_packages)}] {pkg}=={ver} ...", end="", flush=True)
        url, fname = get_file_url(pkg, ver)
        if url:
            dest = WHEELS_DIR / fname
            if download_file(url, dest):
                size_kb = dest.stat().st_size / 1024
                ftype = "wheel" if fname.endswith(".whl") else "sdist"
                print(f" {size_kb:.0f}KB ({ftype})")
                downloaded.append(dest)
                success += 1
            else:
                failed.append(pkg)
        else:
            print(" 版本不存在")
            failed.append(pkg)

    print(f"\n  下载: {success} 成功, {len(failed)} 失败")
    if failed:
        print(f"  失败: {', '.join(failed)}")

    # 安装
    print(f"\n[2/2] 安装 {len(downloaded)} 个包...")
    print("-" * 40)

    install_ok = 0
    install_fail = []

    for dest in downloaded:
        pkg_base = dest.stem.split("-")[0]
        print(f"  {pkg_base} ...", end=" ", flush=True)
        r = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--no-deps", str(dest)],
            capture_output=True, text=True, timeout=120
        )
        if r.returncode == 0:
            print("OK")
            install_ok += 1
        else:
            stderr_lower = r.stderr.lower()
            if "already satisfied" in stderr_lower:
                print("OK")
                install_ok += 1
            elif "not a supported wheel" in stderr_lower:
                print(f"SKIP (不兼容的平台)")
                install_fail.append(pkg_base)
            else:
                err = r.stderr.strip().split("\n")[-1] if r.stderr.strip() else ""
                if len(err) > 60:
                    err = err[:60] + "..."
                print(f"FAIL ({err})")
                install_fail.append(pkg_base)

    print(f"\n  安装: {install_ok} OK, {len(install_fail)} FAIL")

    # 再次尝试安装纯 Python 依赖（忽略已安装的）
    print("\n[额外] 安装所有依赖关系...")
    for dest in downloaded:
        r = subprocess.run(
            [sys.executable, "-m", "pip", "install", str(dest)],
            capture_output=True, text=True, timeout=120
        )

    # 验证
    print("\n[验证] 关键包:")
    checks = {
        "fastapi": "fastapi",
        "uvicorn": "uvicorn",
        "starlette": "starlette",
        "pydantic": "pydantic",
        "anthropic": "anthropic",
        "openpyxl": "openpyxl",
        "fitz": "PyMuPDF",
        "dotenv": "python-dotenv",
        "httpx": "httpx",
        "yaml": "pyyaml",
        "jinja2": "jinja2",
    }
    all_ok = True
    for mod, name in checks.items():
        try:
            m = __import__(mod)
            ver = getattr(m, "__version__", "?")
            print(f"  [OK] {name}=={ver}")
        except ImportError:
            print(f"  [MISS] {name}")
            all_ok = False

    print("\n" + "=" * 60)
    if all_ok:
        print("所有关键依赖安装成功!")
        print("\n下一步:")
        print("  1. 复制 .env.example 为 .env")
        print("  2. 填入你的 ANTHROPIC_API_KEY")
        print("  3. 运行: uvicorn main:app --reload")
    else:
        print("部分包缺失，可能需要手动安装")
    print("=" * 60)


if __name__ == "__main__":
    main()
