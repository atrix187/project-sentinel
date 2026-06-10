import time
import psutil
import socket
import logging
from agent.config import get_collectors_config
from agent.pipeline.db import get_known_ips

logger = logging.getLogger(__name__)

def is_local_ip(ip):
    """Check if an IP is a local/private address."""
    if ip in ("0.0.0.0", "::", "::1"):
        return True
    if ip.startswith("127.") or ip.startswith("192.168.") or ip.startswith("10."):
        return True
    # 172.16.0.0/12 range
    if ip.startswith("172."):
        try:
            second_octet = int(ip.split(".")[1])
            if 16 <= second_octet <= 31:
                return True
        except (IndexError, ValueError):
            pass
    # Link-local and ULA IPv6
    if ip.startswith("169.254.") or ip.startswith("fe80:") or ip.startswith("fc") or ip.startswith("fd"):
        return True
    return False

def run_network_monitor(event_queue, stop_event):
    interval = get_collectors_config().get("network_poll_interval", 10)
    known_ips = get_known_ips()
    session_ips = set()
    
    while not stop_event.is_set():
        try:
            now = int(time.time())
            
            for conn in psutil.net_connections(kind='inet'):
                if conn.status != 'ESTABLISHED':
                    continue
                    
                if not conn.raddr:
                    continue
                    
                remote_ip = conn.raddr.ip
                remote_port = conn.raddr.port
                local_port = conn.laddr.port if conn.laddr else 0
                
                if is_local_ip(remote_ip):
                    continue
                    
                pid = conn.pid
                process_name = ""
                if pid:
                    try:
                        process_name = psutil.Process(pid).name()
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                        
                is_new_ip = 0
                hostname = ""
                
                if remote_ip not in known_ips:
                    is_new_ip = 1
                    known_ips.add(remote_ip)
                    
                    if remote_ip not in session_ips:
                        session_ips.add(remote_ip)
                        try:
                            hostname = socket.gethostbyaddr(remote_ip)[0]
                        except Exception:
                            hostname = "unknown"
                            
                        event_queue.put({
                            "type": "new_known_ip",
                            "data": {
                                "ip": remote_ip,
                                "hostname": hostname,
                                "timestamp": now
                            }
                        })
                        
                    # Master event for new IP
                    event_queue.put({
                        "type": "master_event",
                        "data": {
                            "timestamp": now,
                            "collector": "network",
                            "event_type": "new_connection_ip",
                            "data_json": f"{remote_ip}:{remote_port} ({process_name})",
                            "is_flagged": 1
                        }
                    })
                    
                # Network event
                event_queue.put({
                    "type": "network_event",
                    "data": {
                        "timestamp": now,
                        "remote_ip": remote_ip,
                        "remote_port": remote_port,
                        "local_port": local_port,
                        "protocol": "TCP" if conn.type == socket.SOCK_STREAM else "UDP",
                        "process_name": process_name,
                        "pid": pid or 0,
                        "is_new_ip": is_new_ip,
                        "country": ""
                    }
                })
                
        except Exception as e:
            logger.error(f"Network monitor error: {e}")
            
        time.sleep(interval)
