from fastapi import FastAPI, Depends, UploadFile, File, HTTPException
from sqlalchemy.orm import Session
from database import SessionLocal, engine, Base, User, Report, TestValue, AISummary
from pydantic import BaseModel
import shutil
import os
import sys
from dotenv import load_dotenv

load_dotenv() # Load variables from .env
# Add parent dir to path to import logic
sys.path.append("..") 
from logic.analysis import analyze_report_with_openai
import PyPDF2

from fastapi.middleware.cors import CORSMiddleware

Base.metadata.create_all(bind=engine)

app = FastAPI()

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

class UserCreate(BaseModel):
    username: str
    password: str
    role: str

@app.post("/auth/register")
def register(user: UserCreate, db: Session = Depends(get_db)):
    # Check if user already exists
    db_user = db.query(User).filter(User.username == user.username).first()
    if db_user:
        # Update role for demo purposes if different
        db_user.role = user.role
        db.commit()
        db.refresh(db_user)
        return db_user
        
    # Create new user
    fake_hashed_password = user.password + "notreallyhashed"
    db_user = User(username=user.username, hashed_password=fake_hashed_password, role=user.role)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user

@app.post("/upload")
async def upload_report(user_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    file_location = f"../data/{file.filename}"
    with open(file_location, "wb+") as file_object:
        shutil.copyfileobj(file.file, file_object)
        
    # Extract Text (PyPDF2)
    text = ""
    try:
        with open(file_location, 'rb') as f:
            reader = PyPDF2.PdfReader(f)
            for page in reader.pages:
                text += page.extract_text()
    except Exception as e:
        return {"error": f"Failed to extract text: {str(e)}"}
        
    # Analyze with OpenAI (Primary for Demo)
    api_key = os.getenv("OPENAI_API_KEY")
    result = analyze_report_with_openai(text, api_key=api_key)
    entities = result["entities"]
    recommendation = result["patient_explanation"]
    doctor_summary = result["doctor_summary"]
    
    # Save Report
    db_report = Report(user_id=user_id, filename=file.filename)
    db.add(db_report)
    db.commit()
    db.refresh(db_report)
    
    # Save Values
    for ent in entities:
        val = TestValue(report_id=db_report.id, 
                        test_name=ent['test_name'], 
                        value=str(ent['value']), 
                        unit=ent['unit'], 
                        status=ent['status'],
                        loinc_code=ent.get('loinc'),
                        snomed_code=ent.get('snomed'))
        db.add(val)
    
    # Save AI Summary (Store both for demo awareness)
    combined_content = f"PATIENT: {recommendation}\n\nDOCTOR: {doctor_summary}"
    db_summary = AISummary(report_id=db_report.id, 
                           content=combined_content, 
                           model_name="OpenAI-Demo-Interpreter",
                           model_version="gpt-3.5-turbo")
    db.add(db_summary)
    db.commit()
    
    return {
        "message": "Report processed", 
        "report_id": db_report.id, 
        "recommendation": recommendation, # Patient view
        "doctor_summary": doctor_summary,   # Doctor view
        "abnormalities": [e for e in entities if e['status'] in ('High', 'Low', 'Critical')]
    }

@app.get("/reports/{user_id}")
def get_reports(user_id: int, db: Session = Depends(get_db)):
    reports = db.query(Report).filter(Report.user_id == user_id).all()
    return reports

@app.get("/reports/{user_id}/trends")
def get_trends(user_id: int, db: Session = Depends(get_db)):
    """
    Retrieves historical trends for specific biomarkers for a user.
    Groups results by test_name for Chart.js.
    """
    results = db.query(TestValue, Report.created_at)\
                .join(Report)\
                .filter(Report.user_id == user_id)\
                .order_by(Report.created_at.asc())\
                .all()
    
    trends = {}
    for val, created_at in results:
        t_name = val.test_name
        if t_name not in trends:
            trends[t_name] = []
        
        # Try to convert to float for charting
        try:
            numeric_val = float(val.value)
            trends[t_name].append({
                "date": created_at.strftime("%b %d"),
                "value": numeric_val,
                "unit": val.unit
            })
        except ValueError:
            continue # Skip non-numeric for trends
            
    return trends
