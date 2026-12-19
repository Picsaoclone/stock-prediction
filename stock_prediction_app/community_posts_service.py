"""Community posts storage (local JSON).

Design goals:
- Minimal dependencies
- Works in local dev without MongoDB
- Atomic writes to reduce corruption risk

This is intentionally simple; you can replace with MongoDB later.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple


_LOCK = threading.Lock()


def _posts_file_path() -> str:
    # Store alongside the app so relative paths are stable
    base_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_dir, "posts_data.json")


def _read_posts() -> List[Dict[str, Any]]:
    path = _posts_file_path()
    if not os.path.exists(path):
        return []

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [p for p in data if isinstance(p, dict)]
        return []
    except Exception:
        return []


def _atomic_write_json(path: str, data: Any) -> None:
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def list_posts(limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))

    with _LOCK:
        posts = _read_posts()

    # Newest first
    posts.sort(key=lambda p: str(p.get("created_at") or ""), reverse=True)
    total = len(posts)
    return posts[offset : offset + limit], total


def add_post(
    *,
    user_id: str,
    display_name: str,
    title: str,
    content: str,
    industry: Optional[str] = None,
    image_url: Optional[str] = None,
) -> Dict[str, Any]:
    title = (title or "").strip()
    content = (content or "").strip()

    if not title or len(title) < 3:
        raise ValueError("Tiêu đề quá ngắn")
    if len(title) > 120:
        raise ValueError("Tiêu đề quá dài")

    if not content or len(content) < 10:
        raise ValueError("Nội dung quá ngắn")
    if len(content) > 4000:
        raise ValueError("Nội dung quá dài")

    image_url_norm: Optional[str] = None
    if image_url is not None:
        image_url_norm = str(image_url).strip()
        if image_url_norm == "":
            image_url_norm = None
        elif len(image_url_norm) > 2048:
            raise ValueError("Link ảnh quá dài")
        elif not (
            image_url_norm.startswith("http://")
            or image_url_norm.startswith("https://")
            or image_url_norm.startswith("/static/")
        ):
            raise ValueError("Link ảnh không hợp lệ")

    post = {
        "id": uuid.uuid4().hex,
        "user_id": user_id,
        "display_name": display_name or "User",
        "title": title,
        "content": content,
        "industry": (industry or "").strip() or None,
        "image_url": image_url_norm,
        "created_at": datetime.now().isoformat(),
    }

    path = _posts_file_path()

    with _LOCK:
        posts = _read_posts()
        posts.append(post)
        # Keep file bounded
        if len(posts) > 2000:
            posts = posts[-2000:]
        _atomic_write_json(path, posts)

    return post
