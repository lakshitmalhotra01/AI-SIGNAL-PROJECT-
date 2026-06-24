import os
import socket
import subprocess
import time
import logging
from typing import Dict, Optional

logger = logging.getLogger("app_compiler.executor")

# Keep track of active subprocesses: run_id -> (Popen object, port)
_active_processes: Dict[str, tuple[subprocess.Popen, int]] = {}

def find_free_port() -> int:
    """Finds a free port available on localhost."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('', 0))
    port = s.getsockname()[1]
    s.close()
    return port

def start_app(run_id: str, app_dir: str) -> int:
    """
    Launches uvicorn in a subprocess for the generated app at app_dir.
    Returns the port number.
    """
    # If already running, return the existing port
    if run_id in _active_processes:
        proc, port = _active_processes[run_id]
        if proc.poll() is None:  # Still running
            logger.info(f"App {run_id} is already running on port {port}")
            return port
        else:
            # Clean up dead process
            stop_app(run_id)

    port = find_free_port()
    logger.info(f"Starting uvicorn server for run {run_id} on port {port}...")

    # Start uvicorn as a subprocess. We pass cwd=app_dir so it finds main.py and index.html.
    # We use python -m uvicorn to ensure it runs within the same environment.
    cmd = ["python", "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)]
    
    # Run in background
    log_file = open(os.path.join(app_dir, "server.log"), "w", encoding="utf-8")
    
    # Startup uvicorn
    proc = subprocess.Popen(
        cmd,
        cwd=app_dir,
        stdout=log_file,
        stderr=log_file,
        text=True
    )
    
    _active_processes[run_id] = (proc, port)
    
    # Give the server a small moment to bind to the socket and boot up
    time.sleep(1.0)
    
    # Check if uvicorn failed to start immediately
    if proc.poll() is not None:
        log_file.close()
        with open(os.path.join(app_dir, "server.log"), "r", encoding="utf-8") as f:
            log_output = f.read()
        logger.error(f"Failed to start uvicorn. Log output:\n{log_output}")
        raise RuntimeError("Uvicorn process failed to start. Check server.log.")

    logger.info(f"App {run_id} successfully launched on port {port}")
    return port

def stop_app(run_id: str) -> bool:
    """Stops the running application process."""
    if run_id in _active_processes:
        proc, port = _active_processes[run_id]
        logger.info(f"Stopping app {run_id} running on port {port}...")
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
        except Exception as e:
            logger.error(f"Error stopping process {run_id}: {e}")
        
        del _active_processes[run_id]
        return True
    return False

def stop_all_apps():
    """Shuts down all active uvicorn servers."""
    run_ids = list(_active_processes.keys())
    for rid in run_ids:
        stop_app(rid)

def get_app_port(run_id: str) -> Optional[int]:
    """Returns the port if running, else None."""
    if run_id in _active_processes:
        proc, port = _active_processes[run_id]
        if proc.poll() is None:
            return port
    return None
