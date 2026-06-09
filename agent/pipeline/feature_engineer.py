import time
import json
import logging
from datetime import datetime
from agent.pipeline.db import get_connection

logger = logging.getLogger(__name__)

def compute_features(window_seconds=60):
    """
    Computes a feature snapshot from the last `window_seconds` of data.
    """
    now = int(time.time())
    start_time = now - window_seconds
    
    dt = datetime.fromtimestamp(now)
    hour_of_day = dt.hour
    day_of_week = dt.weekday()
    
    features = {
        "timestamp": now,
        "hour_of_day": hour_of_day,
        "day_of_week": day_of_week,
        "process_count": 0,
        "new_process_count": 0,
        "unique_processes": 0,
        "file_write_rate": 0.0,
        "file_delete_rate": 0.0,
        "file_create_rate": 0.0,
        "unique_remote_ips": 0,
        "new_ip_count": 0,
        "outbound_connection_count": 0,
        "failed_logon_count": 0,
        "new_service_count": 0,
        "avg_wpm": 0.0,
        "mouse_event_rate": 0.0,
        "is_idle": 0
    }
    
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            
            # Processes
            # We want the latest snapshot of processes within the window
            cursor.execute('''
                SELECT COUNT(DISTINCT pid), COUNT(DISTINCT name), SUM(is_new) 
                FROM processes WHERE timestamp >= ?
            ''', (start_time,))
            proc_row = cursor.fetchone()
            if proc_row:
                features["process_count"] = proc_row[0] or 0
                features["unique_processes"] = proc_row[1] or 0
                features["new_process_count"] = proc_row[2] or 0

            # File Events
            cursor.execute('''
                SELECT event_type, COUNT(*) 
                FROM file_events WHERE timestamp >= ? 
                GROUP BY event_type
            ''', (start_time,))
            for row in cursor.fetchall():
                evt_type, count = row
                rate = count / (window_seconds / 60.0)
                if evt_type == 'modified':
                    features["file_write_rate"] = rate
                elif evt_type == 'deleted':
                    features["file_delete_rate"] = rate
                elif evt_type == 'created':
                    features["file_create_rate"] = rate

            # Network Events
            cursor.execute('''
                SELECT COUNT(DISTINCT remote_ip), SUM(is_new_ip), COUNT(*)
                FROM network_events WHERE timestamp >= ?
            ''', (start_time,))
            net_row = cursor.fetchone()
            if net_row:
                features["unique_remote_ips"] = net_row[0] or 0
                features["new_ip_count"] = net_row[1] or 0
                features["outbound_connection_count"] = net_row[2] or 0

            # Windows Events (4625 = failed logon, 7045 = new service)
            cursor.execute('''
                SELECT event_id, COUNT(*)
                FROM win_events WHERE timestamp >= ?
                GROUP BY event_id
            ''', (start_time,))
            for row in cursor.fetchall():
                evt_id, count = row
                if evt_id == 4625:
                    features["failed_logon_count"] = count
                elif evt_id == 7045:
                    features["new_service_count"] = count
                    
            # Input Rhythm
            cursor.execute('''
                SELECT AVG(avg_wpm), SUM(mouse_events), SUM(idle_seconds)
                FROM input_rhythm WHERE timestamp >= ?
            ''', (start_time,))
            input_row = cursor.fetchone()
            if input_row and input_row[0] is not None:
                features["avg_wpm"] = input_row[0]
                features["mouse_event_rate"] = (input_row[1] or 0) / (window_seconds / 60.0)
                # If idle seconds in the window are close to window size, consider idle
                features["is_idle"] = 1 if (input_row[2] or 0) >= (window_seconds - 5) else 0

            # Save to DB
            cursor.execute('''
                INSERT INTO feature_snapshots (timestamp, features)
                VALUES (?, ?)
            ''', (now, json.dumps(features)))
            conn.commit()

    except Exception as e:
        logger.error(f"Error computing features: {e}")
        
    return features
