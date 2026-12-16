"""
D1 FINAL GATE — concurrent PAID/EXPIRED audit probe (scratch-only, read-only for the repo).
Per-run isolated scratch DB. Harness-style overrides, SimulationProvider offline contract.
Outputs: raw HTTP codes, final txn status, all persisted payment_events (type + identity)
         + signature_valid + order_ref, entitlement count, duplicate/rejected counts,
         late-payment markers, and whether any event disappeared from the trail.
"""
import os, sys, json, sqlite3, gc, asyncio, time
from pathlib import Path
sys.path.insert(0, r"D:\PERCODINGAN AI\Xinoobie-Photobooth\src")
from starlette.testclient import TestClient
from api.main import app
from api.payment import _session as _pay_sess
from database.database import Database
from payment_engine.providers import list_providers
import asyncio as a

REPO = r"D:\PERCODINGAN AI\Xinoobie-Photobooth"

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
        async with Database(db).session_factory() as s:
            return s
    from api.main import _session as _MAIN_SESS
    app.dependency_overrides[_MAIN_SESS] = _test_session
    app.dependency_overrides[_pay_sess] = _test_session

def webhook_events(order_ref):
    c = sqlite3.connect(db_path)
    rows = c.execute("SELECT event_type, signature_valid FROM payment_events WHERE order_ref=? ORDER BY rowid", (order_ref,)).fetchall()
    c.close()
    return rows

def pull_state(order_ref):
    c = sqlite3.connect(db_path)
    txn = c.execute("SELECT status FROM transactions WHERE id=905").fetchone()[0]
    sess = c.execute("SELECT status FROM sessions WHERE id=905").fetchone()[0]
    ev = c.execute("SELECT COUNT(*) FROM payment_events WHERE order_ref=?", (order_ref,)).fetchone()[0]
    ent = c.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]
    notes = c.execute("SELECT notes FROM sessions WHERE id=905").fetchone()[0]
    c.close()
    return txn, sess, ev, ent, notes

def post_h(body, sig=None):
    return c.post("/api/payment/webhook", json={"raw_body": body, "signature": sig},
                  headers={"Authorization": "Bearer " + TOKEN}).status_code

def run_scenario_A():
    """EXPIRED commits first, then PAID arrives."""
    global db_path
    db_path = os.path.join(tempfile.gettempdir(), "d1gateA.db")
    if os.path.exists(db_path): os.remove(db_path)
    fresh_db(db_path); overrides_for(db_path)
    c = TestClient(app)
    TOKEN = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
    r1 = c.post("/api/payment/webhook", json={"raw_body": json.dumps({"event":"payment.expired","order_ref":"ORD-X-905","amount":25000}), "signature": None},
                headers={"Authorization": "Bearer " + TOKEN})
    r2 = c.post("/api/payment/webhook", json={"raw_body": json.dumps({"event":"payment.success","order_ref":"ORD-X-905","amount":25000}), "signature": None},
                headers={"Authorization": "Bearer " + TOKEN})
    e1, e2 = r1.status_code, r2.status_code
    print("A e1 full:", r1.status_code, r1.text[:120], r1.headers.get("content-type"))
    print("A e2 full:", r2.status_code, r2.text[:120], r2.headers.get("content-type"))
    time.sleep(0.3)
    st, ses, ne, ent, nts = pull_state("ORD-X-905")
    evs = webhook_events("ORD-X-905")
    c.close(); app.dependency_overrides.clear(); gc.collect()
    return dict(scenario="A expired-first", e1=e1, e2=e2, txn=st, sess=ses,
                events=evs, nevents=ne, ent=ent, notes=nts)

