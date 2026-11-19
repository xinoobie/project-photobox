#!/usr/bin/env python3
"""Install uvicorn in the project venv and start the API server."""
import subprocess
import sys
import time
import os

VENV_PYTHON = 'D:/PERCODINGAN AI/Xinoobie-Photobooth/venv/Scripts/python.exe'
PROJECT_DIR = 'D:/PERCODINGAN AI/Xinoobie-Photobooth'

print("=== Installing uvicorn in venv ===")
result = subprocess.run(
    [VENV_PYTHON, '-m', 'pip', 'install', '--quiet', 'uvicorn'],
    capture_output=True, text=True, timeout=120, cwd=PROJECT_DIR
)
print('Install exit:', result.returncode)
if result.stderr:
    print('STDERR:', result.stderr[-500:])

print("=== Verifying uvicorn import ===")
verify = subprocess.run(
    [VENV_PYTHON, '-c', 'import uvicorn; print("uvicorn:", uvicorn.__version__); print("file:", uvicorn.__file__)'],
    capture_output=True, text=True, timeout=10, cwd=PROJECT_DIR
)
print('Verify stdout:', verify.stdout)
print('Verify stderr:', verify.stderr)

# Now start the server
print("\n=== Starting API server ===")
env = os.environ.copy()
env['PYTHONPATH'] = PROJECT_DIR + '/src'

proc = subprocess.Popen(
    [VENV_PYTHON, '-m', 'uvicorn', 'src.api.main:app', '--host', '127.0.0.1', '--port', '8000'],
    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    cwd=PROJECT_DIR, env=env, start_new_session=True
)

print('Server PID:', proc.pid)

# Wait for server to start
for i in range(10):
    if proc.poll() is not None:
        print('Server exited early, code:', proc.returncode)
        break
    time.sleep(1)

# Try health check
try:
    import requests
    r = requests.get('http://127.0.0.1:8000/api/health', timeout=5)
    print('HEALTH:', r.status_code, r.json())
except Exception as e:
    print('HEALTH ERROR:', e)

# Get output
stdout, stderr = proc.communicate(timeout=5)
print('STDOUT:', stdout[-500:] if stdout else 'empty')
print('STDERR:', stderr[-1000:] if stderr else 'empty')
