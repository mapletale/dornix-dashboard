from dornix_dashboard.core.text import is_displayable, to_text


def test_to_text_handles_every_type():
    assert to_text(None) == ""
    assert to_text("Борщ") == "Борщ"
    assert to_text("Борщ".encode()) == "Борщ"
    assert to_text(bytearray(b"abc")) == "abc"
    assert to_text(42) == "42"
    assert to_text(OSError("Файл")) == "Файл"


def test_to_text_never_raises_on_bad_bytes():
    assert "�" in to_text(b"\xff\xfe abc", "utf-8")


def test_to_text_survives_broken_str():
    class Broken:
        def __str__(self):
            raise RuntimeError("no")

    assert to_text(Broken()) == ""


def test_is_displayable_rejects_surrogate_escaped_names():
    assert is_displayable("Песня.mp3")
    assert not is_displayable(b"bad\xff.mp3".decode("utf-8", "surrogateescape"))
