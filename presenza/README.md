# PRESENZA — Smart Attendance Management System

PRESENZA is an enterprise biometric attendance management system featuring **Face Recognition** (with liveness check & encrypted embeddings) and **Hardware-Abstracted Fingerprint Recognition**, built with a Swiss-minimalist SaaS interface.

## Tech Stack
- **Frontend**: Next.js (App Router), TypeScript, Tailwind CSS, Framer Motion, Lucide Icons, Recharts, React Hook Form + Zod
- **Backend**: Python 3.12+, FastAPI, SQLAlchemy, Pydantic, Alembic, OpenCV, NumPy, Cryptography (Fernet), OpenPyXL
- **Database**: PostgreSQL
- **Hardware Integration**: Python `FingerprintDevice` abstraction (`MockFingerprintAdapter` DEMO MODE & `RealFingerprintAdapter` + C++ SDK bridge)

## Project Structure
```text
presenza/
├── frontend/          # Next.js App Router web application
│   └── src/
│       ├── app/       # Pages: /login, /dashboard, /employees, /kiosk, /attendance/*, /reports
│       ├── components/# Layout (Sidebar, Topbar, AppShell)
│       ├── hooks/     # useAuth context
│       ├── lib/       # apiFetch wrapper
│       ├── services/  # API service modules
│       └── types/     # TypeScript interfaces
├── backend/           # FastAPI REST API
│   ├── app/
│   │   ├── api/       # auth, dashboard, employees, face, fingerprint, kiosk, attendance, reports
│   │   ├── biometric/ # FaceEngine (OpenCV + Fernet encryption + Cosine Similarity)
│   │   ├── core/      # config, database, security (JWT, bcrypt, Asia/Jakarta)
│   │   ├── hardware/  # FingerprintDevice abstraction
│   │   ├── models/    # 9 SQLAlchemy tables
│   │   └── schemas/   # Pydantic schemas
│   ├── migrations/    # Alembic migrations
│   ├── tests/         # Pytest unit & security tests
│   └── main.py
├── hardware/
│   └── fingerprint/   # C++ SDK bridge skeleton & integration docs
└── docs/              # Postman Collection JSON
```

## Quick Start (Local)

### 1. Backend
```powershell
cd presenza/backend
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # Update DATABASE_URL with your PostgreSQL password
alembic upgrade head
uvicorn main:app --reload --port 8000
```

### 2. Frontend
```powershell
cd presenza/frontend
npm install
npm run build
npm run start
```

### 3. First-Time Setup
1. Create your initial Admin account via `POST http://localhost:8000/api/v1/auth/setup-admin` (or import `presenza/docs/PRESENZA_Postman_Collection.json` into Postman).
2. Sign in at `http://localhost:3000/login`.
3. Add employees at `/employees`, enroll faces at `/attendance/face`, and open the hands-free employee terminal at `/kiosk`.
