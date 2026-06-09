import tomllib
import os
from pathlib import Path

# Base directory is one level up from 'agent'
BASE_DIR = Path(__file__).parent.parent.resolve()

def load_config():
    config_path = BASE_DIR / "sentinel.toml"
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found at {config_path}")
    
    with open(config_path, "rb") as f:
        config = tomllib.load(f)
    
    return config

_CONFIG = None

def get_config():
    global _CONFIG
    if _CONFIG is None:
        _CONFIG = load_config()
    return _CONFIG

def get_agent_config():
    return get_config().get("agent", {})

def get_collectors_config():
    return get_config().get("collectors", {})

def get_detection_config():
    return get_config().get("detection", {})

def get_dashboard_config():
    return get_config().get("dashboard", {})

def get_ml_config():
    return get_config().get("ml", {})

def get_data_dir():
    """Returns the resolved absolute path to the data directory."""
    raw = get_agent_config().get("data_dir", "./data")
    return (BASE_DIR / raw).resolve()

def get_log_path():
    """Returns the resolved absolute path to the log file."""
    return get_data_dir() / "sentinel.log"
