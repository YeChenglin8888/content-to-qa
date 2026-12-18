from pathlib import Path

__version__ = "1.0.0"


def get_config_path() -> Path:
    repo_root = Path(__file__).resolve().parents[2]
    if (repo_root / "pyproject.toml").exists() or (repo_root / "gui.py").exists():
        return repo_root / "config.json"
    return Path.home() / ".content-to-qa" / "config.json"