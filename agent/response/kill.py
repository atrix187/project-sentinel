import psutil
import logging

logger = logging.getLogger(__name__)

CRITICAL_SYSTEM_PROCESSES = {
    "svchost.exe", "lsass.exe", "csrss.exe", 
    "winlogon.exe", "explorer.exe", "services.exe", "smss.exe"
}

def kill_process(pid: int) -> bool:
    """
    Attempts to terminate a process by PID. 
    Protects critical system processes from termination.
    Returns True if successfully killed or already dead, False otherwise.
    """
    try:
        proc = psutil.Process(pid)
        name = proc.name().lower()
        
        if name in CRITICAL_SYSTEM_PROCESSES:
            logger.warning(f"Kill request denied: {name} is a critical system process.")
            return False
            
        logger.warning(f"Terminating process {name} (PID: {pid})")
        proc.terminate()
        proc.wait(timeout=3)
        return True
    except psutil.NoSuchProcess:
        logger.info(f"Process {pid} already dead.")
        return True
    except psutil.AccessDenied:
        logger.error(f"Access denied terminating process {pid}.")
        return False
    except Exception as e:
        logger.error(f"Error terminating process {pid}: {e}")
        return False
