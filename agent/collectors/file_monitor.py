import time
import os
import logging
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from agent.config import get_collectors_config

logger = logging.getLogger(__name__)

class SentinelFileHandler(FileSystemEventHandler):
    def __init__(self, event_queue, ignore_patterns, ransomware_threshold):
        self.event_queue = event_queue
        self.ignore_patterns = ignore_patterns
        self.ransomware_threshold = ransomware_threshold
        self.recent_writes = []

    def _is_ignored(self, path):
        path_str = str(path).lower()
        if "sentinel.db" in path_str:
            return True
        for pattern in self.ignore_patterns:
            pat = pattern.replace("*", "").lower()
            if pat in path_str:
                return True
        return False
        
    def _check_ransomware_signal(self, now, path_dir):
        # Clean old writes (> 30s)
        self.recent_writes = [w for w in self.recent_writes if now - w['time'] <= 30]
        # Count writes in same dir
        count = sum(1 for w in self.recent_writes if w['dir'] == path_dir)
        return count > self.ransomware_threshold
        
    def process_event(self, event_type, path, src_path=None):
        if self._is_ignored(path):
            return
            
        now = int(time.time())
        ext = Path(path).suffix.lower()
        
        is_flagged = 0
        path_str = str(path).lower()
        
        # Check double extensions
        if len(Path(path).suffixes) > 1 and ext in ['.exe', '.bat', '.ps1', '.vbs']:
            is_flagged = 1
            
        # Check system writes
        if "system32" in path_str or "syswow64" in path_str:
            is_flagged = 1
            
        # Check ransomware speed (write/create)
        if event_type in ['created', 'modified']:
            path_dir = str(Path(path).parent)
            self.recent_writes.append({'time': now, 'dir': path_dir})
            if self._check_ransomware_signal(now, path_dir):
                is_flagged = 1
                
        # Push specific file event
        file_event = {
            "timestamp": now,
            "event_type": event_type,
            "path": str(path),
            "src_path": str(src_path) if src_path else "",
            "process_name": "", # Hard to get reliably in watchdog
            "extension": ext
        }
        
        self.event_queue.put({
            "type": "file_event",
            "data": file_event
        })
        
        # Push master event
        self.event_queue.put({
            "type": "master_event",
            "data": {
                "timestamp": now,
                "collector": "file",
                "event_type": f"file_{event_type}",
                "data_json": str(file_event),
                "is_flagged": is_flagged
            }
        })

    def on_created(self, event):
        if not event.is_directory: self.process_event('created', event.src_path)
    def on_modified(self, event):
        if not event.is_directory: self.process_event('modified', event.src_path)
    def on_deleted(self, event):
        if not event.is_directory: self.process_event('deleted', event.src_path)
    def on_moved(self, event):
        if not event.is_directory: self.process_event('moved', event.dest_path, event.src_path)


def run_file_monitor(event_queue, stop_event):
    config = get_collectors_config()
    watch_path = config.get("watch_path")
    if not watch_path:
        watch_path = os.path.expanduser("~")

    ignore_patterns = config.get("file_ignore_patterns", [])
    ransomware_threshold = config.get("ransomware_write_threshold", 200)

    event_handler = SentinelFileHandler(event_queue, ignore_patterns, ransomware_threshold)
    observer = Observer()
    observer.schedule(event_handler, watch_path, recursive=True)
    
    started = False
    try:
        observer.start()
        started = True
        logger.info(f"File monitor started on {watch_path}")
        while not stop_event.is_set():
            time.sleep(1)
    except Exception as e:
        logger.error(f"File monitor failed: {e}")
    finally:
        if started:
            observer.stop()
            observer.join()
