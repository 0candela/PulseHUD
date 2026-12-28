"""PulseHUD · Python 版 v0.1 启动入口。

用法（在项目根目录下）：
    .venv\\Scripts\\python.exe run.py
"""

from __future__ import annotations

import sys

from heartwidget.app import main

if __name__ == "__main__":
    sys.exit(main(sys.argv))