from heartwidget.config.position import PositionFile, PositionStore


def test_load_matches_real_v17_file_format(tmp_path):
    p = tmp_path / "position.ini"
    p.write_text("1115,805,0,18838586676582", encoding="utf-8")
    pos = PositionFile.load(p)
    assert (pos.x, pos.y, pos.locked, pos.last_address) == (1115, 805, False, 18838586676582)


def test_save_writes_exact_csharp_format(tmp_path):
    p = tmp_path / "position.ini"
    pos = PositionFile(x=1115, y=805, locked=True, last_address=18838586676582)
    pos.save(p)
    raw = p.read_bytes()
    assert raw == b"1115,805,1,18838586676582"   # UTF-8 无 BOM、无换行，与 File.WriteAllText 一致


def test_store_update_last_address_preserves_other_fields(tmp_path):
    p = tmp_path / "position.ini"
    p.write_text("1115,805,1,0", encoding="utf-8")
    store = PositionStore(p)
    pos = store.update_last_address(0x112233445566)
    assert pos.last_address == 18838586676582
    assert (pos.x, pos.y, pos.locked) == (1115, 805, True)
    assert p.read_text(encoding="utf-8") == "1115,805,1,18838586676582"


def test_missing_file_gives_defaults(tmp_path):
    pos = PositionFile.load(tmp_path / "nope.ini")
    assert (pos.x, pos.y, pos.locked, pos.last_address) == (0, 0, False, 0)


def test_corrupt_content_gives_defaults(tmp_path):
    p = tmp_path / "position.ini"
    assert PositionFile.load(p).x == 0  # 空文件
    p.write_text("abc,def", encoding="utf-8")
    assert PositionFile.load(p) == PositionFile()
    p.write_text("10,20,1,not-a-number", encoding="utf-8")
    pos = PositionFile.load(p)
    assert (pos.x, pos.y, pos.locked, pos.last_address) == (10, 20, True, 0)