def run_scenario_B():
    """PAID commits first, then EXPIRED arrives."""
    global db_path
    db_path = os.path.join(tempfile.gettempdir(), "d1gateB.db")
    if os.path.exists(db_path): os.remove(db_path)
    fresh_db(db_path); overrides_for(db_path)
    c = TestClient(app)
    TOKEN = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
    s1 = c.post("/api/payment/webhook", json={"raw_body": json.dumps({"event":"payment.success","order_ref":"ORD-X-905","amount":25000}), "signature": None},
                headers={"Authorization": "Bearer " + TOKEN})
    s2 = c.post("/api/payment/webhook", json={"raw_body": json.dumps({"event":"payment.expired","order_ref":"ORD-X-905","amount":25000}), "signature": None},
                headers={"Authorization": "Bearer " + TOKEN})
    print("B s1 full:", s1.status_code, s1.text[:120], s1.headers.get("content-type"))
    print("B s2 full:", s2.status_code, s2.text[:120], s2.headers.get("content-type"))
    st, ses, ne, ent, nts = pull_state("ORD-X-905")
    evs = webhook_events("ORD-X-905")
    c.close(); app.dependency_overrides.clear(); gc.collect()
    return dict(scenario="B paid-first", s1=s1, s2=s2, txn=st, sess=ses,
                events=evs, nevents=ne, ent=ent, notes=nts)

def run_scenario_C(r):
    """Simultaneous PAID + EXPIRED (unique order_ref per run)."""
    global db_path
    db_path = os.path.join(tempfile.gettempdir(), f"d1gateC{r}.db")
    if os.path.exists(db_path): os.remove(db_path)
    fresh_db(db_path); overrides_for(db_path)
    c = TestClient(app)
    TOKEN = c.post("/api/auth/login", json={"username":"admin","password":"admin123"}).json()["token"]
    oref = f"ORD-C{r}"
    def post_one(evt):
        r = c.post("/api/payment/webhook", json={"raw_body": json.dumps({"event":evt,"order_ref":oref,"amount":25000}), "signature": None},
                   headers={"Authorization": "Bearer " + TOKEN})
        return r.status_code, r.text[:60], r.headers.get("content-type")
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        codes = list(ex.map(lambda e: post_one(e), ["payment.success","payment.expired"]))
    st, ses, ne, ent, nts = pull_state(oref)
    evs = webhook_events(oref)
    c.close(); app.dependency_overrides.clear(); gc.collect()
    dup = sum(1 for _ in evs) - 1
    return dict(scenario=f"C-20x r{r}", codes=codes, txn=st, sess=ses,
                events=evs, nevents=ne, ent=ent, notes=nts, dup=dup)

# ── executions ──────────────────────────────────────────────────────────
import tempfile
print("BRIDGE snapshot: providers:", [(x.name, x.__class__.__name__) for x in list_providers()])
print("BRIDGE verify(None)=", list_providers()[0].verify_signature(b"{}", None))

results = []
results.append(run_scenario_A())
results.append(run_scenario_B())
for i in range(20):
    results.append(run_scenario_C(i))

print("\n# RESULT TABLE (raw)")
print("case | e1/s1 | e2/s2 | final_txn | final_sess | events (type,sig) | n_ev | ent | notes")
for r_ in results:
    evs = r_["events"]
    evs_s = ",".join(f"{t}({sv})" for t, sv in evs) or "-"
    print(f"{r_['scenario']} | {r_.get('e1')}/{r_.get('s1')} | {r_.get('e2')}/{r_.get('s2')} | {r_['txn']} | {r_['sess']} | [{evs_s}] | {r_['nevents']} | {r_['ent']} | {r_['notes']!r}")

# ── invariant verdicts from actual rows ────────────────────────────────
paid_rows = [r_ for r_ in results if r_["txn"] == "paid"]
expired_rows = [r_ for r_ in results if r_["txn"] == "expired"]
print("\n# INVARIANT CHECK")
print("invariants-pending->paid-or-expired: n_runs", len(results),
      "| final paid:", len(paid_rows), "| final expired:", len(expired_rows))
print("PAID-never-demoted: no run went pending -> cancelled/failed/other:", set(r_["txn"] for r_ in results))
print("PAID-committed runs:", [r_["scenario"] for r_ in paid_rows])
print("EXPIRED-committed-preceding-late-PAID: presence of 'success(1)' rows in runs whose final txn=paid:",
      [r_["scenario"] for r_ in paid_rows if any(t=="payment.success" and sv==1 for t,sv in r_["events"])])
print("EXPIRED-committed-preceding-late-PAID: presence of 'success(1)' in expired-final runs:",
      [r_["scenario"] for r_ in expired_rows if any(t=="payment.success" and sv==1 for t,sv in r_["events"])])
print("entitlement count total:", sum(r_["ent"] for r_ in results), "(expect 0: no approved late transition)")
print("duplicate/rejected rows:", sum(r_.get("dup",0) for r_ in results))
