"""Unit tests of the chatbot retrieval layer (rag.py)."""
from datetime import datetime

from rag import (Document, IndexProvider, RetrievalIndex, documents_from_articles, fallback_reply, fold,
                 format_sources, load_knowledge_base, load_news_archive)


def _doc(i, title, text="", symbols=(), published=None, min_role=None, kind="news", url=None):
    return Document(doc_id=f"d{i}", title=title, text=text or title, source="test", kind=kind,
                    url=url if url is not None else f"https://example.test/{i}",
                    published=published, symbols=tuple(symbols), min_role=min_role)


CORPUS = [
    _doc(1, "Vùng vàng chỉ là cảnh báo sớm, không phải tín hiệu mua", kind="knowledge", url=""),
    _doc(2, "HPG báo lãi quý kỷ lục nhờ giá thép tăng", symbols=["HPG"], published=datetime(2026, 4, 20)),
    _doc(3, "VCB tăng vốn điều lệ", symbols=["VCB"], published=datetime(2026, 4, 2)),
    _doc(4, "Thép xây dựng: sản lượng tiêu thụ tăng", published=datetime(2026, 4, 10)),
]


def test_fold_strips_vietnamese_diacritics():
    assert fold("Đường hỗ trợ  Supertrend") == "duong ho tro supertrend"


def test_relevant_document_ranks_first_with_or_without_accents():
    idx = RetrievalIndex(CORPUS)
    for q in ("vùng vàng có phải tín hiệu mua không", "vung vang co phai tin hieu mua khong"):
        hits = idx.search(q, k=2)
        assert hits and hits[0].doc.doc_id == "d1" and hits[0].cite == 1


def test_symbol_in_question_boosts_its_documents():
    hits = RetrievalIndex(CORPUS).search("tin tức thép HPG", k=3)
    assert hits[0].doc.doc_id == "d2"


def test_documents_published_after_as_of_are_excluded():
    idx = RetrievalIndex(CORPUS)
    hits = idx.search("HPG lãi quý giá thép", as_of=datetime(2026, 4, 15))
    assert all(h.doc.doc_id != "d2" for h in hits)
    assert any(h.doc.doc_id == "d2" for h in idx.search("HPG lãi quý giá thép", as_of=datetime(2026, 5, 1)))


def test_role_filter_hides_restricted_documents():
    docs = CORPUS + [_doc(9, "Hướng dẫn nội bộ đọc khuyến nghị hợp nhất", min_role="analyst", kind="knowledge")]
    idx = RetrievalIndex(docs)
    q = "hướng dẫn đọc khuyến nghị hợp nhất"
    assert all(h.doc.doc_id != "d9" for h in idx.search(q, role=None))
    assert all(h.doc.doc_id != "d9" for h in idx.search(q, role="viewer"))
    assert idx.search(q, role="analyst")[0].doc.doc_id == "d9"
    assert idx.search(q, role="admin")[0].doc.doc_id == "d9"


def test_unrelated_question_returns_no_source():
    assert RetrievalIndex(CORPUS).search("công thức nấu phở bò") == []


def test_sources_are_numbered_and_fallback_lists_them():
    hits = RetrievalIndex(CORPUS).search("HPG giá thép", k=2)
    block = format_sources(hits)
    assert block.startswith("[1] ") and "https://example.test/2" in block
    reply = fallback_reply(hits)
    assert "[1]" in reply and "không phải khuyến nghị đầu tư" in reply
    assert "không tìm thấy nguồn" in fallback_reply([])


def test_knowledge_base_loader_reads_front_matter_and_chunks(tmp_path):
    (tmp_path / "a.md").write_text("---\ntitle: Ghi chú\nmin_role: analyst\n---\n# Phần một\nNội dung một.\n\n"
                                   "# Phần hai\nNội dung hai về VCB.\n", encoding="utf-8")
    docs = load_knowledge_base(str(tmp_path))
    assert [d.title for d in docs] == ["Ghi chú – Phần một", "Ghi chú – Phần hai"]
    assert all(d.min_role == "analyst" and d.kind == "knowledge" for d in docs)
    assert docs[1].symbols == ("VCB",)


def test_news_loaders_parse_archive_and_live_articles(tmp_path):
    (tmp_path / "dgc.csv").write_text("publish_time,title,url,source\n"
                                      "2026-03-18T09:30:00,DGC chuyển vùng hồng sau phiên giảm,https://x.test/1,cafef\n"
                                      "2026-03-19T09:30:00,Một,https://x.test/3,cafef\n",
                                      encoding="utf-8")
    (archive,) = load_news_archive(str(tmp_path))
    assert archive.symbols == ("DGC",) and archive.published == datetime(2026, 3, 18, 9, 30)
    (live,) = documents_from_articles([{"title": "FPT ký hợp đồng lớn", "link": "https://y.test/2",
                                        "description": "Hợp đồng AI", "publish_time": "2026-06-01 08:00:00"}])
    assert live.url == "https://y.test/2" and live.symbols == ("FPT",) and "Hợp đồng AI" in live.text


def test_provider_reports_live_news_failure_instead_of_hiding_it(tmp_path):
    def broken():
        raise RuntimeError("feed changed")

    provider = IndexProvider(live_articles=broken, knowledge_dir=str(tmp_path), archive_dir=str(tmp_path))
    assert len(provider.get()) == 0
    assert "feed changed" in provider.last_error


def test_shipped_knowledge_base_answers_the_yellow_zone_question():
    idx = RetrievalIndex(load_knowledge_base())
    hit = idx.search("vùng vàng có phải tín hiệu mua không")[0]
    assert "cảnh báo" in hit.doc.text and hit.doc.min_role is None
