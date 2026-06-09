import time
import win32evtlog
import win32event
import win32con
import winerror
import logging
from agent.config import get_collectors_config

logger = logging.getLogger(__name__)

TARGET_EVENTS = {
    4688: "process_create",
    4689: "process_terminate",
    4624: "logon_success",
    4625: "logon_failed",
    4634: "logoff",
    4720: "account_created",
    4726: "account_deleted",
    7045: "service_installed"
}

def read_log(log_type, last_record, event_queue, push_events=True):
    server = 'localhost'
    try:
        hand = win32evtlog.OpenEventLog(server, log_type)
    except Exception as e:
        logger.debug(f"Failed to open event log {log_type}: {e}")
        raise e

    try:
        flags = win32evtlog.EVENTLOG_BACKWARDS_READ | win32evtlog.EVENTLOG_SEQUENTIAL_READ
        total = win32evtlog.GetNumberOfEventLogRecords(hand)
        if total == 0:
            return last_record

        events_read = 0
        now = int(time.time())
        newest_record = last_record
        
        events = 1
        while events:
            events = win32evtlog.ReadEventLog(hand, flags, 0)
            if events:
                for event in events:
                    if last_record and event.RecordNumber <= last_record:
                        # Reached previously processed events
                        return newest_record
                        
                    if event.RecordNumber > newest_record:
                        newest_record = event.RecordNumber
                        
                    event_id = event.EventID & 0xFFFF
                    
                    if event_id in TARGET_EVENTS:
                        is_flagged = 0
                        if event_id == 7045: # new service
                            is_flagged = 1
                        elif event_id == 4625: # failed logon
                            is_flagged = 1
                            
                        evt_data = {
                            "timestamp": int(event.TimeGenerated.timestamp()),
                            "event_id": event_id,
                            "event_type": TARGET_EVENTS[event_id],
                            "source": event.SourceName,
                            "description": str(event.StringInserts),
                            "raw_data": "" # XML is hard via simple win32evtlog, skipping for Phase 1
                        }
                        
                        if push_events:
                            event_queue.put({
                                "type": "win_event",
                                "data": evt_data
                            })
                            
                            if is_flagged:
                                event_queue.put({
                                    "type": "master_event",
                                    "data": {
                                        "timestamp": int(event.TimeGenerated.timestamp()),
                                        "collector": "eventlog",
                                        "event_type": f"flagged_win_event_{event_id}",
                                        "data_json": str(evt_data),
                                        "is_flagged": 1
                                    }
                                })
                                
            events_read += len(events)
            
    except Exception as e:
        logger.error(f"Event Log Read Error ({log_type}): {e}")
        raise e
    finally:
        try:
            win32evtlog.CloseEventLog(hand)
        except Exception:
            pass
            
    return newest_record

def run_event_log_monitor(event_queue, stop_event):
    interval = get_collectors_config().get("event_log_poll_interval", 15)
    last_sec = 0
    last_sys = 0
    
    sec_enabled = True
    sys_enabled = True
    
    # Init read to get newest record numbers without pushing events
    try:
        last_sec = read_log("Security", last_sec, event_queue, push_events=False)
    except Exception as e:
        logger.warning(f"Security event log monitoring disabled (often requires Admin privileges): {e}")
        sec_enabled = False
        
    try:
        last_sys = read_log("System", last_sys, event_queue, push_events=False)
    except Exception as e:
        logger.warning(f"System event log monitoring disabled: {e}")
        sys_enabled = False
    
    while not stop_event.is_set():
        if sec_enabled:
            try:
                last_sec = read_log("Security", last_sec, event_queue)
            except Exception as e:
                logger.error(f"Error reading Security event log: {e}")
                # Disable if it's a persistent access/privilege error
                err_code = getattr(e, 'winerror', None)
                if err_code in [1314, 5] or "privilege" in str(e).lower() or "access" in str(e).lower():
                    logger.warning("Disabling Security event log monitoring due to persistent permission error.")
                    sec_enabled = False
                    
        if sys_enabled:
            try:
                last_sys = read_log("System", last_sys, event_queue)
            except Exception as e:
                logger.error(f"Error reading System event log: {e}")
                err_code = getattr(e, 'winerror', None)
                if err_code in [1314, 5] or "privilege" in str(e).lower() or "access" in str(e).lower():
                    logger.warning("Disabling System event log monitoring due to persistent permission error.")
                    sys_enabled = False
            
        time.sleep(interval)

