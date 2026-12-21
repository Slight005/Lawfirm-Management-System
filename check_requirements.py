import shutil, socket, subprocess, sys
from importlib import metadata
from pathlib import Path

def show(name, need, have):
    print(f"{name:<22}{need:<18}{have or 'NOT FOUND'}")

def version(cmd):
    path = shutil.which(cmd)
    return subprocess.run([path, "--version"], capture_output=True, text=True).stdout.strip() if path else ""

show("RESOURCE", "REQUIRED", "YOU HAVE")
show("Python", "3.12 or newer", sys.version.split()[0])
show("Node.js", "20 or newer", version("node"))
show("npm", "9 or newer", version("npm"))
show("psql", "14 or newer", version("psql"))

for line in Path("requirements.txt").read_text().split():
    name = line.split(">")[0].split("[")[0]
    try:
        have = metadata.version(name)
    except metadata.PackageNotFoundError:
        have = ""
    show(name, line[len(name):].replace("[binary]", ""), have)

for path in ("node_modules/tailwindcss", ".env", "static/css/app.css"):
    show(path.split("/")[-1], "present", "present" if Path(path).exists() else "")

try:
    socket.create_connection(("localhost", 5432), timeout=3).close()
    server = "running"
except OSError:
    server = ""
show("PostgreSQL server", "port 5432", server)
