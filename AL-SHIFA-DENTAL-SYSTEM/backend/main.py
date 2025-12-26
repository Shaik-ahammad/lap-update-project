# backend/main.py

from fastapi import FastAPI, Depends, HTTPException, status, Request, APIRouter
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from passlib.context import CryptContext
from datetime import datetime, timedelta, date
from jose import jwt, JWTError
from typing import List

# Import your local modules
import models
import database
import schemas
from agents.router import AgentRouter

# --- CONFIGURATION & CONSTANTS ---
SECRET_KEY = "alshifa_super_secret_key_change_this_in_prod"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 # 24 Hours

# --- SECURITY SETUP ---
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

# --- DATABASE SETUP ---
models.Base.metadata.create_all(bind=database.engine)

def get_db():
    db = database.SessionLocal()
    try:
        yield db
    finally:
        db.close()

# --- AGENT INITIALIZATION ---
ai_router_service = AgentRouter()

# ==============================================================================
# 1. AUTHENTICATION & UTILS
# ==============================================================================

def get_password_hash(password):
    return pwd_context.hash(password)

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None:
        raise credentials_exception
    return user

# ==============================================================================
# 2. ROUTERS (Modular Logic)
# ==============================================================================

# --- AUTH ROUTER ---
auth_router = APIRouter(prefix="/auth", tags=["Authentication"])

