"""sqlite-vec KNN tests with synthetic vectors (no Ollama required)."""

import pytest

from app.modules.ai import semantic


def _vec(**kw):
    base = [0.0] * 768
    for idx, value in kw.items():
        base[int(idx)] = value
    return base


def test_vec_extension_loadable():
    # If sqlite-vec is not installed, the feature is optional — skip.
    if not semantic._try_load_vec():
        pytest.skip("sqlite-vec not installed")
    conn = semantic._connect()
    try:
        semantic._ensure_table(conn)
        # vec0 PKs don't support OR REPLACE reliably — delete then insert.
        conn.execute("DELETE FROM event_vecs WHERE event_id IN ('vec-test-1', 'vec-test-2')")
        conn.execute(
            "INSERT INTO event_vecs(event_id, embedding) VALUES (?, ?)",
            ("vec-test-1", semantic._serialize(_vec(**{str(i): 1.0 for i in range(20)}))),
        )
        conn.execute(
            "INSERT INTO event_vecs(event_id, embedding) VALUES (?, ?)",
            ("vec-test-2", semantic._serialize(_vec(**{str(i): 1.0 for i in range(400, 420)}))),
        )
        conn.commit()

        rows = conn.execute(
            "SELECT event_id, distance FROM event_vecs "
            "WHERE embedding MATCH ? ORDER BY distance LIMIT 1",
            (semantic._serialize(_vec(**{str(i): 1.0 for i in range(20)})),),
        ).fetchall()
        assert rows[0][0] == "vec-test-1"
    finally:
        conn.close()
