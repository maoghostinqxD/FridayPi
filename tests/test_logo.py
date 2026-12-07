"""ASCII-логотип: круг из букв и его вращение."""

from logo import circle_frame, circle_text


def test_all_letters_present() -> None:
    frame = circle_text(phase=0.0)
    for char in "ПЯТНИЦА":
        assert char in frame


def test_rotation_changes_frame() -> None:
    assert circle_frame(phase=0.0) != circle_frame(phase=0.7)


def test_frame_is_square_and_bounded() -> None:
    rows = circle_frame(radius=6)
    assert 0 < len(rows) <= 13
    assert all(len(row) <= 13 for row in rows)


def test_empty_letters_still_draws_dots() -> None:
    frame = circle_text(letters="")
    assert "·" in frame


def test_minimum_radius() -> None:
    assert circle_frame(radius=0)
