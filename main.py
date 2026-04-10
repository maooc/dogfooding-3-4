from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, HttpUrl
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Boolean
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime
import httpx
import re

app = FastAPI(title="笔记收藏服务")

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


Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class BookmarkCreate(BaseModel):
    url: HttpUrl
    title: str | None = None


class BookmarkResponse(BaseModel):
    id: int
    url: str
    title: str
    is_read: bool
    created_at: str

    class Config:
        from_attributes = True


async def fetch_page_title(url: str) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            html = response.text
            match = re.search(r"<title[^>]*>([^<]*)</title>", html, re.IGNORECASE | re.DOTALL)
            if match:
                return match.group(1).strip()
    except Exception:
        pass
    return None


@app.post("/bookmarks", response_model=BookmarkResponse)
async def create_bookmark(data: BookmarkCreate):
    db = SessionLocal()
    try:
        url_str = str(data.url)
        title = data.title

        if not title:
            fetched_title = await fetch_page_title(url_str)
            title = fetched_title if fetched_title else url_str

        bookmark = Bookmark(url=url_str, title=title)
        db.add(bookmark)
        db.commit()
        db.refresh(bookmark)

        return BookmarkResponse(
            id=bookmark.id,
            url=bookmark.url,
            title=bookmark.title,
            is_read=bookmark.is_read,
            created_at=bookmark.created_at.strftime("%Y-%m-%dT%H:%M:%S")
        )
    finally:
        db.close()


@app.get("/bookmarks")
async def list_bookmarks(page: int = 1, page_size: int = 10):
    db = SessionLocal()
    try:
        offset = (page - 1) * page_size
        total = db.query(Bookmark).count()
        bookmarks = (
            db.query(Bookmark)
            .order_by(Bookmark.created_at.desc())
            .offset(offset)
            .limit(page_size)
            .all()
        )

        items = [
            BookmarkResponse(
                id=b.id,
                url=b.url,
                title=b.title,
                is_read=b.is_read,
                created_at=b.created_at.strftime("%Y-%m-%dT%H:%M:%S")
            )
            for b in bookmarks
        ]

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size
        }
    finally:
        db.close()


@app.patch("/bookmarks/{bookmark_id}/read")
async def mark_as_read(bookmark_id: int):
    db = SessionLocal()
    try:
        bookmark = db.query(Bookmark).filter(Bookmark.id == bookmark_id).first()
        if not bookmark:
            raise HTTPException(status_code=404, detail="收藏不存在")

        bookmark.is_read = True
        db.commit()
        db.refresh(bookmark)

        return BookmarkResponse(
            id=bookmark.id,
            url=bookmark.url,
            title=bookmark.title,
            is_read=bookmark.is_read,
            created_at=bookmark.created_at.strftime("%Y-%m-%dT%H:%M:%S")
        )
    finally:
        db.close()


@app.delete("/bookmarks/{bookmark_id}")
async def delete_bookmark(bookmark_id: int):
    db = SessionLocal()
    try:
        bookmark = db.query(Bookmark).filter(Bookmark.id == bookmark_id).first()
        if not bookmark:
            raise HTTPException(status_code=404, detail="收藏不存在")

        db.delete(bookmark)
        db.commit()

        return {"message": "删除成功"}
    finally:
        db.close()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
