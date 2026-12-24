# ◑ 导入
import json
from pathlib import Path

import pytest

from shared.config.settings import 配置_类


# ◕ 功能
@pytest.fixture
def 配置(tmp_path: Path) -> 配置_类:
    根 = tmp_path / "项目"
    根.mkdir()
    文件 = tmp_path / "settings.json"
    文件.write_text(
        json.dumps(
            {
                "version": 1,
                "default_workspace": "main",
                "server": {"backup_dir": str(tmp_path / "backups")},
                "workspaces": {
                    "main": {
                        "root": str(根),
                        "write": True,
                        "git_write": True,
                        "protected_paths": ["safe/keep"],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    data = 配置_类.model_validate_json(文件.read_bytes())
    data.api_预检(文件)
    return data
