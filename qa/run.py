import sys, os, shutil, subprocess, secrets, time
from pathlib import Path

root = Path.cwd()
sys.path.insert(0, str(root))
from app.database import engine
from app.config import settings as s

target = root / ".local" / ("qa-" + secrets.token_hex(6))
target.mkdir(parents=True)
print("Test logs:", target, flush=True)
shutil.copy2(root / "qa/stress.py", target / "stress.py")
for name in ["app", "frontend", "contracts", "public"]:
    shutil.copytree(
        name,
        target / name,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
for f in [
    *root.glob("*.py"),
    *root.glob("*.mjs"),
    root / "hardhat.config.js",
    root / "package.json",
]:
    shutil.copy2(f, target / f.name)
db = "qa_" + secrets.token_hex(6)
import socket

for port in [18081, 18546]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))
with engine.begin() as c:
    c.exec_driver_sql("CREATE DATABASE " + db)
    c.exec_driver_sql("USE " + db)
    for st in Path("schema.sql").read_text().strip(";\n").split(";"):
        c.exec_driver_sql(st)
os.environ.update(
    DB_NAME=db,
    DB_USER=s.db_user,
    DB_PASSWORD=s.db_password,
    JWT_SECRET=secrets.token_hex(40),
    DEMO_MAIL="true",
    DEMO_URL="http://127.0.0.1:18081",
    REGISTRY_RPC="http://127.0.0.1:18546",
    PYTHON=sys.executable,
)
os.chdir(target)


def run(*a):
    subprocess.run(a, check=True)


py = sys.executable
os.environ.update(
    DB_HOST=s.db_host,
    DB_PORT=str(s.db_port),
    ISSUER_PUBLIC_KEY="",
    PROFILE_PUBLIC_KEY="",
    SMTP_HOST="",
    REQUIRE_KYC="true",
    REGISTRY_FILE=".local/registry.json",
    REGISTRY_CHAIN_ID="31337",
    AUTH_KEY_BACKUP="",
    IPFS_MIRROR=".local/replica",
    AUTO_ANCHOR="false",
)
run(py, "setup_demo.py")
run(py, "runtime_user.py")
for line in Path(".local/runtime.env").read_text().splitlines():
    k, v = line.split("=", 1)
    os.environ[k] = v
node = subprocess.Popen(
    [
        "node",
        str(root / "node_modules/hardhat/dist/src/cli.js"),
        "node",
        "--port",
        "18546",
    ],
    stdout=open("node.log", "w"),
    stderr=subprocess.STDOUT,
)
api = subprocess.Popen(
    [py, "-m", "uvicorn", "app.main:app", "--port", "18081"],
    stdout=open("api.log", "w"),
    stderr=subprocess.STDOUT,
)
try:
    import httpx, pyotp, hashlib

    time.sleep(4)
    if node.poll() is not None or api.poll() is not None:
        raise RuntimeError("Isolated server failed")
    run("node", "registry.mjs", "deploy", "--new-chain")
    with httpx.Client(base_url=os.environ["DEMO_URL"]) as client:
        for role, email in [
            ("admin", "issuer@local.demo"),
            ("auditor", "auditor@local.demo"),
        ]:
            client.post("/auth/email-code", json={"email": email}).raise_for_status()
            login = {
                "username": email,
                "password": Path(".local", role + "-password").read_text(),
                "code": Path(
                    ".local/mail", hashlib.sha256(email.encode()).hexdigest() + ".txt"
                ).read_text(),
            }
            data = client.post("/auth/login", data=login).json()
            seed = data["secret"]
            os.environ["TEST_" + role.upper() + "_TOTP"] = seed
            client.post(
                "/auth/login",
                data={
                    **login,
                    "code": pyotp.TOTP(seed).now(),
                    "challenge": data["challenge"],
                },
            ).raise_for_status()
    print("ready", flush=True)
    run(py, "stress.py")
    time.sleep(31 - time.time() % 30)
    subprocess.run(
        [py, "demo_flow.py", "--chain"],
        check=True,
        stdout=open("demo.log", "w"),
        stderr=subprocess.STDOUT,
    )
    print("demo done", flush=True)
    time.sleep(31 - time.time() % 30)
    subprocess.run(
        ["node", "browser-test.mjs"],
        check=True,
        stdout=open("browser.log", "w"),
        stderr=subprocess.STDOUT,
    )
finally:
    api.terminate()
    node.terminate()
    api.wait(timeout=15)
    node.wait(timeout=15)
    with engine.begin() as c:
        if os.environ["DB_USER"].startswith("credence_"):
            c.exec_driver_sql("DROP USER '" + os.environ["DB_USER"] + "'@'localhost'")
        c.exec_driver_sql("DROP DATABASE " + db)
