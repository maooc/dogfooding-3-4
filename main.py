from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime
from sqlalchemy.orm import sessionmaker, Session, declarative_base
from datetime import datetime
import httpx
import re
from typing import List, Optional

SQLALCHEMY_DATABASE_URL = "sqlite:///./bookmarks.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class BookmarkDB(Base):
    __tablename__ = "bookmarks"
    id = Column(Integer, primary_key=True, index=True)
    url = Column(String, index=True)
    title = Column(String)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(bind=engine)

class BookmarkCreate(BaseModel):
    url: HttpUrl
    title: Optional[str] = None

class BookmarkResponse(BaseModel):
    id: int
    url: str
    title: str
    is_read: bool
    created_at: datetime

    model_config = {
        "from_attributes": True,
        "json_encoders": {
            datetime: lambda v: v.isoformat()
        }
    }

class PaginatedResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[BookmarkResponse]

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

async def fetch_page_title(url: str) -> str:
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=10.0) as client:
            response = await client.get(url)
            response.raise_for_status()
            match = re.search(r'<title>(.*?)</title>', response.text, re.IGNORECASE | re.DOTALL)
            if match:
                return match.group(1).strip()
    except Exception:
        pass
    return "Untitled"

app = FastAPI(title="Bookmark API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/api/bookmarks", response_model=BookmarkResponse)
async def create_bookmark(bookmark: BookmarkCreate, db: Session = Depends(get_db)):
    url_str = str(bookmark.url)
    title = bookmark.title
    
    if not title:
        title = await fetch_page_title(url_str)
    
    db_bookmark = BookmarkDB(
        url=url_str,
        title=title,
        is_read=False,
        created_at=datetime.utcnow()
    )
    db.add(db_bookmark)
    db.commit()
    db.refresh(db_bookmark)
    return db_bookmark

@app.get("/api/bookmarks", response_model=PaginatedResponse)
def get_bookmarks(page: int = 1, page_size: int = 10, db: Session = Depends(get_db)):
    if page < 1:
        page = 1
    if page_size < 1 or page_size > 100:
        page_size = 10
    
    skip = (page - 1) * page_size
    total = db.query(BookmarkDB).count()
    items = db.query(BookmarkDB).order_by(BookmarkDB.created_at.desc()).offset(skip).limit(page_size).all()
    
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items
    }

@app.patch("/api/bookmarks/{bookmark_id}/read")
def mark_as_read(bookmark_id: int, db: Session = Depends(get_db)):
    bookmark = db.query(BookmarkDB).filter(BookmarkDB.id == bookmark_id).first()
    if not bookmark:
        raise HTTPException(status_code=404, detail="Bookmark not found")
    bookmark.is_read = True
    db.commit()
    return {"success": True, "message": "Marked as read"}

@app.delete("/api/bookmarks/{bookmark_id}")
def delete_bookmark(bookmark_id: int, db: Session = Depends(get_db)):
    bookmark = db.query(BookmarkDB).filter(BookmarkDB.id == bookmark_id).first()
    if not bookmark:
        raise HTTPException(status_code=404, detail="Bookmark not found")
    db.delete(bookmark)
    db.commit()
    return {"success": True, "message": "Bookmark deleted"}

@app.get("/")
def root():
    return {
        "message": "Bookmark API is running",
        "docs": "/docs",
        "endpoints": {
            "POST /api/bookmarks": "Create a new bookmark",
            "GET /api/bookmarks": "List bookmarks with pagination",
            "PATCH /api/bookmarks/{id}/read": "Mark as read",
            "DELETE /api/bookmarks/{id}": "Delete bookmark"
        }
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
