"""
D1 FINAL GATE — concurrent PAID/EXPIRED audit (scratch-only, read-only for the repo).
Run kinds:
  A/B : sequential one-event-order traces (proven harness).
  S_i : sequential C variant (PAID then EXPIRED), n runs.
  K_i : concurrent C variant (PAID+EXPIRED in 2 threads), n runs.
Prints full raw responses, final transaction status, EVERY persisted payment event
(type + signature_valid + order_ref) + entitlement count, duplicate/rejected counts
and late-payment markers. Repo files are never touched; each run uses its own
isolated scratch DB.
"""
import os, sys, json, sqlite3, gc, asyncio, tempfile, time, concurrent.futures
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

def one_webhook(client, token, order_ref, event_type):
    """Post a single webhook; return (status_code, body_text)."""
    body = json.dumps({"event": event_type, "order_ref": order_ref, "amount": 25000})
    r = client.post("/api/payment/webhook", json={"raw_body": body, "signature": None},
                    headers={"Authorization": "Bearer " + token})
    return r.status_code, r.text[:200], r.headers.get("content-type")

def run_A():
    """A: EXPIRED commits first, then PAID arrives."""
    db = os.path.join(tempfile.gettempdir(), "d1gateA.db")
    if os.path.exists(db): os.remove(db)
    fresh_db(db); overrides_for(db)
    c = TestClient(app)
    tok = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
    oref = "ORD-A-905"
    r1 = one_webhook(c, tok, oref, "payment.expired")
    r2 = one_webhook(c, tok, oref, "payment.success")
    st, sess, ev, ent, notes = pull_state(oref, db)
    evs = events_of(oref, db)
    c.close(); app.dependency_overrides.clear(); gc.collect()
    print(f"A   POST1(expired)={r1[0]} body={r1[1]}")
    print(f"A   POST2(success)= {r2[0]} body={r2[1]}")
    print(f"A   FINAL txn={st} sess={sess} events={ev} evs={evs} ent={ent} notes={notes!r}")
    return dict(kind="A", codes=[r1[0], r2[0]], txn=st, sess=sess, events=evs, ent=ent)

def run_B():
    """B: PAID commits first, then EXPIRED arrives."""
    db = os.path.join(tempfile.gettempdir(), "d1gateB.db")
    if os.path.exists(db): os.remove(db)
    fresh_db(db); overrides_for(db)
    c = TestClient(app)
    tok = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
    oref = "ORD-B-905"
    r1 = one_webhook(c, tok, oref, "payment.success")
    r2 = one_webhook(c, tok, oref, "payment.expired")
    st, sess, ev, ent, notes = pull_state(oref, db)
    evs = events_of(oref, db)
    c.close(); app.dependency_overrides.clear(); gc.collect()
    print(f"B   POST1(success)={r1[0]} body={r1[1]}")
    print(f"B   POST2(expired)= {r2[0]} body={r2[1]}")
    print(f"B   FINAL txn={st} sess={sess} events={ev} ent={ent} notes={notes!r}")
    return dict(kind="B", codes=[r1[0], r2[0]], txn=st, sess=sess, events=evs, ent=ent)

def run_seq_C(n):
    """C variant S: same seed, events sent sequentially, n runs."""
    out = []
    for i in range(n):
        db = os.path.join(tempfile.gettempdir(), f"d1gateS{i}.db")
        if os.path.exists(db): os.remove(db)
        fresh_db(db); overrides_for(db)
        c = TestClient(app)
        tok = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
        oref = f"ORD-S{i}"
        r1 = one_webhook(c, tok, oref, "payment.success")
        r2 = one_webhook(c, tok, oref, "payment.expired")
        st, sess, ev, ent, notes = pull_state(oref, db)
        evs = events_of(oref, db)
        c.close(); app.dependency_overrides.clear(); gc.collect()
        print(f"S{i} POST1(success)={r1[0]} POST2(expired)={r2[0]} FINAL txn={st} sess={sess} evs={evs} ent={ent} notes={notes!r}")
        out.append(dict(kind=f"S{i}", codes=[r1[0], r2[0]], txn=st, sess=sess, events=evs, ent=ent, notes=notes))
    return out

def run_conc_C(n):
    """C variant K: PAID+EXPIRED sent concurrently per run, n runs."""
    out = []
    for i in range(n):
        db = os.path.join(tempfile.gettempdir(), f"d1gateK{i}.db")
        if os.path.exists(db): os.remove(db)
        fresh_db(db); overrides_for(db)
        c = TestClient(app)
        tok = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
        oref = f"ORD-K{i}"
        def post_one(evt):
            return one_webhook(c, tok, oref, evt)
        with concurrent.futures.ThreadPoolExecutor(2) as ex:
            codes = list(ex.map(lambda e: post_one(e), ["payment.success","payment.expired"]))
        st, sess, ev, ent, notes = pull_state(oref, db)
        evs = events_of(oref, db)
        c.close(); app.dependency_overrides.clear(); gc.collect()
        print(f"K{i} POSTs={codes} FINAL txn={st} sess={sess} evs={evs} ent={ent} notes={notes!r}")
        out.append(dict(kind=f"K{i}", codes=codes, txn=st, sess=sess, events=evs, ent=ent, notes=notes))
    return out

print("BRIDGE: providers:", [(x.name, x.__class__.__name__) for x in list_providers()])
print("BRIDGE verify(None)=", list_providers()[0].verify_signature(b"{}", None))

A = run_A(); print()
B = run_B(); print()
print("=== sequential C variant (S): PAID then EXPIRED, 10 runs ===")
S = run_seq_C(10)
print("\n=== concurrent C variant (K): 20 runs ===")
K = run_conc_C(20)
print("\n# SUMMARY")
print("A:", A)
print("B:", B)
print("S:", S)
print("K:", K)
