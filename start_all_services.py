import socket, subprocess, time
from pathlib import Path

root = Path(r"C:\Users\awaji\keiba-m-system")
be = root / "backend"
fe = root / "frontend"

def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0

def daemon_running() -> bool:
    r = subprocess.run(["powershell", "-Command", "(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*race_day_daemon*' }).Count"], capture_output=True, text=True)
    return int(r.stdout.strip() or "0") > 0

CREATE_NO_WINDOW = 0x08000000

if not port_open(8000):
    subprocess.Popen(["py", "-3.14", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"], cwd=str(be / "src"), creationflags=CREATE_NO_WINDOW)
    print("[起動] FastAPI (port 8000)")

if not port_open(3000):
    subprocess.Popen("npm run dev", cwd=str(fe), shell=True, creationflags=CREATE_NO_WINDOW)
    print("[起動] Next.js (port 3000)")

if not daemon_running():
    subprocess.Popen(["py", "-3.14", "-X", "utf8", "race_day_daemon.py"], cwd=str(be), creationflags=CREATE_NO_WINDOW)
    print("[起動] race_day_daemon.py")
