from app import text


def test_protect_and_restore_urls():
    src = "Truy cập https://viettel.vn/tammi/vtplus . Email: a.b@mail.vn, xem www.x.vn."
    body, kept = text.protect(src)
    assert kept == ["https://viettel.vn/tammi/vtplus", "a.b@mail.vn", "www.x.vn"]
    assert "[1]" in body and "[2]," in body and "[3]." in body
    assert text.restore(body, kept) == src


def test_restore_adds_lost_space_and_lost_link():
    assert text.restore("посетите[1].", ["https://x.vn"]) == "посетите https://x.vn."
    assert text.restore("Подробности.", ["https://x.vn"]) == "Подробности. https://x.vn"


def test_split_keeps_lines_and_sentences():
    parts = text.split("Один. Два!\n\nТри")
    assert [s for s, _ in parts] == ["Один.", "Два!", "", "Три"]
    assert text.join(parts, ["One.", "Two!", "Three"]) == "One. Two!\n\nThree"
