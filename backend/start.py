import os
import sys
import time
import subprocess

from database import get_connection, initialize_database

print("Waiting for MySQL database...", flush=True)

for attempt in range(60):
    try:
        connection = get_connection()
        connection.close()
        print("MySQL connected!", flush=True)
        break
    except Exception as error:
        print(f"Waiting for MySQL ({attempt + 1}/60): {error}", flush=True)
        time.sleep(2)
else:
    raise RuntimeError("Could not connect to MySQL.")

print("Creating database tables...", flush=True)
initialize_database()

print("Inserting demonstration data...", flush=True)
subprocess.run([sys.executable, "seed_data.py"], check=True)

print("Starting MediVoice AI backend...", flush=True)

os.execv(
    sys.executable,
    [
        sys.executable,
        "-m",
        "uvicorn",
        "main:app",
        "--host",
        "0.0.0.0",
        "--port",
        "8000"
    ]
)
