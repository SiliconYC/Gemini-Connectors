"""直接使用已安装 requirements.txt 的 Python 解释器运行。"""

import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "connectors/easy-toolbox")]

if __name__ == "__main__":
    from shared.deploy.cli import main

    sys.exit(main())
