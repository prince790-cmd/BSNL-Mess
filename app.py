from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List
import sqlite3
import json

app = FastAPI(title="MessPulse AI")
SUPER_ADMIN_PIN = "prince2026"

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def get_db():
    conn = sqlite3.connect("mess_pulse.db")
    conn.row_factory = sqlite3.Row
    return conn

def get_admin_role(pin: str):
    if not pin:
        return None
    if pin == SUPER_ADMIN_PIN:
        return {"name": "Prince (Super Admin)", "role": "super"}
    conn = get_db()
    row = conn.execute("SELECT name FROM core_admins WHERE pin = ?", (pin,)).fetchone()
    conn.close()
    return {"name": row["name"], "role": "core"} if row else None

def require_any_admin(x_admin_pin: str = Header(None)):
    admin = get_admin_role(x_admin_pin)
    if not admin:
        raise HTTPException(status_code=403, detail="Unauthorized!")
    return admin

def require_super_admin(x_admin_pin: str = Header(None)):
    if x_admin_pin != SUPER_ADMIN_PIN:
        raise HTTPException(status_code=403, detail="Only Super Admin allowed!")

@app.on_event("startup")
def init_tables():
    conn = get_db()
    conn.execute("CREATE TABLE IF NOT EXISTS mess_reviews (id INTEGER PRIMARY KEY AUTOINCREMENT, student_name TEXT, meal TEXT, rating INTEGER, comment TEXT, sentiment TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS daily_menu (meal TEXT PRIMARY KEY, items TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS dynamic_polls (id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT, options_json TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS poll_votes (poll_id INTEGER, voter_key TEXT, opt_idx INTEGER, PRIMARY KEY (poll_id, voter_key))")
    conn.execute("CREATE TABLE IF NOT EXISTS core_admins (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, pin TEXT UNIQUE)")
    if conn.execute("SELECT COUNT(*) as c FROM daily_menu").fetchone()["c"] == 0:
        conn.executemany("INSERT INTO daily_menu (meal, items) VALUES (?, ?)", [
            ("Breakfast", "Aloo Paratha, Curd, Tea"),
            ("Lunch", "Rajma Chawal, Mix Veg, Roti, Salad"),
            ("Snacks", "Samosa, Green Chutney, Coffee"),
            ("Dinner", "Paneer Butter Masala, Dal Fry, Jeera Rice, Roti")
        ])
    conn.commit()
    conn.close()

class MessIn(BaseModel):
    student_name: str
    meal: str
    rating: int
    comment: str

class MenuIn(BaseModel):
    meal: str
    items: str

class DynamicPollIn(BaseModel):
    question: str
    options: List[str]

class AdminCheck(BaseModel):
    pin: str

class NewAdminIn(BaseModel):
    name: str
    pin: str

@app.get("/", response_class=HTMLResponse)
def home():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()

@app.get("/script.js")
def serve_js():
    return FileResponse("script.js", media_type="application/javascript")

@app.get("/manifest.json")
def serve_manifest():
    return FileResponse("manifest.json", media_type="application/manifest+json")

@app.get("/sw.js")
def serve_sw():
    return FileResponse("sw.js", media_type="application/javascript")


@app.post("/admin/verify")
def check_admin_pin(data: AdminCheck):
    admin = get_admin_role(data.pin)
    if admin:
        return {"valid": True, "name": admin["name"], "role": admin["role"]}
    raise HTTPException(status_code=403, detail="Galat PIN!")

@app.get("/admin/team")
def list_core_admins(x_admin_pin: str = Header(None)):
    require_super_admin(x_admin_pin)
    conn = get_db()
    rows = [dict(r) for r in conn.execute("SELECT id, name, pin FROM core_admins ORDER BY id ASC").fetchall()]
    conn.close()
    return {"admins": rows}

@app.post("/admin/team")
def create_core_admin(data: NewAdminIn, x_admin_pin: str = Header(None)):
    require_super_admin(x_admin_pin)
    conn = get_db()
    if conn.execute("SELECT COUNT(*) as c FROM core_admins").fetchone()["c"] >= 5:
        conn.close()
        raise HTTPException(status_code=400, detail="Max 5 Core Admins allowed!")
    try:
        conn.execute("INSERT INTO core_admins (name, pin) VALUES (?, ?)", (data.name.strip(), data.pin.strip()))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        raise HTTPException(status_code=400, detail="PIN already exists!")
    conn.close()
    return {"ok": True}

@app.delete("/admin/team/{admin_id}")
def remove_core_admin(admin_id: int, x_admin_pin: str = Header(None)):
    require_super_admin(x_admin_pin)
    conn = get_db()
    conn.execute("DELETE FROM core_admins WHERE id = ?", (admin_id,))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/menu/")
def set_menu(data: MenuIn, x_admin_pin: str = Header(None)):
    require_any_admin(x_admin_pin)
    conn = get_db()
    conn.execute("INSERT OR REPLACE INTO daily_menu (meal, items) VALUES (?, ?)", (data.meal, data.items))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/polls/")
def new_poll(data: DynamicPollIn, x_admin_pin: str = Header(None)):
    require_any_admin(x_admin_pin)
    clean_opts = [{"text": o.strip(), "votes": 0} for o in data.options if o.strip()]
    if len(clean_opts) < 2:
        raise HTTPException(status_code=400, detail="Kam se kam 2 options dalein!")
    conn = get_db()
    conn.execute("INSERT INTO dynamic_polls (question, options_json) VALUES (?, ?)", (data.question.strip(), json.dumps(clean_opts)))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/polls/{poll_id}/vote/{opt_idx}")
