"""OPPO Watch 3 兼容测试：广播筛选、设备档案、0x2A37 特征回退查找。"""

from heartwidget.data.bleak_backend import find_heart_rate_characteristic
from heartwidget.data.profiles import broadcast_tip_for, profile_for_name
from heartwidget.data.protocol import HEART_RATE_MEASUREMENT_UUID, HEART_RATE_SERVICE_UUID
from heartwidget.data.qualification import advertisement_qualifies, name_matches_keyword


class _Char:
    def __init__(self, uuid, props=("notify",)):
        self.uuid = uuid
        self.properties = list(props)


class _Svc:
    def __init__(self, uuid, chars):
        self.uuid = uuid
        self.characteristics = chars


def test_oppo_watch3_names_qualify():
    for name in ("OPPO Watch 3", "OPPO Watch 3 Pro", "OPPO Watch3-1A2B", "oppo watch 3", "OPPO Watch Free"):
        assert name_matches_keyword(name), name
        assert advertisement_qualifies(name=name)


def test_oppo_earbuds_do_not_false_qualify():
    for name in ("OPPO Enco X2", "OPPO Enco Air3", "OPPO Enco Free3"):
        assert not advertisement_qualifies(name=name), name


def test_oppo_watch3_qualifies_via_standard_hrs_uuid_without_name():
    assert advertisement_qualifies(name="", service_uuids=("0000180D-0000-1000-8000-00805F9B34FB",))


def test_oppo_profile_and_tip():
    p = profile_for_name("OPPO Watch 3 Pro")
    assert p is not None and p.key == "oppo-watch3"
    assert "OPPO Watch 3" in broadcast_tip_for("OPPO Watch 3 Pro")
    assert "心率广播" in broadcast_tip_for("unknown")


def test_find_characteristic_in_standard_hrs_service():
    hr_char = _Char(HEART_RATE_MEASUREMENT_UUID)
    services = [_Svc(HEART_RATE_SERVICE_UUID, [hr_char])]
    ch, has_hrs = find_heart_rate_characteristic(services)
    assert ch is hr_char and has_hrs


def test_find_characteristic_falls_back_to_vendor_service():
    hr_char = _Char(HEART_RATE_MEASUREMENT_UUID.upper())
    services = [_Svc("0000fee0-0000-1000-8000-00805f9b34fb", [hr_char])]
    ch, has_hrs = find_heart_rate_characteristic(services)
    assert ch is hr_char and has_hrs is False


def test_find_characteristic_prefers_notify_capable_candidate():
    read_only = _Char(HEART_RATE_MEASUREMENT_UUID, props=("read",))
    notify = _Char(HEART_RATE_MEASUREMENT_UUID, props=("notify",))
    services = [_Svc(HEART_RATE_SERVICE_UUID, [read_only, notify])]
    ch, has_hrs = find_heart_rate_characteristic(services)
    assert ch is notify and has_hrs


def test_find_characteristic_handles_empty_service_collection():
    class _Coll:
        def __iter__(self):
            return iter([])

    ch, has_hrs = find_heart_rate_characteristic(_Coll())
    assert ch is None and has_hrs is False