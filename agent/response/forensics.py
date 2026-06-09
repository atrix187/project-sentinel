import json
import time
import os
import psutil
from pathlib import Path
from agent.pipeline.db import get_connection
from agent.config import get_agent_config

import logging
logger = logging.getLogger(__name__)

def trigger_forensic_dump():
    """
    Captures a snapshot of the current system state.
    """
    now = int(time.time())
    data_dir = Path(get_agent_config().get("data_dir", "./data"))
    forensics_dir = data_dir / "forensics"
    forensics_dir.mkdir(parents=True, exist_ok=True)
    
    out_file = forensics_dir / f"alert_{now}.json"
    logger.info(f"Generating forensic dump: {out_file}")
    
    dump = {
        "timestamp": now,
        "processes": [],
        "connections": [],
        "recent_files": [],
        "recent_win_events": [],
        "latest_features": {}
    }
    
    # Active processes
    for proc in psutil.process_iter(['pid', 'name', 'exe', 'cmdline', 'username']):
        try:
            dump["processes"].append(proc.info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
            
    # Network connections
    try:
        for conn in psutil.net_connections(kind='inet'):
            dump["connections"].append({
                "fd": conn.fd,
                "family": int(conn.family),
                "type": int(conn.type),
                "laddr": str(conn.laddr) if conn.laddr else "",
                "raddr": str(conn.raddr) if conn.raddr else "",
                "status": conn.status,
                "pid": conn.pid
            })
    except psutil.AccessDenied:
        pass
        
    # DB recent events
    try:
        with get_connection() as db_conn:
            cursor = db_conn.cursor()
            
            # Files
            cursor.execute("SELECT * FROM file_events ORDER BY timestamp DESC LIMIT 100")
            dump["recent_files"] = [dict(zip([col[0] for col in cursor.description], row)) for row in cursor.fetchall()]
            
            # Win Events
            cursor.execute("SELECT * FROM win_events ORDER BY timestamp DESC LIMIT 50")
            dump["recent_win_events"] = [dict(zip([col[0] for col in cursor.description], row)) for row in cursor.fetchall()]
            
            # Features
            cursor.execute("SELECT features FROM feature_snapshots ORDER BY timestamp DESC LIMIT 1")
            row = cursor.fetchone()
            if row:
                dump["latest_features"] = json.loads(row[0])
                
    except Exception as e:
        logger.error(f"Error fetching DB state for forensics: {e}")
        
    try:
        with open(out_file, "w") as f:
            json.dump(dump, f, indent=2, default=str)
    except Exception as e:
        logger.error(f"Failed to write forensic dump to disk: {e}")
