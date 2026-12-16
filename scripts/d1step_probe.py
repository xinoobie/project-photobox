"""
Step-diagnostic probe: scenario A, read DB state after EVERY step (no threading).
"""
import os, sys, json, sqlite3, gc, asyncio, tempfile
from pathlib import Path
sys.path.insert(0, r"D:\PERCODINGAN AI\Xinoobie-Photobooth\src")
from api.main import app
from api.payment import _session as _pay_sess
from database.database import Database
from payment_engine.providers import list_providers
from starlette.testclient import TestClient
import asyncio as a

def fresh_db(db):
    asyncio.get_event_loop().run_until_complete(Database(Path(db)).init_db(create_tables=True))
    c = sqlite3.connect(db); cur = c.cursor()
    cur.execute("DELETE FROM transactions WHERE id=905")
    cur.execute("DELETE FROM sessions WHERE id=905")
    cur.execute("INSERT OR IGNORE INTO roles (id,name,description,can_manage) VALUES (1,'admin','Administrator',1)")
    cur.execute("INSERT OR IGNORE INTO users (id,username,password_hash,full_name,role_id,pin_hash,created_at,updated_at,is_active) VALUES (1,'admin','x','Admin',1,'x','2026-11-17T00:00:00Z','2026-11-17T00:00:00Z',1)")
    cur.execute("INSERT OR IGNORE INTO packages (id,name,photo_count,price,retake_limit,is_enabled,created_at,updated_at) VALUES (905,'Paket 905',4,25000,3,1,'2026-11-17T00:00:00Z','2026-11-17T00:00:00Z')")
    cur.execute("INSERT OR IGNORE INTO sessions (id,session_id,user_id,package_id,language,status,started_at,total_photos,total_prints,total_revenue,capture_quota,retake_quota,duration_seconds,print_quota) VALUES (905,'S-905',1,905,'id','waiting_payment','2026-11-17T00:00:00Z',4,1,25000,4,3,900,0)")
    cur.execute("INSERT OR IGNORE INTO transactions (id,session_id,user_id,package_id,amount,payment_method,method_reference,status,refunded_amount,voucher_code,created_at,updated_at) VALUES (905,905,1,905,25000,'cash','ORD-X-905','pending',0,NULL,'2026-11-17T00:00:00Z','2026-11-17T00:00:00Z')")
    c.commit(); c.close()

def overrides_for(db):
    async def _test_session():
        async with Database(Path(db)).session_factory() as s:
            return s
    from api.main import _session as _MAIN_SESS
    app.dependency_overrides[_MAIN_SESS] = _test_session
    app.dependency_overrides[_pay_sess] = _test_session

def show(label):
    c = sqlite3.connect(db_path)
    txn = c.execute("SELECT status, paid_at FROM transactions WHERE id=905").fetchone()
    ev = c.execute("SELECT event_type, signature_valid FROM payment_events ORDER BY rowid").fetchall()
    sess = c.execute("SELECT status FROM sessions WHERE id=905").fetchone()[0]
    ent = c.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]
    c.close()
    print(f"  [{label}] txn={txn} sess={sess} events={ev} ent={ent}")
    gc.collect()

db_path = os.path.join(tempfile.gettempdir(), "d1step.db")
if os.path.exists(db_path): os.remove(db_path)
fresh_db(db_path); overrides_for(db_path)
c = TestClient(app)
tok = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
print("BRIDGE verify(None)=", list_providers()[0].verify_signature(b"{}", None))
print("INIT:", c.post("/api/payment/webhook", json={"raw_body": json.dumps({"event":"payment.expired","order_ref":"ORD-X-905","amount":25000}), "signature": None},
                headers={"Authorization": "Bearer " + tok}).text[:80])
show("after step1 (EXPIRED)")
print("step2:", c.post("/api/payment/webhook", json={"raw_body": json.dumps({"event":"payment.success","order_ref":"ORD-X-905","amount":25000}), "signature": None},
                headers={"Authorization": "Bearer " + tok}).text[:160])
show("after step2 (success)")
print("FINAL:", c.post("/api/payment/webhook", json={"raw_body": json.dumps({"event":"payment.success","order_ref":"ORD-X-905","amount":25000}), "signature": None},
                headers={"Authorization": "Bearer " + tok}).text[:160])
show("after step3 (success again)")
c.close(); app.dependency_overrides.clear(); gc.collect()
