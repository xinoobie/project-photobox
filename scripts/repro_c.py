"""Live repro of scenario C against the real app + isolated DB."""
import asyncio, json, os, sys, tempfile
from pathlib import Path
import sqlite3

REPO = Path("D:/PERCODINGAN AI/Xinoobie-Photobooth")
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="xinoobie-repro-")

from app_core.config import Config  # noqa: E402
from api.main import app, _session  # noqa: E402
from api.payment import _session as payment_session  # noqa: E402
from database.database import Database  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

VALID_PAYLOAD = {
    "event": "payment.success", "order_ref": "SIM-ORDER-882111",
    "amount": 25000, "currency": "IDR", "status": "CHARGED",
    "txn_id": "SIM-TXN-882111", "signature": "sim-valid",
}


def _seed(db_path: Path) -> None:
    con = sqlite_connect(db_path)
    con.execute("INSERT OR IGNORE INTO roles (id,name,description,can_manage) VALUES (1,'admin','Administrator',1)")
    con.execute("INSERT OR IGNORE INTO users (id,username,password_hash,full_name,role_id,pin_hash,created_at,updated_at,is_active) VALUES (1,'admin','x','Admin',1,'x','2026-11-17T00:00:00Z','2026-11-17T00:00:00Z',1)")
    con.execute("INSERT OR IGNORE INTO packages (id,name,photo_count,price,retake_limit,is_enabled,created_at,updated_at) VALUES (900,'Paket Seed',4,25000,3,1,'2026-11-17T00:00:00Z','2026-11-17T00:00:00Z')")
    con.execute("INSERT OR IGNORE INTO sessions (id,session_id,user_id,package_id,language,status,started_at,total_photos,total_prints,total_revenue,capture_quota,retake_quota,duration_seconds,print_quota) VALUES (900,'SEED-900',1,900,'id','waiting_payment','2026-11-17T00:00:00Z',4,1,25000,4,3,900,0)")
    con.execute("INSERT OR IGNORE INTO transactions (id,session_id,user_id,package_id,amount,payment_method,method_reference,status,refunded_amount,voucher_code,created_at,updated_at) VALUES (900,900,1,900,25000,'cash','SIM-ORDER-882111','pending',0,NULL,'2026-11-17T00:00:00Z','2026-11-17T00:00:00Z')")
    con.commit()
    con.close()


def sqlite_connect(db_path: Path):
    return sqlite3.connect(db_path)


def dump(db_path: Path):
    con = sqlite_connect(db_path)
    print("  txn:", con.execute("SELECT id, provider_transaction_id, status FROM transactions WHERE id=900").fetchone())
    print("  events:", con.execute("SELECT id, order_ref, event_type, validation_status, validation_notes FROM payment_events ORDER BY id").fetchall())
    con.close()


async def main():
    import sqlite3
    tmp = Path(tempfile.mkdtemp()) / "t.db"
    db = Database(tmp)
    await db.init_db(create_tables=True)
    engine = db.engine
    session_factory = db.session_factory

    async def _get_test_session():
        async with session_factory() as session:
            return session

    app.dependency_overrides[_session] = _get_test_session
    app.dependency_overrides[payment_session] = _get_test_session
    _seed(tmp)

    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        print("login:", r.status_code, r.json().get("token", "")[:8])
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"

        def post(payload):
            body = json.dumps(payload)
            r = c.post("/api/payment/webhook", json={"raw_body": body})
            j = r.json()
            print(f"  -> {payload.get('amount')} / {payload.get('txn_id')} : {r.status_code} {j.get('result')} {j.get('message')}")
            return j

        post({**VALID_PAYLOAD, "amount": 10000})          # C#1
        post({**VALID_PAYLOAD, "txn_id": "SIM-TXN-999999"})  # C#2
        post(VALID_PAYLOAD)                                # C#3
        dump(tmp)

    app.dependency_overrides.pop(_session, None)
    app.dependency_overrides.pop(payment_session, None)
    await engine.dispose()


asyncio.run(main())
