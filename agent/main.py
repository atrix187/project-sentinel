import time
import queue
import threading
import logging
import json
import sys
from pathlib import Path

# Resolve the project base directory before anything else
_BASE_DIR = Path(__file__).parent.parent.resolve()
_DATA_DIR = _BASE_DIR / "data"
_DATA_DIR.mkdir(parents=True, exist_ok=True)

if str(_BASE_DIR) not in sys.path:
    sys.path.insert(0, str(_BASE_DIR))

# Setup logging with resolved paths
_log_handlers = [logging.StreamHandler(sys.stdout)]
_log_file = _DATA_DIR / "sentinel.log"
try:
    _log_handlers.insert(0, logging.FileHandler(_log_file))
except OSError:
    pass  # Fall back to stdout only

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=_log_handlers
)
logger = logging.getLogger(__name__)

from agent.pipeline.db import init_db, execute_transaction
from agent.pipeline.normalizer import normalize_event
from agent.pipeline.feature_engineer import compute_features

from agent.collectors.process_monitor import run_process_monitor
from agent.collectors.file_monitor import run_file_monitor
from agent.collectors.network_monitor import run_network_monitor
from agent.collectors.event_log import run_event_log_monitor
from agent.collectors.input_rhythm import run_input_monitor

from agent.config import get_agent_config, get_detection_config, get_dashboard_config, get_ml_config
from agent.response.alert import trigger_alert
from agent.response.kill import kill_process
from agent.response.forensics import trigger_forensic_dump

def get_ml_model():
    """Load the ML model based on configuration. Phase 1: stub."""
    ml_config = get_ml_config()
    implementation = ml_config.get("implementation", "stub")
    
    if implementation == "stub":
        from agent.ml.stub import StubDetector
        return StubDetector()
    else:
        logger.warning(f"Unknown ML implementation '{implementation}', falling back to stub.")
        from agent.ml.stub import StubDetector
        return StubDetector()

def consumer_thread(event_queue, stop_event, ml_model):
    """
    Reads from the shared event queue, normalizes events, and writes to DB.
    """
    
    while not stop_event.is_set() or not event_queue.empty():
        try:
            # Block for up to 1 second
            item = event_queue.get(timeout=1.0)
            
            evt_type = item.get("type")
            data = item.get("data")
            
            queries = []
            
            if evt_type == "master_event":
                norm = normalize_event(data, data.get("collector", "unknown"))
                queries.append((
                    "INSERT INTO events (timestamp, collector, event_type, data_json, is_flagged, anomaly_score) VALUES (?, ?, ?, ?, ?, ?)",
                    (norm["timestamp"], norm["collector"], norm["event_type"], json.dumps(norm["data"]), norm["is_flagged"], 0.0)
                ))
            elif evt_type == "process_snapshot":
                queries.append((
                    "INSERT INTO processes (timestamp, name, pid, ppid, exe_path, cmdline, cpu_percent, memory_mb, username, is_new) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (data["timestamp"], data["name"], data["pid"], data["ppid"], data["exe_path"], data["cmdline"], data["cpu_percent"], data["memory_mb"], data["username"], data["is_new"])
                ))
            elif evt_type == "file_event":
                queries.append((
                    "INSERT INTO file_events (timestamp, event_type, path, src_path, process_name, extension) VALUES (?, ?, ?, ?, ?, ?)",
                    (data["timestamp"], data["event_type"], data["path"], data["src_path"], data["process_name"], data["extension"])
                ))
            elif evt_type == "network_event":
                queries.append((
                    "INSERT INTO network_events (timestamp, remote_ip, remote_port, local_port, protocol, process_name, pid, is_new_ip, country) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (data["timestamp"], data["remote_ip"], data["remote_port"], data["local_port"], data["protocol"], data["process_name"], data["pid"], data["is_new_ip"], data["country"])
                ))
            elif evt_type == "win_event":
                queries.append((
                    "INSERT INTO win_events (timestamp, event_id, event_type, source, description, raw_data) VALUES (?, ?, ?, ?, ?, ?)",
                    (data["timestamp"], data["event_id"], data["event_type"], data["source"], data["description"], data["raw_data"])
                ))
            elif evt_type == "input_rhythm":
                queries.append((
                    "INSERT INTO input_rhythm (timestamp, session_start, session_end, avg_wpm, keystroke_count, mouse_events, active_seconds, idle_seconds) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (data["timestamp"], data["session_start"], data["session_end"], data["avg_wpm"], data["keystroke_count"], data["mouse_events"], data["active_seconds"], data["idle_seconds"])
                ))
            elif evt_type == "new_known_process":
                queries.append((
                    "INSERT OR IGNORE INTO known_processes (name, exe_path, first_seen) VALUES (?, ?, ?)",
                    (data["name"], data["exe_path"], data["timestamp"])
                ))
                queries.append((
                    "UPDATE known_processes SET times_seen = times_seen + 1 WHERE name = ?",
                    (data["name"],)
                ))
            elif evt_type == "new_known_ip":
                queries.append((
                    "INSERT OR IGNORE INTO known_ips (ip, first_seen, hostname) VALUES (?, ?, ?)",
                    (data["ip"], data["timestamp"], data["hostname"])
                ))
                queries.append((
                    "UPDATE known_ips SET times_seen = times_seen + 1 WHERE ip = ?",
                    (data["ip"],)
                ))
            
            if queries:
                execute_transaction(queries)
                
            event_queue.task_done()
            
        except queue.Empty:
            continue
        except Exception as e:
            logger.error(f"Consumer error: {e}")

