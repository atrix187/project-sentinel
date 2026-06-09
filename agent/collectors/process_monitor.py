import time
import psutil
import logging
from agent.config import get_collectors_config
from agent.pipeline.db import get_known_processes

logger = logging.getLogger(__name__)

def run_process_monitor(event_queue, stop_event):
    """
    Polls running processes. Compares against known_processes.
    Pushes new processes and process snapshots to the queue.
    """
    interval = get_collectors_config().get("process_poll_interval", 5)
    known_procs = get_known_processes()
    
    while not stop_event.is_set():
        try:
            now = int(time.time())
            
            for proc in psutil.process_iter(['name', 'pid', 'ppid', 'exe', 'cmdline', 'cpu_percent', 'memory_info', 'username']):
                try:
                    info = proc.info
                    name = info.get('name') or "unknown"
                    if not name:
                        continue
                        
                    is_new = 0
                    if name not in known_procs:
                        is_new = 1
                        known_procs.add(name)
                        event_queue.put({
                            "type": "new_known_process",
                            "data": {
                                "name": name,
                                "exe_path": info.get('exe'),
                                "timestamp": now
                            }
                        })
                        
                        # Master event for new process
                        event_queue.put({
                            "type": "master_event",
                            "data": {
                                "timestamp": now,
                                "collector": "process",
                                "event_type": "new_process_detected",
                                "data_json": str(info),
                                "is_flagged": 1
                            }
                        })
                    
                    # Process snapshot
                    mem_mb = info['memory_info'].rss / (1024 * 1024) if info.get('memory_info') else 0.0
                    cmdline = " ".join(info.get('cmdline') or [])
                    
                    event_queue.put({
                        "type": "process_snapshot",
                        "data": {
                            "timestamp": now,
                            "name": name,
                            "pid": info.get('pid', 0),
                            "ppid": info.get('ppid', 0),
                            "exe_path": info.get('exe') or '',
                            "cmdline": cmdline,
                            "cpu_percent": info.get('cpu_percent', 0.0) or 0.0,
                            "memory_mb": mem_mb,
                            "username": info.get('username') or '',
                            "is_new": is_new
                        }
                    })
                    
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
                    
        except Exception as e:
            logger.error(f"Process monitor error: {e}")
            
        time.sleep(interval)
