from datetime import datetime
from pathlib import Path
import os
import shutil
import uuid
from fastapi import FastAPI, Request, Form, UploadFile, File, HTTPException
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from fastapi.templating import Jinja2Templates

from .database import initialize_database, get_connection, ROOT
from .security import hash_password, verify_password
app = FastAPI(title="CivicConnect Pro")

SESSION_SECRET_KEY = os.getenv("SESSION_SECRET_KEY")

if not SESSION_SECRET_KEY:
    raise RuntimeError("SESSION_SECRET_KEY environment variable is missing.")

app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET_KEY,
    same_site="lax",
    https_only=True
)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
UPLOAD_DIR = ROOT / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")
templates = Jinja2Templates(directory=ROOT / "templates")
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_UPLOAD = 5 * 1024 * 1024

@app.on_event("startup")
def startup():
    initialize_database()

def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M")

def current_user(request):
    uid = request.session.get("user_id")
    if not uid:
        return None
    with get_connection() as conn:
        return conn.execute("SELECT id, name, email, created_at FROM users WHERE id=?", (uid,)).fetchone()

def is_admin(request):
    return bool(request.session.get("admin_id"))

def page(request, template, **context):
    context.update({"request": request, "user": current_user(request), "is_admin": is_admin(request)})
    return templates.TemplateResponse(template, context)

def save_upload(upload: UploadFile | None):
    if not upload or not upload.filename:
        return None
    suffix = Path(upload.filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ValueError("Please upload a JPG, PNG or WEBP image.")
    data = upload.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise ValueError("Image size must be 5 MB or less.")
    if not data:
        return None
    filename = f"{uuid.uuid4().hex}{suffix}"
    (UPLOAD_DIR / filename).write_bytes(data)
    return filename

def remove_upload(filename):
    if filename:
        path = (UPLOAD_DIR / filename).resolve()
        if path.parent == UPLOAD_DIR.resolve() and path.exists():
            path.unlink()

def get_report(report_id):
    with get_connection() as conn:
        return conn.execute("""
            SELECT reports.*, users.name AS reporter_name
            FROM reports LEFT JOIN users ON users.id=reports.user_id
            WHERE reports.id=?
        """, (report_id,)).fetchone()

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    q = request.query_params.get("q", "").strip()
    status = request.query_params.get("status", "").strip()
    category = request.query_params.get("category", "").strip()
    sql = "SELECT * FROM reports WHERE user_id=?"
    args = [user["id"]]
    if q:
        sql += " AND (title LIKE ? OR tracking_id LIKE ? OR area LIKE ?)"
        args += [f"%{q}%"] * 3
    if status in {"Submitted", "In Progress", "Resolved"}:
        sql += " AND status=?"; args.append(status)
    if category in {"Garbage", "Road Damage", "Water Leakage", "Streetlight", "Other"}:
        sql += " AND category=?"; args.append(category)
    sql += " ORDER BY id DESC"
    with get_connection() as conn:
        reports = conn.execute(sql, args).fetchall()
        all_rows = conn.execute("SELECT status FROM reports WHERE user_id=?", (user["id"],)).fetchall()
    stats = {
        "total": len(all_rows),
        "submitted": sum(r["status"] == "Submitted" for r in all_rows),
        "progress": sum(r["status"] == "In Progress" for r in all_rows),
        "resolved": sum(r["status"] == "Resolved" for r in all_rows),
    }
    return page(request, "index.html", reports=reports, stats=stats, q=q, selected_status=status,
                selected_category=category)

@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    if current_user(request): return RedirectResponse("/", status_code=303)
    return page(request, "register.html", error=None)

@app.post("/register")
def register(request: Request, name: str = Form(...), email: str = Form(...),
             password: str = Form(...), confirm_password: str = Form(...)):
    name, email = name.strip(), email.strip().lower()
    if len(name) < 2 or len(password) < 8:
        return page(request, "register.html", error="Enter your name and a password with at least 8 characters.")
    if password != confirm_password:
        return page(request, "register.html", error="Passwords do not match.")
    try:
        with get_connection() as conn:
            cur = conn.execute("INSERT INTO users (name,email,password_hash,created_at) VALUES (?,?,?,?)",
                               (name, email, hash_password(password), now_text()))
            conn.commit()
            request.session.clear()
            request.session["user_id"] = cur.lastrowid
    except Exception:
        return page(request, "register.html", error="This email is already registered. Please log in.")
    return RedirectResponse("/", status_code=303)

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if current_user(request): return RedirectResponse("/", status_code=303)
    return page(request, "login.html", error=None)

@app.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...)):
    with get_connection() as conn:
        user = conn.execute("SELECT * FROM users WHERE email=? COLLATE NOCASE", (email.strip(),)).fetchone()
    if not user or not verify_password(password, user["password_hash"]):
        return page(request, "login.html", error="Incorrect email or password.")
    request.session.clear()
    request.session["user_id"] = user["id"]
    return RedirectResponse("/", status_code=303)

