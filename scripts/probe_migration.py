import asyncio, tempfile, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
tmp = Path(tempfile.mkdtemp())
db = tmp / "t.db"
print("db:", db)
from sqlalchemy import text
from database.database import Database

async def main():
    d = Database(db)
    await d.init_db(create_tables=True)
    async with d.session_factory() as s:
        r = await s.execute(text("PRAGMA table_info(transactions)"))
        print("transactions cols:", [x[1] for x in r.fetchall()])
        r2 = await s.execute(text("PRAGMA table_info(payment_events)"))
        print("payment_events cols:", [x[1] for x in r2.fetchall()])

asyncio.run(main())
