"""配置层测试：background.ini 与 C# V17 的字段兼容、默认值、恢复默认规则。"""

from heartwidget.config.settings import (
    BgCfg, DEFAULT_C1, DEFAULT_FONT1, DEFAULT_ZONE_MUSIC, is_default_background, parse_argb,
)


def test_argb_parsing_variants():
    assert parse_argb("FF050914", "00000000") == "FF050914"
    assert parse_argb("#050914", "00000000") == "FF050914"
    assert parse_argb("0x80FF0509", "00000000") == "80FF0509"
    assert parse_argb("zzz", "FF112233") == "FF112233"


def test_defaults_match_csharp_bgcfg():
    c = BgCfg()
    assert (c.mode, c.c1, c.c2, c.c3, c.angle) == ("color", "FF050914", "FF0C112C", "FF09081A", 35)
    assert (c.font1, c.font2, c.fontangle, c.fontstyle) == ("FF38E8FF", "FFF472B6", 0, 0)
    assert c.heart == "" and c.music is True and c.hotkey == "Ctrl+Alt+P"
    assert (c.bgstyle, c.wave, c.engine, c.decor) == (0, 0, True, True)
    assert c.decor_on == [True, True, True] + [False] * 7
    assert c.zone_names == ["巡航", "同调", "过载", "临界", "爆星"]
    assert list(c.zone_music) == list(DEFAULT_ZONE_MUSIC)
    assert c.zone_on == [True] * 5 and c.zone_loop == [True] * 5
    assert is_default_background(c)


def test_roundtrip_save_and_load(tmp_path):
    c = BgCfg()
    c.mode = "image"; c.image = "背景\\我的图.png"; c.angle = 271
    c.c1 = "80010203"; c.fontstyle = 4; c.fontangle = 95
    c.heart = "preset:aemeathRed"; c.bgstyle = 2; c.wave = 5
    c.decor_on[7] = True; c.zone_on[2] = False; c.zone_loop[4] = False
    c.zone_names[0] = "摸鱼"; c.zone_music[1] = "音乐\\同调\\a.mp3"
    c.custom_bpm[2] = 130; c.custom_music[2] = "b.mp3"; c.diy_dir[2] = "过载DIY"
    c.bgp_on[1] = True; c.bgp_mode[1] = "image"; c.bgp_c1[1] = "FF112233"; c.bgp_angle[1] = 90
    c.lnkp_on[0] = True; c.lnkp_decor[0] = True; c.lnkp_mask[0] = 2; c.lnkp_wave[0] = 3
    c.fntp_on[2] = True; c.fntp_c1[2] = "FF112233"; c.fntp_c2[2] = "FF445566"
    c.fntp_angle[2] = 135; c.fntp_style[2] = 4
    c.extra["future_key"] = "keep-me"
    path = tmp_path / "background.ini"
    c.save(path)

    d = BgCfg.load(path)
    assert (d.mode, d.image, d.angle, d.c1) == ("image", "背景\\我的图.png", 271, "80010203")
    assert (d.fontstyle, d.fontangle, d.heart, d.bgstyle, d.wave) == (4, 95, "preset:aemeathRed", 2, 5)
    assert d.decor_on[7] is True and d.zone_on[2] is False and d.zone_loop[4] is False
    assert d.zone_names[0] == "摸鱼" and d.zone_music[1] == "音乐\\同调\\a.mp3"
    assert d.custom_bpm[2] == 130 and d.custom_music[2] == "b.mp3" and d.diy_dir[2] == "过载DIY"
    assert d.bgp_on[1] and d.bgp_mode[1] == "image" and d.bgp_c1[1] == "FF112233" and d.bgp_angle[1] == 90
    assert d.lnkp_on[0] and d.lnkp_decor[0] and d.lnkp_mask[0] == 2 and d.lnkp_wave[0] == 3
    assert d.fntp_on[2] and d.fntp_c1[2] == "FF112233" and d.fntp_c2[2] == "FF445566"
    assert d.fntp_angle[2] == 135 and d.fntp_style[2] == 4
    assert d.extra["future_key"] == "keep-me"


def test_load_missing_or_broken_file_returns_defaults(tmp_path):
    assert BgCfg.load(tmp_path / "nope.ini").heart == ""
    bad = tmp_path / "bad.ini"
    bad.write_text("c1=nothex\nfontstyle=99\nangle=abc\nzoneon0=0\nmusic=0\n", encoding="utf-8")
    c = BgCfg.load(bad)
    assert c.c1 == DEFAULT_C1 and c.fontstyle == 5 and c.angle == 35
    assert c.zone_on[0] is False and c.music is False


def test_reset_visual_defaults_keeps_zone_music_and_switches():
    c = BgCfg()
    c.c1 = "FFFF0000"; c.font1 = "FF00FF00"; c.heart = "preset:holo"; c.decor_on = [False] * 10
    c.custom_bpm[0] = 50; c.custom_music[0] = "x.mp3"
    c.zone_music[2] = "音乐\\过载\\自定义.mp3"; c.zone_on[2] = False; c.zone_names[1] = "自定义名"
    c.fntp_on[1] = True; c.fntp_style[1] = 3
    c.reset_visual_defaults()
    assert c.fntp_on[1] is True and c.fntp_style[1] == 3
    assert (c.c1, c.c2, c.c3) == ("FF050914", "FF0C112C", "FF09081A")
    assert c.font1 == DEFAULT_FONT1 and c.heart == "" and c.decor_on[:3] == [True, True, True]
    assert c.custom_bpm == [0] * 5 and c.custom_music == [""] * 5
    assert c.zone_music[2] == "音乐\\过载\\自定义.mp3" and c.zone_on[2] is False and c.zone_names[1] == "自定义名"