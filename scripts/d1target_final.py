"""
D1 FINAL GATE — corrected probe (order_ref matches seeded transaction ORD-X-905,
method_reference of seed row 905). A/B sequential traces + C concurrency runs on
the SAME shared transaction (20 concurrent runs), 2 threads per run.
"""
import os, sys, json, sqlite3, gc, asyncio, tempfile, concurrent.futures
from pathlib import Path
sys.path.insert(0, r"D:\PERCODINGAN AI\Xinoobie-Photobooth\src")
from api.main import app
from api.payment import _session as _pay_sess
from database.database import Database
from payment_engine.providers import list_providers
from starlette.testclient import TestClient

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

def events_of(order_ref, db):
    c = sqlite3.connect(db)
    rows = c.execute("SELECT event_type, signature_valid FROM payment_events WHERE order_ref=? ORDER BY rowid", (order_ref,)).fetchall()
    c.close()
    return rows

def pull_state(order_ref, db):
    c = sqlite3.connect(db)
    txn = c.execute("SELECT status FROM transactions WHERE id=905").fetchone()[0]
    sess = c.execute("SELECT status FROM sessions WHERE id=905").fetchone()[0]
    ev = c.execute("SELECT COUNT(*) FROM payment_events WHERE order_ref=?", (order_ref,)).fetchone()[0]
    ent = c.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]
    notes = c.execute("SELECT notes FROM sessions WHERE id=905").fetchone()[0]
    c.close()
    return txn, sess, ev, ent, notes

def one_webhook(client, token, oref, event_type, db):
    body = json.dumps({"event": event_type, "order_ref": oref, "amount": 25000})
    r = client.post("/api/payment/webhook", json={"raw_body": body, "signature": None},
                    headers={"Authorization": "Bearer " + token})
    return r.status_code, r.text[:150], r.headers.get("content-type")

def run_A():
    """A: EXPIRED commits first, then PAID arrives (same shared transaction)."""
    global db_path
    db_path = os.path.join(tempfile.gettempdir(), "d1gateA2.db")
    if os.path.exists(db_path): os.remove(db_path)
    fresh_db(db_path); overrides_for(db_path)
    c = TestClient(app)
    tok = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
    oref = "ORD-X-905"
    r1 = one_webhook(c, tok, oref, "payment.expired", db_path)
    st, sess, ev, ent, notes = pull_state(oref, db_path)
    r2 = one_webhook(c, tok, oref, "payment.success", db_path)
    st2, sess2, ev2, ent2, notes2 = pull_state(oref, db_path)
    c.close(); app.dependency_overrides.clear(); gc.collect()
    print(f"A   POST1 EXPIRED {r1[0]} {r1[1][:90]}")
    print(f"A   POST2 success {r2[0]} {r2[1][:90]}")
    print(f"A   FINAL txn={st} sess={sess} events={ev} ent={ent} notes={notes!r}")
    return dict(kind="A", codes=[r1[0], r2[0]], txn=st, sess=sess, events=events_of(oref, db_path), ent=ent)

def run_B():
    """B: PAID commits first, then EXPIRED arrives."""
    global db_path
    db_path = os.path.join(tempfile.gettempdir(), "d1gateB2.db")
    if os.path.exists(db_path): os.remove(db_path)
    fresh_db(db_path); overrides_for(db_path)
    c = TestClient(app)
    tok = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
    oref = "ORD-X-905"
    r1 = one_webhook(c, tok, oref, "payment.success", db_path)
    st, sess, ev, ent, notes = pull_state(oref, db_path)
    r2 = one_webhook(c, tok, oref, "payment.expired", db_path)
    st2, sess2, ev2, ent2, notes2 = pull_state(oref, db_path)
    c.close(); app.dependency_overrides.clear(); gc.collect()
    print(f"B   POST1 success {r1[0]} {r1[1][:90]}")
    print(f"B   POST2 expired {r2[0]} {r2[1][:90]}")
    print(f"B   FINAL txn={st} sess={sess} events={ev} ent={ent} notes={notes!r}")
    return dict(kind="B", codes=[r1[0], r2[0]], txn=st, sess=sess, events=events_of(oref, db_path), ent=ent)

def run_seq_C(n):
    """Sequential C variant: same shared transaction, PAYD then EXPIRED, n runs."""
    out = []
    for i in range(n):
        db_path = os.path.join(tempfile.gettempdir(), f"d1seqC{i}.db")
        if os.path.exists(db_path): os.remove(db_path)
        fresh_db(db_path); overrides_for(db_path)
        c = TestClient(app)
        tok = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
        oref = "ORD-X-905"
        r1 = one_webhook(c, tok, oref, "payment.expired", db_path)
        r2 = one_webhook(c, tok, oref, "payment.success", db_path)
        st, sess, ev, ent, notes = pull_state(oref, db_path)
        evs = events_of(oref, db_path)
        c.close(); app.dependency_overrides.clear(); gc.collect()
        print(f"SeqC{i} POST1(success)={r1[0]} POST2(expired)={r2[0]} FINAL txn={st} sess={sess} events={evs} ent={ent} notes={notes!r}")
        out.append(dict(kind=f"SeqC{i}", codes=[r1[0], r2[0]], txn=st, sess=sess, events=evs, ent=ent, notes=notes))
    return out

def run_conc_C(n):
    """Concurrent C: same shared transaction, PAID+EXPIRED in 2 threads, n runs."""
    out = []
    for i in range(n):
        db_path = os.path.join(tempfile.gettempdir(), f"d1concC{i}.db")
        if os.path.exists(db_path): os.remove(db_path)
        fresh_db(db_path); overrides_for(db_path)
        c = TestClient(app)
        tok = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
        oref = "ORD-X-905"
        def post_one(evt):
            return one_webhook(c, tok, oref, evt, db_path)
        with concurrent.futures.ThreadPoolExecutor(2) as ex:
            codes = list(ex.map(lambda e: post_one(e), ["payment.success","payment.expired"]))
        st, sess, ev, ent, notes = pull_state(oref, db_path)
        evs = events_of(oref, db_path)
        c.close(); app.dependency_overrides.clear(); gc.collect()
        print(f"ConcC{i} POSTs={[x[0] for x in codes]} FINAL txn={st} sess={sess} events={evs} ent={ent} notes={notes!r}")
        out.append(dict(kind=f"ConcC{i}", codes=[x[0] for x in codes], txn=st, sess=sess, events=evs, ent=ent, notes=notes))
    return out

print("BRIDGE verify(None)=", list_providers()[0].verify_signature(b"{}", None))
A = run_A(); print()
B = run_B(); print()
print("=== sequential C (shared ORD-X-905, success then expired): 10 runs ===")
S = run_seq_C(10)
print("=== CONCURRENT C (shared ORD-X-905, threads): 20 runs ===")
K = run_conc_C(20)
print("\nSUMMARY A:", A)
print("SUMMARY B:", B)
print("SUMMARY S:", S)
print("SUMMARY K:", K)
