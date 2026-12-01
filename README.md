# CivicConnect Pro — Smart Community Issue Management

A locally runnable, full-stack student project demo built with FastAPI, SQLite, Jinja2, HTML, CSS and JavaScript.

## Features
- User registration, login and logout
- Separate administrator login
- Passwords hashed with PBKDF2-HMAC-SHA256
- Submit civic issues with optional before photo
- Unique tracking ID for every report (example: CIV-2026-0001)
- User dashboard and personal complaint history
- Search and filter reports by status/category
- Admin dashboard with summary analytics
- Admin status updates and resolution-photo upload
- Resolution photo is required before marking a report Resolved
- User feedback/rating on resolved complaints
- Profile page
- Responsive layout and dark mode
- SQLite database; automatic schema migration for earlier CivicConnect databases

## Run on Windows PowerShell
Open the folder containing this README in VS Code.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000

If PowerShell blocks activation, use the commands above directly; activation is not required.

## Demo administrator
- Username: `admin`
- Password: `civicadmin123`

Change the demo password after your first login from **Admin → Change password**. This is a local classroom demo, not production-grade security.

## Important
- This is a demonstration project and is not connected to any municipal/government department.
- Reports, accounts and uploaded images are stored locally on your computer.
- The location field is manually entered; the project does not track a user's live location.
- Keep `civicconnect.db` and `uploads/` when updating the code if you want to preserve your local records.
- Do not deploy the demo admin credentials publicly. For a real deployment, configure a strong secret key, HTTPS, secure cookies, rate limiting, email verification, backups and proper access controls.

## Project structure
```text
CivicConnect_Pro/
├── app/
│   ├── __init__.py
│   ├── database.py
│   ├── security.py
│   └── main.py
├── templates/
├── static/
├── uploads/
├── requirements.txt
└── README.md
```