@auth_router.post("/register", response_model=schemas.UserOut)
def register(user: schemas.UserCreate, db: Session = Depends(get_db)):
    # 1. Check Email
    if db.query(models.User).filter(models.User.email == user.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")

    # 2. Create User
    new_user = models.User(
        email=user.email,
        password_hash=get_password_hash(user.password),
        full_name=user.full_name,
        role=user.role
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    # 3. Create Profile based on Role
    if user.role == "doctor":
        # Ensure a default hospital exists
        hospital = db.query(models.Hospital).first()
        if not hospital:
            hospital = models.Hospital(name="Al-Shifa Main Center", location="City Center")
            db.add(hospital)
            db.commit()
            
        new_profile = models.Doctor(
            user_id=new_user.id,
            hospital_id=hospital.id,
            specialization=user.specialization or "General Dentist",
            license_number=user.license_number
        )
        db.add(new_profile)

    elif user.role == "patient":
        new_profile = models.Patient(
            user_id=new_user.id,
            age=user.age,
            gender=user.gender
        )
        db.add(new_profile)

    db.commit()
    return new_user

@auth_router.post("/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    # Note: OAuth2PasswordRequestForm expects 'username', we map email to it
    user = db.query(models.User).filter(models.User.email == form_data.username).first()
    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(status_code=403, detail="Invalid Credentials")

    token = create_access_token(data={"sub": str(user.id), "role": user.role})
    return {"access_token": token, "token_type": "bearer", "role": user.role}

@auth_router.get("/me")
def read_current_user(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Enrich with profile data
    profile_data = {}
    if current_user.role == "doctor":
        profile = db.query(models.Doctor).filter(models.Doctor.user_id == current_user.id).first()
        if profile: 
            profile_data = {
                "specialization": profile.specialization, 
                "hospital_id": profile.hospital_id,
                # Include Schedule Config in Profile Load
                "schedule_config": {
                    "slot_duration": profile.slot_duration,
                    "break_duration": profile.break_duration,
                    "work_start": profile.work_start_time,
                    "work_end": profile.work_end_time
                }
            }
    elif current_user.role == "patient":
        profile = db.query(models.Patient).filter(models.Patient.user_id == current_user.id).first()
        if profile: profile_data = {"age": profile.age, "gender": profile.gender}
        
    return {
        "id": current_user.id,
        "email": current_user.email,
        "full_name": current_user.full_name,
        "role": current_user.role,
        "details": profile_data
    }

# --- DOCTOR ROUTER ---
doctor_router = APIRouter(prefix="/doctor", tags=["Doctor Dashboard"])

@doctor_router.get("/dashboard")
def get_dashboard_stats(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "doctor": raise HTTPException(403, "Access Denied")
    
    doctor = db.query(models.Doctor).filter(models.Doctor.user_id == current_user.id).first()
    
    # KPIs
    today = date.today()
    todays_appts = db.query(models.Appointment).filter(
        models.Appointment.doctor_id == doctor.id, 
        func.date(models.Appointment.start_time) == today
    ).all()
    
    # Revenue Calculation (Mock logic: 1500 per visit)
    revenue = len(todays_appts) * 1500
    
    return {
        "today_count": len(todays_appts),
        "revenue": revenue,
        "active_patients": 124, 
        "appointments": [
            {"id": str(a.id), "time": a.start_time.strftime("%H:%M"), "status": a.status} for a in todays_appts
        ]
    }

@doctor_router.get("/patients")
def get_my_patients(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "doctor": raise HTTPException(403, "Access Denied")
    doctor = db.query(models.Doctor).filter(models.Doctor.user_id == current_user.id).first()
    
    patients = db.query(models.Patient).limit(10).all() 
    
    return [
        {
            "id": str(p.id),
            "name": p.user.full_name,
            "age": p.age,
            "last_visit": "2023-10-10",
            "condition": "Routine Checkup"
        } for p in patients
    ]

# --- NEW: SCHEDULE CONFIGURATION ENDPOINT (Added Feature) ---
@doctor_router.put("/config")
def update_schedule_config(
    config: schemas.DoctorScheduleConfig,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if current_user.role != "doctor":
        raise HTTPException(403, "Only doctors can configure schedules")
    
    # 1. Fetch Doctor Profile
    doctor = db.query(models.Doctor).filter(models.Doctor.user_id == current_user.id).first()
    if not doctor:
        raise HTTPException(404, "Doctor profile not found")
        
    # 2. Update Fields (The "Brain" Configuration)
    doctor.slot_duration = config.slot_duration
    doctor.break_duration = config.break_duration
    doctor.work_start_time = config.work_start
    doctor.work_end_time = config.work_end
    
    db.commit()
    return {"status": "success", "message": "AI Scheduler updated successfully"}

# --- AI AGENT ROUTER ---
agent_api_router = APIRouter(prefix="/agent", tags=["AI Agents"])

@agent_api_router.post("/execute")
async def execute_agent_logic(request: Request):
    """
    Unified Entry Point for Chatbots.
    """
    payload = await request.json()
    
    if "user_query" not in payload:
        raise HTTPException(400, "user_query is required")

    try:
        response = await ai_router_service.route(payload)
        return response
    except Exception as e:
        print(f"Agent Error: {e}")
        return {"response_text": "I'm having trouble connecting to the neural network.", "action_taken": "error"}

@agent_api_router.get("/memory/inventory")
def read_inventory_memory(current_user: models.User = Depends(get_current_user)):
    """
    Direct access to the Inventory Agent's knowledge graph for the Dashboard UI
    """
    if current_user.role != "doctor": raise HTTPException(403, "Access Denied")
    
    inventory_data = ai_router_service.agents["inventory"].memory.graph 
    
    return [
        {
            "id": k, 
            "name": v["name"], 
            "stock": v["stock"], 
            "status": "Critical" if v["stock"] < v["threshold"] else "Good"
        } 
        for k, v in inventory_data.items()
    ]

# ==============================================================================
# 3. MAIN APP WIRING
# ==============================================================================

app = FastAPI(
    title="Al-Shifa Clinical Intelligence API",
    description="Backend for Hospital Management System with Agentic AI",
    version="2.0.0"
)

# CORS Middleware
origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register Routers
app.include_router(auth_router)
app.include_router(doctor_router)
app.include_router(agent_api_router)

@app.get("/")
def health_check():
    return {"status": "operational", "system": "Al-Shifa Neural Core", "time": datetime.now()}