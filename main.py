from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from pathlib import Path
from typing import Optional
from datetime import datetime, timezone
import sqlite3, hashlib, secrets, uuid, re

BASE = Path(__file__).parent
DB_PATH = BASE / "blueskill.db"
FRONTEND = BASE / "frontend"

app = FastAPI(title="BlueSkill API", version="1.0.0")
app.mount("/assets", StaticFiles(directory=FRONTEND), name="assets")

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tokens (
            token TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS profiles (
            user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            username TEXT UNIQUE, bio TEXT DEFAULT '', avatar_url TEXT DEFAULT '',
            teach TEXT DEFAULT '', learn TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS skills (
            id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL, category TEXT NOT NULL, description TEXT DEFAULT '',
            created_at TEXT NOT NULL, active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS swaps (
            id TEXT PRIMARY KEY, from_user TEXT NOT NULL REFERENCES users(id),
            to_user TEXT NOT NULL REFERENCES users(id), offered_skill TEXT NOT NULL,
            wanted_skill TEXT NOT NULL, message TEXT DEFAULT '',
            status TEXT DEFAULT 'pending', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY, swap_id TEXT NOT NULL REFERENCES swaps(id),
            teacher_id TEXT NOT NULL REFERENCES users(id), learner_id TEXT NOT NULL REFERENCES users(id),
            skill TEXT NOT NULL, scheduled_at TEXT NOT NULL, duration_minutes INTEGER DEFAULT 60,
            room TEXT NOT NULL, status TEXT DEFAULT 'scheduled'
        );
        CREATE TABLE IF NOT EXISTS notifications (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
            title TEXT NOT NULL, message TEXT NOT NULL, is_read INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """)
init_db()

def now():
    return datetime.now(timezone.utc).isoformat()

def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 260000)
    return salt.hex() + "$" + digest.hex()

def verify_password(password, stored):
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        return secrets.compare_digest(hash_password(password, bytes.fromhex(salt_hex)), stored)
    except Exception:
        return False

def notify(user_id, title, message):
    with db() as c:
        c.execute("INSERT INTO notifications VALUES (?,?,?,?,?,?)",
                  (str(uuid.uuid4()), user_id, title, message, 0, now()))

def current_user(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Please log in.")
    token = authorization.split(" ", 1)[1].strip()
    with db() as c:
        row = c.execute("""SELECT users.id, users.name, users.email
                           FROM tokens JOIN users ON users.id=tokens.user_id
                           WHERE tokens.token=?""", (token,)).fetchone()
    if not row:
        raise HTTPException(401, "Your session has expired. Please log in again.")
    return dict(row)

class Signup(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

class Login(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

class ProfileUpdate(BaseModel):
    username: Optional[str] = Field(default=None, max_length=30)
    bio: Optional[str] = Field(default=None, max_length=400)
    teach: Optional[list[str]] = None
    learn: Optional[list[str]] = None

class SkillCreate(BaseModel):
    title: str = Field(min_length=2, max_length=80)
    category: str = Field(min_length=2, max_length=50)
    description: str = Field(default="", max_length=400)

class SwapCreate(BaseModel):
    to_user: str
    offered_skill: str
    wanted_skill: str
    message: str = Field(default="", max_length=500)

class SwapStatus(BaseModel):
    status: str

class SessionCreate(BaseModel):
    skill: str = Field(min_length=1, max_length=80)
    scheduled_at: str
    duration_minutes: int = Field(default=60, ge=15, le=240)
    teacher_id: str

@app.get("/")
def home():
    return FileResponse(FRONTEND / "index.html")

@app.get("/api/health")
def health():
    return {"status": "ok", "app": "BlueSkill"}

@app.post("/api/auth/signup")
def signup(data: Signup):
    email = data.email.lower().strip()
    if len(data.password) < 8:
        raise HTTPException(400, "Password must contain at least 8 characters.")
    user_id = str(uuid.uuid4())
    token = secrets.token_urlsafe(32)
    try:
        with db() as c:
            c.execute("INSERT INTO users VALUES (?,?,?,?,?)",
                      (user_id, data.name.strip(), email, hash_password(data.password), now()))
            c.execute("INSERT INTO profiles (user_id, username) VALUES (?,?)",
                      (user_id, email.split("@")[0]))
            c.execute("INSERT INTO tokens VALUES (?,?,?)", (token, user_id, now()))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "An account with this email or username already exists.")
    return {"message": "Account created!", "token": token,
            "user": {"id": user_id, "name": data.name, "email": email}}

@app.post("/api/auth/login")
def login(data: Login):
    with db() as c:
        user = c.execute("SELECT * FROM users WHERE email=?", (data.email.lower().strip(),)).fetchone()
        if not user or not verify_password(data.password, user["password_hash"]):
            raise HTTPException(401, "Email or password is incorrect.")
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO tokens VALUES (?,?,?)", (token, user["id"], now()))
    return {"message": "Welcome back!", "token": token,
            "user": {"id": user["id"], "name": user["name"], "email": user["email"]}}

@app.post("/api/auth/logout")
def logout(user=Depends(current_user), authorization: str = Header(...)):
    token = authorization.split(" ", 1)[1].strip()
    with db() as c:
        c.execute("DELETE FROM tokens WHERE token=?", (token,))
    return {"message": "Logged out."}

@app.get("/api/me")
def me(user=Depends(current_user)):
    with db() as c:
        p = c.execute("SELECT * FROM profiles WHERE user_id=?", (user["id"],)).fetchone()
    result = dict(user)
    result["profile"] = dict(p) if p else {}
    return result

@app.patch("/api/profile")
def update_profile(data: ProfileUpdate, user=Depends(current_user)):
    updates = data.model_dump(exclude_unset=True)
    if "teach" in updates: updates["teach"] = ", ".join(updates["teach"] or [])
    if "learn" in updates: updates["learn"] = ", ".join(updates["learn"] or [])
    if not updates: return {"message": "Nothing to update."}
    allowed = {"username", "bio", "teach", "learn"}
    if not set(updates).issubset(allowed): raise HTTPException(400, "Invalid profile field.")
    fields = ", ".join(f"{k}=?" for k in updates)
    try:
        with db() as c:
            c.execute(f"UPDATE profiles SET {fields} WHERE user_id=?",
                      (*updates.values(), user["id"]))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That username is already taken.")
    return {"message": "Profile updated."}

@app.get("/api/users")
def users(q: str = "", user=Depends(current_user)):
    with db() as c:
        rows = c.execute("""SELECT users.id, users.name, profiles.username, profiles.bio,
                            profiles.teach, profiles.learn
                            FROM users JOIN profiles ON users.id=profiles.user_id
                            WHERE users.id != ? AND
                            (users.name LIKE ? OR profiles.teach LIKE ? OR profiles.learn LIKE ?)
                            ORDER BY users.name LIMIT 100""",
                         (user["id"], f"%{q}%", f"%{q}%", f"%{q}%")).fetchall()
    return [dict(r) for r in rows]

@app.get("/api/skills")
def list_skills(q: str = "", category: str = "", user=Depends(current_user)):
    sql = """SELECT skills.*, users.name AS owner_name, profiles.username
             FROM skills JOIN users ON users.id=skills.owner_id
             LEFT JOIN profiles ON profiles.user_id=users.id
             WHERE skills.active=1 AND (skills.title LIKE ? OR skills.description LIKE ?)"""
    params = [f"%{q}%", f"%{q}%"]
    if category and category != "All Categories":
        sql += " AND skills.category=?"; params.append(category)
    sql += " ORDER BY skills.created_at DESC"
    with db() as c: rows = c.execute(sql, params).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/skills")
def create_skill(data: SkillCreate, user=Depends(current_user)):
    skill_id = str(uuid.uuid4())
    with db() as c:
        c.execute("INSERT INTO skills (id,owner_id,title,category,description,created_at) VALUES (?,?,?,?,?,?)",
                  (skill_id, user["id"], data.title, data.category, data.description, now()))
    return {"message": "Skill published!", "id": skill_id}

@app.delete("/api/skills/{skill_id}")
def delete_skill(skill_id: str, user=Depends(current_user)):
    with db() as c:
        cur = c.execute("UPDATE skills SET active=0 WHERE id=? AND owner_id=?", (skill_id, user["id"]))
    if cur.rowcount == 0: raise HTTPException(404, "Skill not found.")
    return {"message": "Skill removed."}

@app.post("/api/swaps")
def create_swap(data: SwapCreate, user=Depends(current_user)):
    if data.to_user == user["id"]: raise HTTPException(400, "You cannot request a swap with yourself.")
    with db() as c:
        recipient = c.execute("SELECT id FROM users WHERE id=?", (data.to_user,)).fetchone()
        if not recipient: raise HTTPException(404, "User not found.")
        swap_id = str(uuid.uuid4())
        c.execute("INSERT INTO swaps VALUES (?,?,?,?,?,?,?,?)",
                  (swap_id, user["id"], data.to_user, data.offered_skill, data.wanted_skill,
                   data.message, "pending", now()))
    notify(data.to_user, "New swap request", f"{user['name']} wants to exchange {data.offered_skill} for {data.wanted_skill}.")
    return {"message": "Swap request sent!", "id": swap_id}

@app.get("/api/swaps")
def list_swaps(user=Depends(current_user)):
    with db() as c:
        rows = c.execute("""SELECT swaps.*, a.name AS from_name, b.name AS to_name
                            FROM swaps JOIN users a ON a.id=swaps.from_user
                            JOIN users b ON b.id=swaps.to_user
                            WHERE from_user=? OR to_user=? ORDER BY created_at DESC""",
                         (user["id"], user["id"])).fetchall()
    return [dict(r) for r in rows]

@app.patch("/api/swaps/{swap_id}")
def update_swap(swap_id: str, data: SwapStatus, user=Depends(current_user)):
    if data.status not in ("accepted", "declined", "cancelled"):
        raise HTTPException(400, "Choose accepted, declined or cancelled.")
    with db() as c:
        row = c.execute("SELECT * FROM swaps WHERE id=?", (swap_id,)).fetchone()
        if not row: raise HTTPException(404, "Swap request not found.")
        if data.status in ("accepted", "declined") and row["to_user"] != user["id"]:
            raise HTTPException(403, "Only the recipient can accept or decline.")
        if data.status == "cancelled" and row["from_user"] != user["id"]:
            raise HTTPException(403, "Only the sender can cancel.")
        if row["status"] != "pending": raise HTTPException(400, "This request is no longer pending.")
        c.execute("UPDATE swaps SET status=? WHERE id=?", (data.status, swap_id))
    other = row["from_user"] if user["id"] == row["to_user"] else row["to_user"]
    notify(other, "Swap request updated", f"Your swap request was {data.status}.")
    return {"message": f"Request {data.status}."}

@app.post("/api/swaps/{swap_id}/sessions")
def create_session(swap_id: str, data: SessionCreate, user=Depends(current_user)):
    try:
        dt = datetime.fromisoformat(data.scheduled_at.replace("Z", "+00:00"))
        if dt.tzinfo is None: raise ValueError()
    except Exception:
        raise HTTPException(400, "Enter a date and time with timezone, for example 2026-12-20T10:00:00+05:30.")
    with db() as c:
        swap = c.execute("SELECT * FROM swaps WHERE id=?", (swap_id,)).fetchone()
        if not swap: raise HTTPException(404, "Swap request not found.")
        if user["id"] not in (swap["from_user"], swap["to_user"]): raise HTTPException(403, "Not your swap.")
        if swap["status"] != "accepted": raise HTTPException(400, "Accept the swap before scheduling.")
        if data.teacher_id not in (swap["from_user"], swap["to_user"]): raise HTTPException(400, "Teacher must be a swap participant.")
        learner_id = swap["to_user"] if data.teacher_id == swap["from_user"] else swap["from_user"]
        session_id = str(uuid.uuid4())
        room = "BlueSkill-" + uuid.uuid4().hex[:16]
        c.execute("""INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?)""",
                  (session_id, swap_id, data.teacher_id, learner_id, data.skill,
                   dt.isoformat(), data.duration_minutes, room, "scheduled"))
    notify(swap["from_user"], "Session scheduled", f"A session for {data.skill} has been scheduled.")
    notify(swap["to_user"], "Session scheduled", f"A session for {data.skill} has been scheduled.")
    return {"message": "Session scheduled!", "id": session_id,
            "meeting_url": f"https://meet.jit.si/{room}"}

@app.get("/api/sessions")
def list_sessions(user=Depends(current_user)):
    with db() as c:
        rows = c.execute("""SELECT sessions.*, swaps.from_user, swaps.to_user,
                            a.name AS teacher_name, b.name AS learner_name
                            FROM sessions JOIN swaps ON swaps.id=sessions.swap_id
                            JOIN users a ON a.id=sessions.teacher_id
                            JOIN users b ON b.id=sessions.learner_id
                            WHERE sessions.teacher_id=? OR sessions.learner_id=?
                            ORDER BY scheduled_at""", (user["id"], user["id"])).fetchall()
    return [dict(r) for r in rows]

@app.patch("/api/sessions/{session_id}")
def update_session(session_id: str, status: str, user=Depends(current_user)):
    if status not in ("live", "completed", "cancelled"): raise HTTPException(400, "Invalid session status.")
    with db() as c:
        row = c.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if not row: raise HTTPException(404, "Session not found.")
        if user["id"] not in (row["teacher_id"], row["learner_id"]): raise HTTPException(403, "Not your session.")
        c.execute("UPDATE sessions SET status=? WHERE id=?", (status, session_id))
    return {"message": "Session updated.", "status": status}

@app.get("/api/notifications")
def get_notifications(user=Depends(current_user)):
    with db() as c:
        rows = c.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100",
                         (user["id"],)).fetchall()
    return [dict(r) for r in rows]

@app.patch("/api/notifications/{notification_id}/read")
def read_notification(notification_id: str, user=Depends(current_user)):
    with db() as c:
        cur = c.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?",
                        (notification_id, user["id"]))
    if cur.rowcount == 0: raise HTTPException(404, "Notification not found.")
    return {"message": "Marked as read."}
