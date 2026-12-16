"""
D1 final reconciliation probe (clean version).
- A/B sequential traces on fresh isolated DBs.
- Sequential C on fresh DBs per run (corrected labels: POST1=expired, POST2=success).
- Concurrent C: 20 runs, fresh isolated DB per run, 2 threads, complete per-run dump.
"""
import os, sys, json, sqlite3, gc, asyncio, tempfile, concurrent.futures
from pathlib import Path
sys.path.insert(0, r"D:\PERCODINGAN AI\Xinoobie-Photobooth\src")
from api.main import app
from api.payment import _session as _pay_sess
from database.database import Database
from starlette.testclient import TestClient

TAG = "D1-RECON-CILE"


def fresh_db(db):
    asyncio.get_event_loop().run_until_complete(
        Database(Path(db)).init_db(create_tables=True))
    c = sqlite3.connect(db); cur = c.cursor()
    cur.execute("DELETE FROM transactions WHERE id=905")
    cur.execute("DELETE FROM sessions WHERE id=905")
    cur.execute("INSERT OR IGNORE INTO roles (id,name,description,can_manage) VALUES (1,'admin','Administrator',1)")
    cur.execute("INSERT OR IGNORE INTO users (id,username,password_hash,full_name,role_id,pin_hash,created_at,updated_at,is_active) VALUES (1,'admin','x','Admin',1,'x','2026-11-17T00:00:00Z','2026-11-17T00:00:00Z',1)")
    cur.execute("INSERT OR IGNORE INTO packages (id,name,photo_count,price,retake_limit,is_enabled,created_at,updated_at) VALUES (905,'Paket 905',4,25000,3,1,'2026-11-17T00:00:00Z','2026-11-17T00:00:00Z')")
    cur.execute(
        "INSERT OR IGNORE INTO sessions (id,session_id,user_id,package_id,language,status,started_at,total_photos,total_prints,total_revenue,capture_quota,retake_quota,duration_seconds,print_quota) "
        "VALUES (905,'S-905',1,905,'id','waiting_payment','2026-11-17T00:00:00Z',4,1,25000,4,3,900,0)")
    cur.execute(
        "INSERT OR IGNORE INTO transactions (id,session_id,user_id,package_id,amount,payment_method,method_reference,status,refunded_amount,voucher_code,created_at,updated_at) "
        "VALUES (905,905,1,905,25000,'cash','ORD-X-905','pending',0,NULL,'2026-11-17T00:00:00Z','2026-11-17T00:00:00Z')")
    c.commit(); c.close()


def overrides_for(db):
    async def _test_session():
        async with Database(Path(db)).session_factory() as s:
            return s
    from api.main import _session as _MAIN_SESS
    app.dependency_overrides[_MAIN_SESS] = _test_session
    app.dependency_overrides[_pay_sess] = _test_session


def dump_events(db):
    c = sqlite3.connect(db)
    rows = c.execute(
        "SELECT rowid, event_type, signature_valid FROM payment_events "
        "WHERE order_ref='ORD-X-905' ORDER BY rowid").fetchall()
    c.close()
    return rows


def dump_state(db):
    c = sqlite3.connect(db)
    txn = c.execute("SELECT status FROM transactions WHERE id=905").fetchone()[0]
    sess = c.execute("SELECT status FROM sessions WHERE id=905").fetchone()[0]
    notes = c.execute("SELECT notes FROM sessions WHERE id=905").fetchone()[0]
    cnt_ev = c.execute(
        "SELECT COUNT(*) FROM payment_events WHERE order_ref='ORD-X-905'").fetchone()[0]
    cnt_ent = c.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]
    c.close()
    return txn, sess, notes, cnt_ev, cnt_ent


def one_webhook(client, tok, oref, event_type, db):
    body = json.dumps({"event": event_type, "order_ref": oref, "amount": 25000})
    r = client.post("/api/payment/webhook", json={"raw_body": body, "signature": None},
                    headers={"Authorization": "Bearer " + tok})
    return r.status_code, r.text[:120]


def run_A():
    db_path = os.path.join(tempfile.gettempdir(), "d1recA.db")
    if os.path.exists(db_path):
        os.remove(db_path)
    fresh_db(db_path); overrides_for(db_path)
    c = TestClient(app)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
    oref = "ORD-X-905"
    r1 = one_webhook(c, tok, oref, "payment.expired", db_path)
    r2 = one_webhook(c, tok, oref, "payment.success", db_path)
    st, sess, notes, cnt_ev, cnt_ent = dump_state(db_path)
    evs = dump_events(db_path)
    c.close(); app.dependency_overrides.clear(); gc.collect()
    print(f"RUN {TAG} A: POST1=expired({r1[0]}) POST2=success({r2[0]}) FINAL txn={st} sess={sess} events={cnt_ev} ent={cnt_ent} notes={notes!r}")
    print(f"        events(rows orderid): {evs}")
    return dict(kind="A", codes=[r1[0], r2[0]], txn=st, sess=sess, notes=notes, events=evs, ent=cnt_ent)