@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)

@app.get("/report", response_class=HTMLResponse)
def report_page(request: Request):
    if not current_user(request): return RedirectResponse("/login", status_code=303)
    return page(request, "report.html", error=None)

@app.post("/report")
def create_report(request: Request, title: str = Form(...), category: str = Form(...),
                  area: str = Form(...), description: str = Form(...),
                  photo: UploadFile | None = File(None)):
    user = current_user(request)
    if not user: return RedirectResponse("/login", status_code=303)
    title, area, description = title.strip(), area.strip(), description.strip()
    if len(title) < 4 or len(area) < 2 or len(description) < 10:
        return page(request, "report.html", error="Please provide a clear title, area and description.")
    if category not in {"Garbage", "Road Damage", "Water Leakage", "Streetlight", "Other"}:
        return page(request, "report.html", error="Please select a valid category.")
    try:
        photo_name = save_upload(photo)
    except ValueError as exc:
        return page(request, "report.html", error=str(exc))
    with get_connection() as conn:
        cur = conn.execute("""
            INSERT INTO reports (title,category,area,description,photo_name,status,created_at,
                                 tracking_id,user_id,updated_at)
            VALUES (?,?,?,?,?,'Submitted',?,?,?,?)
        """, (title, category, area, description, photo_name, now_text(),
              "TEMP", user["id"], now_text()))
        report_id = cur.lastrowid
        tracking_id = f"CIV-{datetime.now().year}-{report_id:04d}"
        conn.execute("UPDATE reports SET tracking_id=? WHERE id=?", (tracking_id, report_id))
        conn.commit()
    return RedirectResponse(f"/report/{report_id}", status_code=303)

@app.get("/report/{report_id}", response_class=HTMLResponse)
def report_detail(request: Request, report_id: int):
    user = current_user(request)
    if not user: return RedirectResponse("/login", status_code=303)
    report = get_report(report_id)
    if not report: raise HTTPException(status_code=404, detail="Report not found")
    if not is_admin(request) and report["user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="You cannot view this report.")
    return page(request, "detail.html", report=report, error=None)

@app.post("/report/{report_id}/feedback")
def feedback(request: Request, report_id: int, rating: int = Form(...), comment: str = Form("")):
    user = current_user(request)
    if not user: return RedirectResponse("/login", status_code=303)
    if rating not in range(1, 6): raise HTTPException(status_code=400, detail="Rating must be 1 to 5.")
    with get_connection() as conn:
        report = conn.execute("SELECT * FROM reports WHERE id=? AND user_id=?", (report_id, user["id"])).fetchone()
        if not report: raise HTTPException(status_code=404, detail="Report not found")
        if report["status"] != "Resolved": raise HTTPException(status_code=400, detail="Feedback is available after resolution.")
        conn.execute("UPDATE reports SET feedback_rating=?, feedback_comment=? WHERE id=?",
                     (rating, comment.strip()[:500], report_id))
        conn.commit()
    return RedirectResponse(f"/report/{report_id}", status_code=303)

@app.get("/profile", response_class=HTMLResponse)
def profile(request: Request):
    user = current_user(request)
    if not user: return RedirectResponse("/login", status_code=303)
    with get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM reports WHERE user_id=?", (user["id"],)).fetchone()[0]
    return page(request, "profile.html", report_count=count, message=None)

@app.post("/profile")
def update_profile(request: Request, name: str = Form(...)):
    user = current_user(request)
    if not user: return RedirectResponse("/login", status_code=303)
    if len(name.strip()) < 2: return page(request, "profile.html", report_count=0, message="Name is too short.")
    with get_connection() as conn:
        conn.execute("UPDATE users SET name=? WHERE id=?", (name.strip(), user["id"]))
        conn.commit()
    return RedirectResponse("/profile", status_code=303)

@app.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    return page(request, "admin_login.html", error=None)

@app.post("/admin/login")
def admin_login(request: Request, username: str = Form(...), password: str = Form(...)):
    with get_connection() as conn:
        admin = conn.execute("SELECT * FROM admins WHERE username=?", (username.strip(),)).fetchone()
    if not admin or not verify_password(password, admin["password_hash"]):
        return page(request, "admin_login.html", error="Invalid administrator username or password.")
    request.session.clear()
    request.session["admin_id"] = admin["id"]
    request.session["admin_name"] = admin["username"]
    return RedirectResponse("/admin", status_code=303)

@app.get("/admin/logout")
def admin_logout(request: Request):
    request.session.pop("admin_id", None)
    request.session.pop("admin_name", None)
    return RedirectResponse("/admin/login", status_code=303)

@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request, q: str = "", status: str = "", category: str = ""):
    if not is_admin(request): return RedirectResponse("/admin/login", status_code=303)
    sql = "SELECT reports.*, users.name AS reporter_name FROM reports LEFT JOIN users ON users.id=reports.user_id WHERE 1=1"
    args = []
    if q.strip():
        sql += " AND (reports.title LIKE ? OR reports.tracking_id LIKE ? OR reports.area LIKE ? OR users.name LIKE ?)"
        args += [f"%{q.strip()}%"] * 4
    if status in {"Submitted", "In Progress", "Resolved"}:
        sql += " AND reports.status=?"; args.append(status)
    if category in {"Garbage", "Road Damage", "Water Leakage", "Streetlight", "Other"}:
        sql += " AND reports.category=?"; args.append(category)
    sql += " ORDER BY reports.id DESC"
    with get_connection() as conn:
        reports = conn.execute(sql, args).fetchall()
        all_rows = conn.execute("SELECT status, feedback_rating FROM reports").fetchall()
    stats = {
        "total": len(all_rows),
        "submitted": sum(r["status"] == "Submitted" for r in all_rows),
        "progress": sum(r["status"] == "In Progress" for r in all_rows),
        "resolved": sum(r["status"] == "Resolved" for r in all_rows),
        "ratings": [r["feedback_rating"] for r in all_rows if r["feedback_rating"]]
    }
    stats["average_rating"] = round(sum(stats["ratings"]) / len(stats["ratings"]), 1) if stats["ratings"] else None
    return page(request, "admin.html", reports=reports, stats=stats, q=q, selected_status=status,
                selected_category=category, error=None)

