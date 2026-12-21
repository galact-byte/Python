"""报告助手的本地启动入口，不自动安装依赖。"""

import importlib
from pathlib import Path
import runpy
import sys


ROOT = Path(__file__).resolve().parent


def check_python():
    if sys.version_info < (3, 10):
        raise RuntimeError("需要 Python 3.10 或更高版本。")
    print(f"[OK] Python {sys.version.split()[0]}", flush=True)


def check_dependencies():
    missing = []
    for module, package in (
        ("PyQt6.QtWidgets", "PyQt6"),
        ("openpyxl", "openpyxl"),
        ("lxml.etree", "lxml"),
    ):
        try:
            importlib.import_module(module)
        except ImportError:
            missing.append(package)
    if missing:
        raise RuntimeError(
            "缺少依赖：" + "、".join(missing)
            + f'\n请在终端执行："{sys.executable}" -m pip install '
            + " ".join(missing)
        )
    print("[OK] 运行依赖齐全", flush=True)


def start_app():
    for name in ("汇总模板.docx", "主机模板.docx", "Web模板.docx"):
        if not (ROOT / "模板" / name).is_file():
            raise RuntimeError(f"缺少模板：{ROOT / '模板' / name}")
    print("[..] 正在启动报告助手", flush=True)
    runpy.run_path(str(ROOT / "报告助手.pyw"), run_name="__main__")


def main():
    try:
        check_python()
        check_dependencies()
        start_app()
    except Exception as exc:
        print(f"[X] 启动失败：{exc}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
