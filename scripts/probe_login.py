import sqlite3, json, asyncio, tempfile
from pathlib import Path
import os, sys
sys.path.insert(0, r"D:\PERCODINGAN AI\Xinoobie-Photobooth\src")
from api.main import app
from api.payment import _session as _pay
from database.database import Database

tmp = Path(r"D:\PERCODINGAN AI\Xinoobie-Photobooth\scripts\probe_login.db")
loop = asyncio.get_event_loop()
loop.run_until_complete(Database(tmp).init_db(create_tables=True))
con = sqlite3.connect(tmp)
con.execute("INSERT OR IGNORE INTO roles (id,name,description,can_manage) VALUES (1,'admin','Administrator',1)")
con.execute("INSERT OR IGNORE INTO users (id,username,password_hash,full_name,role_id,pin_hash,created_at,updated_at,is_active) VALUES (1,'admin','x','Admin',1,'x','2026-11-17T00:00:00Z','2026-11-17T00:00:00Z',1)")
con.execute("INSERT OR IGNORE INTO packages (id,name,photo_count,price,retake_limit,is_enabled,created_at,updated_at) VALUES (900,'Paket Seed',4,25000,3,1,'2026-11-17T00:00:00Z','2026-11-17T00:00:00Z')")
con.execute("INSERT OR IGNORE INTO sessions (id,session_id,user_id,package_id,language,status,started_at,total_photos,total_prints,total_revenue,capture_quota,retake_quota,duration_seconds,print_quota) VALUES (900,'SEED-900',1,900,'id','waiting_payment','2026-11-17T00:00:00Z',4,1,25000,4,3,900,0)")
con.execute("INSERT OR IGNORE INTO transactions (id,session_id,user_id,package_id,amount,payment_method,method_reference,status,refunded_amount,voucher_code,created_at,updated_at) VALUES (900,900,1,900,25000,'cash','SIM-ORDER-882111','pending',0,NULL,'2026-11-17T00:00:00Z','2026-11-17T00:00:00Z')")
con.commit(); con.close()

from starlette.testclient import TestClient
with TestClient(app) as c:
    r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    print("LOGIN", r.status_code, r.text[:200])
    tok = r.json().get("token")
    print("TOKEN", (tok[:70] + "...") if tok else None)
    if tok:
        c.headers["Authorization"] = "Bearer " + tok
        v = c.post("/api/payment/900/verify", json={"amount_received": 25000})
        print("VERIFY", v.status_code, v.text[:150])
