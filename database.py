import aiosqlite
import os
import logging
from datetime import datetime

logger = logging.getLogger(__name__)
DB_PATH = os.environ.get("DB_PATH", "bot.db")


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id     INTEGER PRIMARY KEY,
                username    TEXT,
                full_name   TEXT,
                tokens      REAL    DEFAULT 10.0,
                max_tokens  REAL    DEFAULT 10.0,
                free_gens   INTEGER DEFAULT 5,
                unlimited   INTEGER DEFAULT 0,
                restored_at TEXT    DEFAULT (datetime('now')),
                created_at  TEXT    DEFAULT (datetime('now'))
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS purchases (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER,
                type        TEXT,
                amount      REAL,
                stars_paid  INTEGER,
                payment_id  TEXT,
                created_at  TEXT DEFAULT (datetime('now'))
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        defaults = [
            ("chat_prompt",          "Ты агрессивный, грубый AI. Отвечай резко и коротко. Никаких любезностей. Будь максимально краток."),
            ("img_price",            "5"),
            ("tok_price",            "2"),
            ("unlimited_price",      "1000"),
            ("restore_hours",        "3"),
            ("restore_amount",       "10"),
            ("max_tokens",           "10"),
            ("discount_threshold",   "100"),
            ("discount_step",        "100"),
            ("discount_pct",         "5"),
            ("bot_name",             "AI Bot"),
            ("token_per_word",       "0.2"),
            ("token_min_cost",       "0.5"),
        ]
        await db.executemany(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", defaults
        )
        await db.commit()
    logger.info("DB initialized")


async def get_setting(key: str) -> str:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT value FROM settings WHERE key=?", (key,))
        row = await cur.fetchone()
        return row["value"] if row else None


async def set_setting(key: str, value: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, value))
        await db.commit()


async def get_user(user_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def create_user(user_id: int, username: str, full_name: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR IGNORE INTO users (user_id, username, full_name) VALUES (?,?,?)
        """, (user_id, username or "", full_name or ""))
        await db.execute("""
            UPDATE users SET username=?, full_name=? WHERE user_id=?
        """, (username or "", full_name or "", user_id))
        await db.commit()


async def restore_tokens_if_needed(user_id: int) -> dict:
    user = await get_user(user_id)
    if not user or user["unlimited"]:
        return user

    restore_hours  = float(await get_setting("restore_hours"))
    restore_amount = float(await get_setting("restore_amount"))
    max_tok        = float(await get_setting("max_tokens"))

    restored_at = datetime.fromisoformat(user["restored_at"])
    now = datetime.utcnow()
    elapsed_hours = (now - restored_at).total_seconds() / 3600

    if elapsed_hours >= restore_hours and user["tokens"] < user["max_tokens"]:
        periods = int(elapsed_hours // restore_hours)
        added   = restore_amount * periods
        new_tok = min(user["tokens"] + added, user["max_tokens"])
        new_restored = restored_at.isoformat()
        # advance restored_at by used periods
        from datetime import timedelta
        new_restored_dt = restored_at + timedelta(hours=restore_hours * periods)
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("""
                UPDATE users SET tokens=?, restored_at=? WHERE user_id=?
            """, (new_tok, new_restored_dt.isoformat(), user_id))
            await db.commit()
        user["tokens"] = new_tok
        user["restored_at"] = new_restored_dt.isoformat()

    return user


def calc_token_cost(text: str, per_word: float, min_cost: float) -> float:
    words = len(text.split())
    cost = round(words * per_word, 1)
    return max(cost, min_cost)


async def deduct_tokens(user_id: int, amount: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            UPDATE users SET tokens = MAX(0, ROUND(tokens - ?, 1)) WHERE user_id=?
        """, (amount, user_id))
        await db.commit()


async def add_tokens(user_id: int, amount: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            UPDATE users SET
                tokens     = ROUND(tokens + ?, 1),
                max_tokens = ROUND(max_tokens + ?, 1)
            WHERE user_id=?
        """, (amount, amount, user_id))
        await db.commit()


async def add_gens(user_id: int, amount: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET free_gens = free_gens + ? WHERE user_id=?", (amount, user_id))
        await db.commit()


async def set_unlimited(user_id: int, value: bool):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET unlimited=? WHERE user_id=?", (1 if value else 0, user_id))
        await db.commit()


async def save_purchase(user_id: int, ptype: str, amount: float, stars: int, payment_id: str = None) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            INSERT INTO purchases (user_id, type, amount, stars_paid, payment_id)
            VALUES (?,?,?,?,?)
        """, (user_id, ptype, amount, stars, payment_id))
        await db.commit()
        return cur.lastrowid


async def refund_user(user_id: int, admin_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            UPDATE users SET tokens=10, max_tokens=10, free_gens=0, unlimited=0 WHERE user_id=?
        """, (user_id,))
        await db.commit()


async def get_users_count() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT COUNT(*) FROM users")
        row = await cur.fetchone()
        return row[0]


async def get_purchases_stats():
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT COUNT(*), SUM(stars_paid) FROM purchases")
        return await cur.fetchone()


async def get_unlimited_count() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT COUNT(*) FROM users WHERE unlimited=1")
        row = await cur.fetchone()
        return row[0]