@app.post("/admin/{report_id}/update")
def admin_update_report(request: Request, report_id: int, status: str = Form(...),
                        resolution_photo: UploadFile | None = File(None),
                        admin_note: str = Form("")):
    if not is_admin(request): raise HTTPException(status_code=403, detail="Admin login required.")
    if status not in {"Submitted", "In Progress", "Resolved"}:
        raise HTTPException(status_code=400, detail="Invalid status.")
    report = get_report(report_id)
    if not report: raise HTTPException(status_code=404, detail="Report not found")
    new_photo = None
    try:
        if resolution_photo and resolution_photo.filename:
            new_photo = save_upload(resolution_photo)
    except ValueError as exc:
        return RedirectResponse("/admin", status_code=303)
    if status == "Resolved" and not (new_photo or report["resolution_photo"]):
        raise HTTPException(status_code=400, detail="Upload a resolution photo before marking this report Resolved.")
    with get_connection() as conn:
        conn.execute("UPDATE reports SET status=?, resolution_photo=COALESCE(?, resolution_photo), updated_at=? WHERE id=?",
                     (status, new_photo, now_text(), report_id))
        conn.commit()
    return RedirectResponse("/admin", status_code=303)

@app.post("/admin/{report_id}/delete")
def admin_delete_report(request: Request, report_id: int):
    if not is_admin(request): raise HTTPException(status_code=403, detail="Admin login required.")
    report = get_report(report_id)
    if not report: raise HTTPException(status_code=404, detail="Report not found")
    remove_upload(report["photo_name"])
    remove_upload(report["resolution_photo"])
    with get_connection() as conn:
        conn.execute("DELETE FROM reports WHERE id=?", (report_id,))
        conn.commit()
    return RedirectResponse("/admin", status_code=303)

@app.get("/admin/change-password", response_class=HTMLResponse)
def admin_change_password_page(request: Request):
    if not is_admin(request): return RedirectResponse("/admin/login", status_code=303)
    return page(request, "admin_password.html", error=None, success=None)

@app.post("/admin/change-password")
def admin_change_password(request: Request, current_password: str = Form(...),
                          new_password: str = Form(...), confirm_password: str = Form(...)):
    if not is_admin(request): raise HTTPException(status_code=403, detail="Admin login required.")
    if len(new_password) < 10 or new_password != confirm_password:
        return page(request, "admin_password.html", error="New passwords must match and contain at least 10 characters.", success=None)
    with get_connection() as conn:
        admin = conn.execute("SELECT * FROM admins WHERE id=?", (request.session["admin_id"],)).fetchone()
        if not admin or not verify_password(current_password, admin["password_hash"]):
            return page(request, "admin_password.html", error="Current password is incorrect.", success=None)
        conn.execute("UPDATE admins SET password_hash=? WHERE id=?",
                     (hash_password(new_password), admin["id"]))
        conn.commit()
    return page(request, "admin_password.html", error=None, success="Password updated successfully.")
