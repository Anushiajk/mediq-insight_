from sqlalchemy import create_engine, Column, Integer, String, ForeignKey, Float, DateTime, Text, Enum, Boolean, Index
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
import datetime
import os

# --- Configuration ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "..", "data")
DATABASE_URL = f"sqlite:///{os.path.join(DATA_DIR, 'mediq.db')}"

Base = declarative_base()

# --- Models ---

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    hashed_password = Column(String) # Hashing handled by Auth service
    
    # Enforce strict roles (native_enum=False for SQLite compatibility)
    role = Column(Enum("patient", "doctor", name="user_roles", native_enum=False), nullable=False)
    
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    # Relationships
    reports = relationship("Report", foreign_keys="Report.user_id", back_populates="owner")
    verified_reports = relationship("Report", foreign_keys="Report.verified_by_user_id", back_populates="verifier")

class Report(Base):
    """
    Represents the raw medical artifact (PDF, Image) and chain of custody.
    Does NOT contain AI interpretations directly.
    """
    __tablename__ = "reports"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    filename = Column(String)
    upload_source = Column(String, default="USER_UPLOAD") # e.g. "API", "MANUAL", "HOSPITAL_SYNC"
    
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    
    # Accountability: Explicit Verification
    verified_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    
    # Relationships
    owner = relationship("User", foreign_keys=[user_id], back_populates="reports")
    verifier = relationship("User", foreign_keys=[verified_by_user_id], back_populates="verified_reports")
    
    test_values = relationship("TestValue", back_populates="report")
    ai_summaries = relationship("AISummary", back_populates="report")

    # Composite index for common query pattern: User's timeline
    __table_args__ = (Index('idx_user_created', 'user_id', 'created_at'),)

class AISummary(Base):
    """
    Represents a specific, versioned AI interpretation of a Report.
    These are append-only conceptual records (application policy).
    """
    __tablename__ = "ai_summaries"
    
    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(Integer, ForeignKey("reports.id"), index=True)
    content = Column(Text)
    
    # Model Lineage and Confidence
    model_name = Column(String) # e.g. "BioBERT-NER-v1"
    model_version = Column(String) # e.g. "2024.12.20-release"
    confidence_score = Column(Float, nullable=True)
    
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    
    report = relationship("Report", back_populates="ai_summaries")

class TestValue(Base):
    """
    Represents a specific clinical observation extracted from the Report.
    Includes clinical context and standard codes.
    """
    __tablename__ = "test_values"
    
    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(Integer, ForeignKey("reports.id"), index=True)
    
    test_name = Column(String)
    
    # Value is String to support qualitative data ("Positive", "Reactive", ">100")
    value = Column(String) 
    unit = Column(String, nullable=True)
    reference_range = Column(String, nullable=True)
    
    # Status Enum
    status = Column(Enum("Normal", "High", "Low", "Critical", "Unknown", name="test_status", native_enum=False))
    
    # Clinical Context
    observed_at = Column(DateTime, nullable=True) # When the sample was taken/test performed
    
    # Medical Standards
    loinc_code = Column(String, index=True, nullable=True)
    snomed_code = Column(String, index=True, nullable=True)
    
    report = relationship("Report", back_populates="test_values")

# --- Database Initialization ---

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    """
    Initialize the database. Safely creates directories if needed.
    """
    if not os.path.exists(DATA_DIR):
        print(f"Creating data directory: {DATA_DIR}")
        os.makedirs(DATA_DIR)
        
    Base.metadata.create_all(bind=engine)
    print(f"Database initialized at {DATABASE_URL}")

if __name__ == "__main__":
    init_db()
