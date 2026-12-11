"""Stop only the local HTTP process started by a QA script."""
import os
import subprocess


def stop_server(process):
    if process.poll() is not None:
        return
    if os.name == 'nt':
        # A Windows venv can start a second interpreter through its redirector.
        result = subprocess.run(
            ['taskkill.exe', '/PID', str(process.pid), '/T', '/F'],
            capture_output=True,
            timeout=10,
        )
        if result.returncode and process.poll() is None:
            raise RuntimeError(f'Could not stop the local QA server ({process.pid})')
    else:
        process.terminate()
    process.wait(timeout=10)
