import time
import logging
from plyer import notification
from agent.pipeline.db import get_connection

logger = logging.getLogger(__name__)

def trigger_alert(anomaly_score, event_type, description, event_id=None, action_taken="none"):
    """
    Triggers a desktop notification and logs the alert to the database.
    """
    logger.warning(f"ALERT [{anomaly_score:.2f}]: {event_type} - {description}")
    
    # 1. Desktop Notification
    try:
        notification.notify(
            title=f"Sentinel Alert ({anomaly_score:.2f})",
            message=f"{event_type}: {description}",
            app_name="Sentinel UEBA",
            timeout=5
        )
    except Exception as e:
        logger.error(f"Failed to show desktop notification: {e}")

    # 2. Database Log
    try:
        now = int(time.time())
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO alerts (timestamp, event_id, anomaly_score, event_type, description, action_taken)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (now, event_id, anomaly_score, event_type, description, action_taken))
            conn.commit()
    except Exception as e:
        logger.error(f"Failed to log alert to DB: {e}")
