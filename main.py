from datetime import datetime
from typing import Optional
import re

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, HttpUrl
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker
import httpx

app = FastAPI(title="笔记收藏服务", version="1.0.0")

DATABASE_URL = "sqlite:///./bookmarks.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Bookmark(Base):
    __tablename__ = "bookmarks"

    id = Column(Integer, primary_key=True, index=True)
    url = Column(String, nullable=False)
    title = Column(String, nullable=False)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


Base.metadata.create_all(bind=engine)


class BookmarkCreate(BaseModel):
    url: str
    title: Optional[str] = None


class BookmarkResponse(BaseModel):
    id: int
    url: str
    title: str
    is_read: bool
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True


class BookmarkListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[BookmarkResponse]


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


async def fetch_page_title(url: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            content = response.text
            title_match = re.search(r'<title[^>]*>(.*?)</title>', content, re.IGNORECASE | re.DOTALL)
            if title_match:
                return title_match.group(1).strip()
            return "无标题"
    except Exception:
        return "无标题"


@app.post("/bookmarks", response_model=BookmarkResponse)
async def create_bookmark(bookmark: BookmarkCreate):
    db = SessionLocal()
    try:
        title = bookmark.title
        if not title:
            title = await fetch_page_title(bookmark.url)

        db_bookmark = Bookmark(
            url=bookmark.url,
            title=title,
            is_read=False
        )
        db.add(db_bookmark)
        db.commit()
        db.refresh(db_bookmark)

        return BookmarkResponse(
            id=db_bookmark.id,
            url=db_bookmark.url,
            title=db_bookmark.title,
            is_read=db_bookmark.is_read,
            created_at=db_bookmark.created_at.strftime("%Y-%m-%dT%H:%M:%S"),
            updated_at=db_bookmark.updated_at.strftime("%Y-%m-%dT%H:%M:%S")
        )
    finally:
        db.close()


@app.get("/bookmarks", response_model=BookmarkListResponse)
def list_bookmarks(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(10, ge=1, le=100, description="每页数量")
):
    db = SessionLocal()
    try:
        offset = (page - 1) * page_size
        total = db.query(Bookmark).count()
        bookmarks = db.query(Bookmark)\
            .order_by(Bookmark.created_at.desc())\
            .offset(offset)\
            .limit(page_size)\
            .all()

        items = [
            BookmarkResponse(
                id=b.id,
                url=b.url,
                title=b.title,
                is_read=b.is_read,
                created_at=b.created_at.strftime("%Y-%m-%dT%H:%M:%S"),
                updated_at=b.updated_at.strftime("%Y-%m-%dT%H:%M:%S")
            )
            for b in bookmarks
        ]

        return BookmarkListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=items
        )
    finally:
        db.close()


@app.patch("/bookmarks/{bookmark_id}/read", response_model=BookmarkResponse)
def mark_as_read(bookmark_id: int):
    db = SessionLocal()
    try:
        db_bookmark = db.query(Bookmark).filter(Bookmark.id == bookmark_id).first()
        if not db_bookmark:
            raise HTTPException(status_code=404, detail="收藏不存在")

        db_bookmark.is_read = True
        db_bookmark.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(db_bookmark)

        return BookmarkResponse(
            id=db_bookmark.id,
            url=db_bookmark.url,
            title=db_bookmark.title,
            is_read=db_bookmark.is_read,
            created_at=db_bookmark.created_at.strftime("%Y-%m-%dT%H:%M:%S"),
            updated_at=db_bookmark.updated_at.strftime("%Y-%m-%dT%H:%M:%S")
        )
    finally:
        db.close()


@app.delete("/bookmarks/{bookmark_id}")
def delete_bookmark(bookmark_id: int):
    db = SessionLocal()
    try:
        db_bookmark = db.query(Bookmark).filter(Bookmark.id == bookmark_id).first()
        if not db_bookmark:
            raise HTTPException(status_code=404, detail="收藏不存在")

        db.delete(db_bookmark)
        db.commit()

        return {"message": "删除成功", "id": bookmark_id}
    finally:
        db.close()


@app.get("/")
def root():
    return {"message": "笔记收藏服务已启动", "docs": "/docs"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