def feature_thread(stop_event, ml_model):
    """
    Computes features every 60 seconds and runs ML inference.
    Also performs daily 30-day rolling DB cleanup.
    """
    detection_config = get_detection_config()
    detection_enabled = detection_config.get("enabled", False)
    anomaly_threshold = detection_config.get("anomaly_threshold", 0.75)
    auto_kill_threshold = detection_config.get("auto_kill_threshold", 0.95)
    auto_kill_enabled = detection_config.get("auto_kill_enabled", False)
    
    last_cleanup = 0
    while not stop_event.is_set():
        # wait 60s in chunks so we can stop quickly
        for _ in range(60):
            if stop_event.is_set():
                break
            time.sleep(1)
            
        if stop_event.is_set():
            break
            
        try:
            now = int(time.time())
            # Run DB cleanup once a day (86400 seconds)
            if now - last_cleanup > 86400:
                thirty_days_ago = now - (30 * 24 * 60 * 60)
                queries = [
                    ("DELETE FROM events WHERE timestamp < ?", (thirty_days_ago,)),
                    ("DELETE FROM processes WHERE timestamp < ?", (thirty_days_ago,)),
                    ("DELETE FROM file_events WHERE timestamp < ?", (thirty_days_ago,)),
                    ("DELETE FROM network_events WHERE timestamp < ?", (thirty_days_ago,)),
                    ("DELETE FROM win_events WHERE timestamp < ?", (thirty_days_ago,)),
                    ("DELETE FROM input_rhythm WHERE timestamp < ?", (thirty_days_ago,))
                ]
                execute_transaction(queries)
                last_cleanup = now
                logger.info("Completed 30-day rolling DB cleanup.")

            features = compute_features(60)
            
            # ML Integration Point
            score = ml_model.score(features)
            
            if score > 0.0:
                logger.info(f"Anomaly Score: {score:.4f}")
                
            # Detection response chain (only when detection is enabled)
            if detection_enabled and score >= anomaly_threshold:
                trigger_alert(score, "anomaly_detected", f"Anomaly score {score:.4f} exceeds threshold {anomaly_threshold}")
                trigger_forensic_dump()
                
                if auto_kill_enabled and score >= auto_kill_threshold:
                    logger.warning(f"Auto-kill threshold reached (score={score:.4f})")
                    # In Phase 2, this would identify and kill the offending process
                
        except Exception as e:
            logger.error(f"Feature thread error: {e}")

def main():
    logger.info("Starting Sentinel Phase 1...")
    
    # Init DB
    init_db()
    
    # Event Queue
    event_queue = queue.Queue()
    stop_event = threading.Event()
    
    # Load ML Model
    ml_model = get_ml_model()
    
    # Start Consumer
    c_thread = threading.Thread(target=consumer_thread, args=(event_queue, stop_event, ml_model), daemon=True)
    c_thread.start()
    
    # Start Feature Engineer
    f_thread = threading.Thread(target=feature_thread, args=(stop_event, ml_model), daemon=True)
    f_thread.start()
    
    # Start Collectors
    collectors = [
        threading.Thread(target=run_process_monitor, args=(event_queue, stop_event), daemon=True),
        threading.Thread(target=run_file_monitor, args=(event_queue, stop_event), daemon=True),
        threading.Thread(target=run_network_monitor, args=(event_queue, stop_event), daemon=True),
        threading.Thread(target=run_event_log_monitor, args=(event_queue, stop_event), daemon=True),
        threading.Thread(target=run_input_monitor, args=(event_queue, stop_event), daemon=True)
    ]
    
    for c in collectors:
        c.start()
        
    # Start Dashboard
    dash_config = get_dashboard_config()
    if dash_config.get("enabled", True):
        from dashboard.app import run_dashboard
        d_thread = threading.Thread(
            target=run_dashboard, 
            kwargs={"host": dash_config.get("host", "127.0.0.1"), "port": dash_config.get("port", 5000)},
            daemon=True
        )
        d_thread.start()
        logger.info(f"Dashboard started on {dash_config.get('host', '127.0.0.1')}:{dash_config.get('port', 5000)}")
        
    logger.info("All components started. Sentinel is observing.")
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Shutdown signal received...")
        stop_event.set()
        
        for c in collectors:
            c.join(timeout=2)
            
        f_thread.join(timeout=2)
        c_thread.join(timeout=2)
        logger.info("Sentinel shutdown cleanly.")

if __name__ == "__main__":
    main()