def vote_poll(poll_id: int, opt_idx: int, request: Request, x_device_id: str = Header(None)):
    voter_key = (x_device_id or "").strip() or (request.client.host if request.client else "unknown")
    conn = get_db()

    row = conn.execute("SELECT options_json FROM dynamic_polls WHERE id = ?", (poll_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Poll not found")

    opts = json.loads(row["options_json"])
    if not (0 <= opt_idx < len(opts)):
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid option")

    prev = conn.execute("SELECT opt_idx FROM poll_votes WHERE poll_id = ? AND voter_key = ?", (poll_id, voter_key)).fetchone()

    if prev is not None:
        old_idx = prev["opt_idx"]
        if old_idx == opt_idx:
            conn.close()
            return {"ok": True, "message": "Same option selected"}
        # Purane option se 1 vote kam karein aur naye option mein 1 jodein (Total count same rahega)
        if 0 <= old_idx < len(opts) and opts[old_idx]["votes"] > 0:
            opts[old_idx]["votes"] -= 1
        opts[opt_idx]["votes"] += 1
        conn.execute("UPDATE poll_votes SET opt_idx = ? WHERE poll_id = ? AND voter_key = ?", (opt_idx, poll_id, voter_key))
    else:
        # Pehli baar vote kar raha hai
        opts[opt_idx]["votes"] += 1
        conn.execute("INSERT INTO poll_votes (poll_id, voter_key, opt_idx) VALUES (?, ?, ?)", (poll_id, voter_key, opt_idx))

    conn.execute("UPDATE dynamic_polls SET options_json = ? WHERE id = ?", (json.dumps(opts), poll_id))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/polls/")
def get_poll(request: Request, x_device_id: str = Header(None)):
    voter_key = (x_device_id or "").strip() or (request.client.host if request.client else "unknown")
    conn = get_db()
    row = conn.execute("SELECT * FROM dynamic_polls ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        conn.close()
        return {"poll": None, "user_voted": None}

    voted_row = conn.execute("SELECT opt_idx FROM poll_votes WHERE poll_id = ? AND voter_key = ?", (row["id"], voter_key)).fetchone()
    conn.close()
    return {
        "poll": {"id": row["id"], "question": row["question"], "options": json.loads(row["options_json"])},
        "user_voted": voted_row["opt_idx"] if voted_row else None
    }

@app.delete("/polls/{poll_id}")
def delete_poll(poll_id: int, x_admin_pin: str = Header(None)):
    require_any_admin(x_admin_pin)
    conn = get_db()
    conn.execute("DELETE FROM dynamic_polls WHERE id = ?", (poll_id,))
    conn.execute("DELETE FROM poll_votes WHERE poll_id = ?", (poll_id,))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/mess/")
def add_mess(data: MessIn):
    good = {"tasty", "good", "great", "awesome", "best", "fresh", "yummy", "nice", "love", "hot", "delicious"}
    bad = {"bad", "worst", "cold", "watery", "salty", "stale", "poor", "oily", "raw", "hard", "tasteless"}
    words = set(data.comment.lower().split())
    sentiment = "Positive" if (data.rating >= 4 or words.intersection(good)) else ("Negative" if (data.rating <= 2 or words.intersection(bad)) else "Neutral")
    name = data.student_name.strip() if data.student_name.strip() else "Hosteller"
    conn = get_db()
    conn.execute("INSERT INTO mess_reviews (student_name, meal, rating, comment, sentiment) VALUES (?, ?, ?, ?, ?)", (name, data.meal, data.rating, data.comment, sentiment))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.get("/mess/")
def list_mess():
    conn = get_db()
    stats = conn.execute("SELECT COUNT(*) as total, COALESCE(ROUND(AVG(rating), 1), 0) as avg_rating FROM mess_reviews").fetchone()
    total_votes, overall_avg = stats["total"], stats["avg_rating"]
    menu_map = {r["meal"]: r["items"] for r in conn.execute("SELECT * FROM daily_menu").fetchall()}
    meal_cards = []
    for m in ["Breakfast", "Lunch", "Snacks", "Dinner"]:
        row = conn.execute("SELECT COUNT(*) as cnt, COALESCE(ROUND(AVG(rating), 1), 0) as avg_r FROM mess_reviews WHERE meal = ?", (m,)).fetchone()
        meal_cards.append({"meal": m, "menu": menu_map.get(m, "Not updated"), "avg": row["avg_r"], "votes": row["cnt"]})
    pos_cnt = conn.execute("SELECT COUNT(*) as c FROM mess_reviews WHERE sentiment = 'Positive'").fetchone()["c"]
    neg_cnt = conn.execute("SELECT COUNT(*) as c FROM mess_reviews WHERE sentiment = 'Negative'").fetchone()["c"]
    recent = [dict(r) for r in conn.execute("SELECT * FROM mess_reviews ORDER BY id DESC LIMIT 30").fetchall()]
    conn.close()
    if total_votes == 0:
        verdict = "No votes yet — Check today's menu & rate!"
    elif overall_avg >= 4.0:
        verdict = f"{overall_avg} ★ ({total_votes} Votes) • Go Eat! Food is Great Today"
    elif overall_avg >= 2.8:
        verdict = f"{overall_avg} ★ ({total_votes} Votes) • Average Food ({pos_cnt} Happy, {neg_cnt} Unhappy)"
    else:
        verdict = f"{overall_avg} ★ ({total_votes} Votes) • Poor Food Alert! Better Order Outside"
    return {"reviews": recent, "verdict": verdict, "meal_cards": meal_cards}
@app.delete("/mess/{item_id}")
def del_mess(item_id: int, x_admin_pin: str = Header(None)):
 require_any_admin(x_admin_pin)
 conn = get_db()
 conn.execute("DELETE FROM mess_reviews WHERE id = ?", (item_id,))
 conn.commit()
 conn.close()
 return {"ok": True}