def run_B():
    db_path = os.path.join(tempfile.gettempdir(), "d1recB.db")
    if os.path.exists(db_path):
        os.remove(db_path)
    fresh_db(db_path); overrides_for(db_path)
    c = TestClient(app)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
    oref = "ORD-X-905"
    r1 = one_webhook(c, tok, oref, "payment.success", db_path)
    r2 = one_webhook(c, tok, oref, "payment.expired", db_path)
    st, sess, notes, cnt_ev, cnt_ent = dump_state(db_path)
    evs = dump_events(db_path)
    c.close(); app.dependency_overrides.clear(); gc.collect()
    print(f"RUN {TAG} B: POST1=success({r1[0]}) POST2=expired({r2[0]}) FINAL txn={st} sess={sess} events={cnt_ev} ent={cnt_ent} notes={notes!r}")
    print(f"        events(rows orderid): {evs}")
    return dict(kind="B", codes=[r1[0], r2[0]], txn=st, sess=sess, notes=notes, events=evs, ent=cnt_ent)


def run_seq_C(n):
    out = []
    for i in range(n):
        db_path = os.path.join(tempfile.gettempdir(), f"d1recSeqC{i}.db")
        if os.path.exists(db_path):
            os.remove(db_path)
        fresh_db(db_path); overrides_for(db_path)
        c = TestClient(app)
        tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
        oref = "ORD-X-905"
        # CORRECTED LABEL: POST1 is payment.expired, POST2 is payment.success
        r1 = one_webhook(c, tok, oref, "payment.expired", db_path)
        r2 = one_webhook(c, tok, oref, "payment.success", db_path)
        st, sess, notes, cnt_ev, cnt_ent = dump_state(db_path)
        evs = dump_events(db_path)
        c.close(); app.dependency_overrides.clear(); gc.collect()
        print(f"RUN {TAG} SeqC{i}: POST1=expired({r1[0]}) POST2=success({r2[0]}) FINAL txn={st} sess={sess} events={cnt_ev} ent={cnt_ent} notes={notes!r}")
        print(f"        events(rows orderid): {evs}")
        out.append(dict(kind=f"SeqC{i}", codes=[r1[0], r2[0]], txn=st, sess=sess, notes=notes, events=evs, ent=cnt_ent))
    return out


def run_conc_C(n):
    out = []
    for i in range(n):
        db_path = os.path.join(tempfile.gettempdir(), f"d1recConcC{i}.db")
        if os.path.exists(db_path):
            os.remove(db_path)
        fresh_db(db_path); overrides_for(db_path)
        c = TestClient(app)
        tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
        oref = "ORD-X-905"
        def post_one(evt):
            return one_webhook(c, tok, oref, evt, db_path)
        with concurrent.futures.ThreadPoolExecutor(2) as ex:
            codes = list(ex.map(lambda e: post_one(e), ["payment.success", "payment.expired"]))
        st, sess, notes, cnt_ev, cnt_ent = dump_state(db_path)
        evs = dump_events(db_path)
        c.close(); app.dependency_overrides.clear(); gc.collect()
        print(f"RUN {TAG} ConcC{i}: POSTs={[x[0] for x in codes]} codes=[{codes[0][0]},{codes[1][0]}] FINAL txn={st} sess={sess} events={cnt_ev} ent={cnt_ent} notes={notes!r}")
        print(f"        events(rows orderid): {evs}")
        out.append(dict(kind=f"ConcC{i}", codes=[x[0] for x in codes], txn=st, sess=sess, notes=notes, events=evs, ent=cnt_ent))
    return out


if __name__ == "__main__":
    print(f"RUN {TAG} ENV python={sys.version}")
    A = run_A()
    B = run_B()
    S = run_seq_C(10)
    K = run_conc_C(20)
    print(f"RUN {TAG} DONE A={A['txn']}/{A['sess']} B={B['txn']}/{B['sess']}")
    print(f"RUN {TAG} SEQ-10: " + ",".join(f"{s['txn']}:{s['ent']}:{s['sess']}" for s in S))
    print(f"RUN {TAG} CONC-20: " + ",".join(f"{k['txn']}:{k['ent']}:{k['sess']}" for k in K))
