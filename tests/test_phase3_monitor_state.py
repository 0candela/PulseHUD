"""阶段 3 第一步：MonitorState 单一数据源与原有状态锁窗口守卫。"""

from __future__ import annotations

import ast
import copy
import hashlib
from pathlib import Path

from heartwidget.features.activity_detect import ActivitySnapshot
from heartwidget.features.monitor.state import MonitorState
from heartwidget.features.runtime import MonitorRuntime, _StateProxy

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_PATH = ROOT / "heartwidget" / "features" / "runtime.py"
STATE_PATH = ROOT / "heartwidget" / "features" / "monitor" / "state.py"

STATE_FIELDS = (
    "_activity_view", "_activity_enabled", "_activity_seq",
    "_bpm", "_rr_real", "_rr_pseudo", "_rr_real_seen",
    "_last_sample_mono", "_last_bpm", "_last_wall", "_day", "_sample_total",
    "_mode", "_effective_focus_s", "_distract_count", "_work_last_mono",
    "_focus_run_s", "_focus_run_counted", "_distract_since", "_distract_episode",
    "_last_distract_alert_mono", "_last_focus_score",
    "_session", "_last_verdict", "_last_highlights", "_last_session_stats",
    "_breath_on", "_breath_start_mono", "_breath_status_override",
    "_last_derived_wall", "_body_cache", "_dashboard_cache", "_trend_cache", "_live",
    "_values_cache_key", "_values_cache",
    "_closed", "_counter_attack_music_playing", "_jiao_zhu_running", "_jiao_zhu_mode",
)

# 与阶段 2 封存基线逐一核对的 with self._lock 锁窗口数量（按方法）。
BASELINE_LOCK_WINDOWS = {
    "poll_activity": 2,
    "sedentary_snapshot": 1,
    "activity_view": 1,
    "clear_activity_history": 1,
    "start_horror_mode": 1,
    "stop_horror_mode": 1,
    "reset_horror_mode": 1,
    "horror_snapshot": 1,
    "set_horror_enabled": 1,
    "start_human_test": 1,
    "stop_human_test": 1,
    "reset_human_test": 1,
    "human_snapshot": 1,
    "set_human_enabled": 1,
    "start_counter_attack": 1,
    "stop_counter_attack": 1,
    "reset_counter_attack": 1,
    "counter_attack_snapshot": 1,
    "set_counter_attack_enabled": 1,
    "set_counter_attack_music_playing": 1,
    "record_counter_attack_defeat": 1,
    "force_counter_attack": 1,
    "set_jiao_zhu_enabled": 1,
    "set_jiao_zhu_state": 1,
    "jiao_zhu_state": 1,
    "reset_stream": 1,
    "close": 1,
    "mode": 1,
    "session_active": 1,
    "breathing": 1,
    "set_mode": 1,
    "toggle_work_mode": 1,
    "toggle_game_mode": 1,
    "start_game_session": 1,
    "end_game_session": 1,
    "start_breathing": 1,
    "set_breathing_status": 1,
    "stop_breathing": 1,
    "finish_breathing": 1,
    "reset_hrv_live": 1,
    "generate_daily_report": 1,
    "add_sample": 2,
    "_refresh_derived_locked": 3,
    "body_state": 2,
    "daily_dashboard": 1,
    "trend": 1,
    "hour_distribution": 1,
    "snapshot": 1,
}

# 以下结构常量直接由阶段 2 封存基线（HEAD 8c5b0db82b87ed1922fc74816671f24d4955373d）
# 的 heartwidget/features/runtime.py 用 AST 规范化生成，不是手工数量表。
# 规范化只把基线 self._lock 与当前 self._state.transaction() 视为同一状态锁；
# 每个窗口记录：方法名、方法内祖先结构路径（含分支条件与父 with 上下文）、
# 规范化 with 节点（含完整受保护语句）的 AST SHA-256。
BASELINE_LOCK_WINDOW_STRUCTURE = (
    ("poll_activity", "FunctionDef.body[1] > Try.body[8]", "ea938e2aed27ab943586c1985bfb81a0e1ad9ba25f5ff551e380d5a1cfd3ca69"),
    ("poll_activity", "FunctionDef.body[1] > Try.handlers[0] > ExceptHandler.body[1][except:Exception]", "7dfbe0a9a269611acabc9bf26b932582bc7da32fe4c52e33b9baad3eafc2ea50"),
    ("sedentary_snapshot", "FunctionDef.body[1]", "f75e8abc1c35d1d3bce63ab6772520c3926abfaea72dbda6d77890b7329a6795"),
    ("activity_view", "FunctionDef.body[1]", "7dfbe0a9a269611acabc9bf26b932582bc7da32fe4c52e33b9baad3eafc2ea50"),
    ("clear_activity_history", "FunctionDef.body[1]", "19d58f6ffa5940db995d5a25037d1ca375dab925e5dca8a0619eace69a4f64ab"),
    ("start_horror_mode", "FunctionDef.body[1]", "a05ec4b15bfaff742d27f949c4045dd117e69726c9168f91dd26484eeb13794c"),
    ("stop_horror_mode", "FunctionDef.body[0]", "1c2e3da88efbe706301b012546c9894422040ff7a49c84b69e08c582f35d9ff9"),
    ("reset_horror_mode", "FunctionDef.body[0]", "8977b52f3280bb6765473374c369b7fee3b3f75614e12abaf24cc255b3c30424"),
    ("horror_snapshot", "FunctionDef.body[0]", "c0d4ea13742b620e95e621a1e9ac5fd4481c81c5167ab8727a05fabc96faab7d"),
    ("set_horror_enabled", "FunctionDef.body[0]", "daffa597ad84129daaa6bebb170a7b5836bdc9095c1891fcf068a45cffadefc0"),
    ("start_human_test", "FunctionDef.body[1]", "06e5cf8838e4a270be618ae25ac5776fd2914fe1ae343693d3983ecfe605576c"),
    ("stop_human_test", "FunctionDef.body[0]", "e9304a9ace4d6d566a6478825c8a2ab95f94f99c48fca6365b60a84c8c3e1425"),
    ("reset_human_test", "FunctionDef.body[0]", "889459b5af6136fa6921a051e9c38f7ecb89ec493f5b79a6d9fa19d5270cfa37"),
    ("human_snapshot", "FunctionDef.body[0]", "c0278ba5b6f5d54217e98d39ddbf00e81e45665ce8022601b7ef43928615b424"),
    ("set_human_enabled", "FunctionDef.body[0]", "c68eda932f38f6239e7928c2c2f54ff0a53dbd3cb479030123f53f8b2e725a83"),
    ("start_counter_attack", "FunctionDef.body[1]", "83a7996d2a9ac8958ce44e207c837098ac14874bcf46d8432fd2b7301e6cd942"),
    ("stop_counter_attack", "FunctionDef.body[1]", "5b7f207594920b78db9ceebc8c1e065dbd1428692052eca47f5204d535586c84"),
    ("reset_counter_attack", "FunctionDef.body[0]", "87e18774caad9ac9e4d302a66c76081d5a8add86a33f794488f4342b5f84ae5b"),
    ("counter_attack_snapshot", "FunctionDef.body[0]", "a2b91e568bd8f29289b77bc970a57922a5a7d58083f02a391800b33c5d96573f"),
    ("set_counter_attack_enabled", "FunctionDef.body[0]", "d76927b4b0423d2a02186ae99f409c4897d93a018729b60aa07e45146fc74355"),
    ("set_counter_attack_music_playing", "FunctionDef.body[0]", "60e06fc449f6144044ad901015a3c988d09b48d9e100e928110b71fd933e4837"),
    ("record_counter_attack_defeat", "FunctionDef.body[1]", "3eebb586b9a29304bae3ad262298489808a7254a07637e88863026f596f310b5"),
    ("force_counter_attack", "FunctionDef.body[1]", "4edfefa749a5b8d8e773ae8f57b19c4bf6051defd271c43b8887d965f40b38ca"),
    ("set_jiao_zhu_enabled", "FunctionDef.body[0]", "95c4242d270b4bd41970e9aaeeb53b3d71812ea831a8eb947a03c20ce7bb1da6"),
    ("set_jiao_zhu_state", "FunctionDef.body[0]", "12dcb9fff42ded57ce88734389763d47312de3d46d9be5e4b4d782954396d4b3"),
    ("jiao_zhu_state", "FunctionDef.body[0]", "12e44872a8226fab1820739b843cbfc98021df7b4e064953199456eba0889bb3"),
    ("reset_stream", "FunctionDef.body[1] > With.body[0][with:self._compute_lock]", "d08044d8e5f391110755de6556f4eaa5ee995152a264bfc66cf53d05ca97ab01"),
    ("close", "FunctionDef.body[0] > With.body[0][with:self._compute_lock]", "a2a91b0e470df24b1906916c49cbebd808cba73c10694dabda6c9eb3eaca7f01"),
    ("mode", "FunctionDef.body[0]", "2f110d2ec8649f4dc48adc2cccdf93d1619f8191755847375b8a4e3cee3ccde1"),
    ("session_active", "FunctionDef.body[0]", "c3429818ee2b06b93daaa1dfd6cd38caca9c62e56c2096d606ceaee8f4ef2938"),
    ("breathing", "FunctionDef.body[0]", "958aa9cda9a85d6eafe9b697f5b30cb41e482c7085d548bd214040cf4c491343"),
    ("set_mode", "FunctionDef.body[1]", "e8f1d8039622903e50e9906739af4257833c64230c52bd072001eef7b08df48a"),
    ("toggle_work_mode", "FunctionDef.body[0]", "f0a1f450fbf201540212c2e5e9925331c98fd332311a8e43d97049ffeb17681a"),
    ("toggle_game_mode", "FunctionDef.body[0]", "d5b328e95065666ce82a4366095de5fd834a2fa617f5807f78ae64f39ac4d949"),
    ("start_game_session", "FunctionDef.body[0]", "018e47b12b72498f9683ccc37bb8282cf371d02524f1b722223d1bfecaad0b77"),
    ("end_game_session", "FunctionDef.body[1]", "74fe93d70e7a51778a2ee045c0f570910e1a7ae4a29fde16eca7dc53c9af99c9"),
    ("start_breathing", "FunctionDef.body[0]", "702fb827981b919f6413a8c00ffc42bc437330aec47d9f5f01a49cef78e8cb2d"),
    ("set_breathing_status", "FunctionDef.body[1]", "b2922a43eafef71738567257f40284c31998e568ca6d36729eb2eae92968b575"),
    ("stop_breathing", "FunctionDef.body[0]", "2616cc1fb9e44fe23c0b4bde84af6a20483fd79e7f9e6cfb936dd65e2da76840"),
    ("finish_breathing", "FunctionDef.body[1]", "8c13318d9979c5d35847d2f2cb85a6e754e2a38496d73c402017f9fdfc4a684a"),
    ("reset_hrv_live", "FunctionDef.body[1]", "4a7df869e8ad9e4fab2e30042e391c1187238b9794b029c5627d03de07a45b21"),
    ("generate_daily_report", "FunctionDef.body[0]", "311a0ee2c9cc9d649322413a4fe68b30810c3be87851eeadd0bae27bec10a32b"),
    ("add_sample", "FunctionDef.body[6] > With.body[1][with:self._compute_lock]", "c2029dedbaa998ce1594e724000fa3b35a0fb2be724bfd9b9221995e2af4396c"),
    ("add_sample", "FunctionDef.body[6] > With.body[4][with:self._compute_lock]", "24b6598ca75d5aa33c52e82deb62f6a24ade0884ae0a5ef20ff9b75f7139fa7f"),
    ("_refresh_derived_locked", "FunctionDef.body[1]", "b776a80297a0e42efba93c15863592f7d596017a33bdf98407e889ec85459d01"),
    ("_refresh_derived_locked", "FunctionDef.body[6] > Try.body[4]", "a136e3b1300ab661ef7635970318abbeef76152498866d01875027dc82d4d2ad"),
    ("_refresh_derived_locked", "FunctionDef.body[7]", "b0cb045c1aac24a042dd1deb827da791aceb69e89db193212b624d0275f5aac7"),
    ("body_state", "FunctionDef.body[0]", "c22e36596a2be18028800cd8126d9168a7b4cb8c44b82e1c056ac03f41368b34"),
    ("body_state", "FunctionDef.body[3]", "a02d11e464e3c8d8daa0996736fa5f9e2c369f4cc6174f7499b50b3bfe6ead76"),
    ("daily_dashboard", "FunctionDef.body[0]", "ad123c88d72f3252a02b1611b27fca9cd1e6910c2a77c21e37e7a9098d6dee62"),
    ("trend", "FunctionDef.body[0]", "5d30a4c4ddb642b0bc5e8e3685b4d318c88fcfc6d99bfcbbafc0f5d480af332d"),
    ("hour_distribution", "FunctionDef.body[0]", "02382b85aff5ed8ef1238f649ac2d04f3698eb6f098a1028d1428c35a737a383"),
    ("snapshot", "FunctionDef.body[2]", "58a4784190f37bd07a45dfeebd0d7c58ca9df83086a50f01ecd5ab4ca1113508"),
)

# 48 个含状态锁方法在同样只规范化锁表达式后的完整方法 AST SHA-256。
BASELINE_LOCK_METHOD_AST = {
    "poll_activity": "dc22bb12742ab9464c6ecc7d341c1fdd9dcbee52c23f502ee7b67c498c947b59",
    "sedentary_snapshot": "a9800adc50be9522a3def67ca0a17fa581df42423ade1753b0db71fefd1da43d",
    "activity_view": "c5746c05c77a7d7a5b6156c5d07304c75c343a33a865d4f14201474c250d5939",
    "clear_activity_history": "680440b06917dd5ff3f8efa165845ce903992e3305ed96c9194aa3e1fcba590b",
    "start_horror_mode": "a62b5ba0195ae8798a56add77b001c203ee8db4dd543de35631c77c8cb7f8e17",
    "stop_horror_mode": "32934ab2bd80e006f1d22c9c4064128ac045a177710c71cbabdc0df6d17ce973",
    "reset_horror_mode": "c74d75d2f36253f4b475f5d620071a2f6cd6326cbe4658ec61c8afde4bbb284b",
    "horror_snapshot": "b5ceeae4d718b2469d2d5555ec589ff074a27d6177c85233ce3ea181dec21939",
    "set_horror_enabled": "4b62eaaa1e34905b00cc5fa5034ce71462c76ae040b4641fd0f2cd1508d99e9a",
    "start_human_test": "50f8977124767259e90872996dbd877395586274df52b44c5179901402b822c1",
    "stop_human_test": "c01298d78369e4acbfa2f0beeaa87cfb5d7bed71d3530d84381bea1741663ad6",
    "reset_human_test": "4825a90f7a1f6487f49c7751de79e24951805cb2d09374114194a907c1c14cfb",
    "human_snapshot": "a75754e655dafc51d945391ab9a624fc998a70d368e7b779da7d40159023cede",
    "set_human_enabled": "dcc9b831c9d0baae87b24fda85e2a1c7f8034fb3fe72f6be2fd0e749cf5e42a1",
    "start_counter_attack": "5f7355217d085198c1c725a4370720118a567193ef17a798438ac3458eb746b7",
    "stop_counter_attack": "a49d00a680356a74c972b5cfd00b19b43c5e2689c224f734926b6bd0bfdf93ef",
    "reset_counter_attack": "53907b6e1525d2c914eadf126f8d601e76652997fbd664d81fcec850f7b66ad7",
    "counter_attack_snapshot": "c042602c55916e3d3d3c00875a51b3e7efefd547c2e19c64de22d027c6fbd692",
    "set_counter_attack_enabled": "7041bf5ed9cba217624231c7bd57ae6e81c9869cdd76b4d4d5b998a73b3ee549",
    "set_counter_attack_music_playing": "9bcff66bd2637cddf978136a205c1fa430bc6321b690fe244f2efa270313b46d",
    "record_counter_attack_defeat": "ee284b060e89a661fc93d70bfa3df348f85a980d7e5455fae73748a00422beca",
    "force_counter_attack": "73f453dfa6549dba8e85fb66fc8bfa19b3bfdb06909a38a61aec4763693ce1ac",
    "set_jiao_zhu_enabled": "0c06b004dae3867c7a34e51b29423783da8a15f6000b4684daf35fd8d3c9e766",
    "set_jiao_zhu_state": "620d50294763cf38b8d458099a149ec5ac0cc7151069e49bfb6553b461c68fe4",
    "jiao_zhu_state": "0e7bcd894812427335ea498cf66060e1717d52f34e8468eea23250917942e232",
    "reset_stream": "302991a3d2537378e602df5ff1ed70172f85e89e96f41efa7e6335ef2cb755b8",
    "close": "e4f05b510ea35fa5bb57a2065b588cb4d57f0b48a345b56b2d56a0adeda5c63f",
    "mode": "03fd0a2fd30ec5132977fb24ce1b5c9415f37e13bf33c821adf7ce3e9ed05afe",
    "session_active": "2c95cb0b91f16cddf03abfcafadb3c21f413d924862e8d3ad88fd9f2c329e269",
    "breathing": "089c11fe7f1ef4f95236827ad4c15ef17454bd23b13339e841f7f0157d642756",
    "set_mode": "1185a1a50e1d41574132f1c2fddc06cb9ee78d25a8b7d746c6110c48e17dc468",
    "toggle_work_mode": "79cc125e7d3e9289c15d0d3bb53e5f346d90aa98160e55e494afcfd0c24c3685",
    "toggle_game_mode": "eeaba02810170e0f2dad268f9abad2b0fb647dd311b5f044fa0e315cae74c8ca",
    "start_game_session": "1a7326700a56f2d9c8e2d03fe71a68e88936cd7c9f6e30439623ed0d5e22e36a",
    "end_game_session": "0b1f418b290dfc6f14a660b7b278a8ff9f0561f1d86801c50f81ea9eb2688323",
    "start_breathing": "ec939830cb7085845e59daef1e941f3624dfbeaa1df383ef54e432404c15a4ba",
    "set_breathing_status": "ea1e734487c26489e9d7acc16901bd814962f20c0148070aaedf812ed34b30da",
    "stop_breathing": "4d1bbfc5bfe3c4716bf89c4ed81dc1c5d1dbd9d8dd102bcbe2d694422da000d9",
    "finish_breathing": "3046bb8e727b5b0a62f07448b5577f0a31ba00605040814d49b480a8a9502eae",
    "reset_hrv_live": "88421d7c66bf7bbdd13a18c3863171f2dd30c2c46bbdf0056d2f239647839ae2",
    "generate_daily_report": "0f027308a9eac344831ebc0cfda84317044f8f6a187379cbbe3a3f631a6a086f",
    "add_sample": "a44d3151a8ce2f411a2c085d81305d6e5c017af8dd84fbde2b73050daaf7f930",
    "_refresh_derived_locked": "8ddacc9dbedfbc972a027c3d0a9fb771e345594fcb9605791071cf053483b57a",
    "body_state": "c76f64678743d906f8ddb0273b0b9bf4e437541a98c4a449ad2875babaa34cf4",
    "daily_dashboard": "495758ee774810c13f5b1648de03e9b4fb89a78fc4d4326899e39b3b4b670d10",
    "trend": "a97e29ea129a74df2fe2b915be1491dfdb8ffedcf0f9fafbdc693ecdf6dc0925",
    "hour_distribution": "60bf1e010878a6909d90d997f5cb6f6ff73210869727889a2dec341e0bfbfca7",
    "snapshot": "4581d1eb3a88921ba6024c5290bb353a3e95752178e9f4bcad2af2196bafdc8b",
}


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _runtime_class(source: str | None = None) -> ast.ClassDef:
    tree = _parse(RUNTIME_PATH) if source is None else ast.parse(source)
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MonitorRuntime")


def _transaction_contexts() -> dict[str, list[tuple[str, ...]]]:
    """记录每个方法内每个 self._state.transaction() 的外层 with 表达式栈。"""
    result: dict[str, list[tuple[str, ...]]] = {}
    cls = _runtime_class()
    for func in cls.body:
        if not isinstance(func, ast.FunctionDef):
            continue
        found: list[tuple[str, ...]] = []

        def walk(node: ast.AST, stack: list[str]) -> None:
            if isinstance(node, ast.With):
                exprs = [ast.unparse(item.context_expr) for item in node.items]
                new_stack = stack + exprs
                if "self._state.transaction()" in exprs:
                    found.append(tuple(new_stack))
                for item in node.items:
                    walk(item.context_expr, stack)
                for stmt in node.body:
                    walk(stmt, new_stack)
                return
            for child in ast.iter_child_nodes(node):
                # 嵌套函数/类体不在外层方法的锁作用域内执行，不能把其中的 with
                # 误记为外层方法的锁窗口，也不能继承外层 with 栈。
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                    continue
                walk(child, stack)

        walk(func, [])
        if found:
            result[func.name] = found
    return result


def _is_state_lock_expr(expr: ast.AST) -> bool:
    if (isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name)
            and expr.value.id == "self" and expr.attr == "_lock"):
        return True
    return (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Attribute)
        and expr.func.attr == "transaction"
        and isinstance(expr.func.value, ast.Attribute)
        and expr.func.value.attr == "_state"
        and isinstance(expr.func.value.value, ast.Name)
        and expr.func.value.value.id == "self"
    )


class _NormalizeStateLock(ast.NodeTransformer):
    def visit_With(self, node: ast.With) -> ast.AST:
        node = self.generic_visit(node)
        for item in node.items:
            if _is_state_lock_expr(item.context_expr):
                item.context_expr = ast.Name(id="STATE_LOCK", ctx=ast.Load())
        return node


def _ast_sha256(node: ast.AST) -> str:
    dump = ast.dump(node, include_attributes=False)
    return hashlib.sha256(dump.encode("utf-8")).hexdigest()


def _window_path_label(node: ast.AST, field: str, index: int) -> str:
    label = f"{type(node).__name__}.{field}[{index}]"
    if isinstance(node, ast.If):
        label += f"[if:{ast.unparse(node.test)}]"
    elif isinstance(node, (ast.For, ast.AsyncFor)):
        label += f"[for:{ast.unparse(node.target)} in {ast.unparse(node.iter)}]"
    elif isinstance(node, ast.While):
        label += f"[while:{ast.unparse(node.test)}]"
    elif isinstance(node, ast.ExceptHandler):
        label += f"[except:{ast.unparse(node.type) if node.type else ''}]"
    elif isinstance(node, ast.With):
        contexts = []
        for item in node.items:
            expr = item.context_expr
            contexts.append(
                "STATE_LOCK" if _is_state_lock_expr(expr) else ast.unparse(expr)
            )
        label += f"[with:{','.join(contexts)}]"
    return label


# 阶段 3 第一步封存的受保护语句与完整方法 AST 基线保持不变。
# 阶段 3 第二步只允许把明确迁移到 MonitorWriter 的调用规范化回原 HealthStore 调用形态：
# 1) self._writer.<直接转发方法>(...) -> self.store.<同名方法>(...)；
# 2) self._writer.record_sample(...) -> self.store.insert_sample(..., commit=False)；
# 3) add_sample 中 try: self._writer.flush_if_due(now_mono) 回退为基线的 1 秒节流 try 块。
# 阶段 3 第三步只增加明确的 DerivedStats 白名单只读调用反向规范化；snapshot 不做任何规范化。
# 未列入白名单的任何调用或结构变化都不会被规范化，仍会导致原基线哈希断言失败。
_BASELINE_FLUSH_IF_NODE = ast.parse(
    """
if now_mono - self._last_flush_mono >= 1.0:
    self._last_flush_mono = now_mono
    try:
        self.store.flush()
    except Exception:
        logger.exception("提交健康样本批次失败")
"""
).body[0]


def _is_writer_flush_if_due_try(node: ast.AST) -> bool:
    if not isinstance(node, ast.Try):
        return False
    if node.orelse or node.finalbody or len(node.handlers) != 1 or len(node.body) != 1:
        return False
    call_stmt = node.body[0]
    if not (isinstance(call_stmt, ast.Expr) and isinstance(call_stmt.value, ast.Call)):
        return False
    call = call_stmt.value
    func = call.func
    if not (
        isinstance(func, ast.Attribute) and func.attr == "flush_if_due"
        and isinstance(func.value, ast.Attribute) and func.value.attr == "_writer"
        and isinstance(func.value.value, ast.Name) and func.value.value.id == "self"
    ):
        return False
    if call.keywords or len(call.args) != 1:
        return False
    if not (isinstance(call.args[0], ast.Name) and call.args[0].id == "now_mono"):
        return False
    handler = node.handlers[0]
    if not (
        isinstance(handler, ast.ExceptHandler)
        and isinstance(handler.type, ast.Name) and handler.type.id == "Exception"
        and handler.name is None and len(handler.body) == 1
    ):
        return False
    log_stmt = handler.body[0]
    if not (isinstance(log_stmt, ast.Expr) and isinstance(log_stmt.value, ast.Call)):
        return False
    log_call = log_stmt.value
    log_func = log_call.func
    if not (
        isinstance(log_func, ast.Attribute) and log_func.attr == "exception"
        and isinstance(log_func.value, ast.Name) and log_func.value.id == "logger"
        and len(log_call.args) == 1 and not log_call.keywords
        and isinstance(log_call.args[0], ast.Constant)
        and log_call.args[0].value == "提交健康样本批次失败"
    ):
        return False
    return True


class _NormalizeWriterExtraction(ast.NodeTransformer):
    _DIRECT_WRITER_METHODS = {
        "upsert_daily", "create_session", "finish_session", "add_highlight",
        "cleanup_before", "flush", "close",
    }

    def visit_Try(self, node: ast.Try) -> ast.AST:
        if _is_writer_flush_if_due_try(node):
            return copy.deepcopy(_BASELINE_FLUSH_IF_NODE)
        return self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> ast.AST:
        node = self.generic_visit(node)
        func = node.func
        if not (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Attribute)
            and func.value.attr == "_writer"
            and isinstance(func.value.value, ast.Name)
            and func.value.value.id == "self"
        ):
            return node
        if func.attr in self._DIRECT_WRITER_METHODS:
            func.value = ast.Attribute(value=ast.Name(id="self", ctx=ast.Load()),
                                       attr="store", ctx=ast.Load())
        elif func.attr == "record_sample":
            if any(kw.arg == "commit" for kw in node.keywords):
                return node
            func.attr = "insert_sample"
            func.value = ast.Attribute(value=ast.Name(id="self", ctx=ast.Load()),
                                       attr="store", ctx=ast.Load())
            node.keywords.append(ast.keyword(arg="commit", value=ast.Constant(value=False)))
        return node


class _NormalizeDerivedStatsExtraction(ast.NodeTransformer):
    _READ_METHODS = {
        "baseline", "daily_stats", "trend", "hour_distribution", "series_since",
    }

    def visit_Call(self, node: ast.Call) -> ast.AST:
        node = self.generic_visit(node)
        func = node.func
        if not (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Attribute)
            and func.value.attr == "_derived"
            and isinstance(func.value.value, ast.Name)
            and func.value.value.id == "self"
        ):
            return node
        if func.attr in self._READ_METHODS:
            func.value = ast.Attribute(value=ast.Name(id="self", ctx=ast.Load()),
                                       attr="store", ctx=ast.Load())
        return node


def _normalize_for_baseline(node: ast.AST) -> ast.AST:
    node = _NormalizeWriterExtraction().visit(copy.deepcopy(node))
    node = _NormalizeDerivedStatsExtraction().visit(node)
    return _NormalizeStateLock().visit(node)


def _extract_state_lock_structure(source: str | None = None):
    """提取每个状态锁窗口的规范化祖先路径与 with AST 哈希，以及含锁方法 AST 哈希。"""
    cls = _runtime_class(source)
    windows: list[tuple[str, str, str]] = []
    method_hashes: dict[str, str] = {}
    for func in cls.body:
        if not isinstance(func, ast.FunctionDef):
            continue
        found: list[tuple[tuple[str, ...], str]] = []

        def walk(node: ast.AST, path: tuple[str, ...]) -> None:
            if (isinstance(node, ast.With) and len(node.items) == 1
                    and _is_state_lock_expr(node.items[0].context_expr)):
                normalized = _normalize_for_baseline(node)
                found.append((path, _ast_sha256(normalized)))
            for field, value in ast.iter_fields(node):
                if isinstance(value, list):
                    for index, child in enumerate(value):
                        if not isinstance(child, ast.AST):
                            continue
                        if isinstance(child, (
                                ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                            continue
                        walk(child, path + (_window_path_label(node, field, index),))
                elif isinstance(value, ast.AST):
                    if isinstance(value, ast.Lambda):
                        continue
                    walk(value, path)

        walk(func, ())
        if found:
            normalized_func = _normalize_for_baseline(func)
            method_hashes[func.name] = _ast_sha256(normalized_func)
            for path, body_sha in found:
                windows.append((func.name, " > ".join(path), body_sha))
    return tuple(windows), method_hashes


def test_runtime_state_fields_are_proxies_to_single_state_source():
    state = MonitorState(day="2026-12-27", activity_enabled=True, activity_view=ActivitySnapshot())
    rt = MonitorRuntime.__new__(MonitorRuntime)
    rt._state = state

    for name in STATE_FIELDS:
        assert isinstance(getattr(MonitorRuntime, name), _StateProxy), name
        assert getattr(rt, name) is getattr(state, name), name
        assert name not in rt.__dict__, name

    # 原地修改和整体替换都必须落在同一个 MonitorState 对象上。
    rt._bpm.append((1.0, 100.0, 70))
    assert rt._bpm is state._bpm and len(state._bpm) == 1
    rt._live = {"sentinel": True}
    assert state._live == {"sentinel": True} and rt._live is state._live
    rt._closed = True
    assert state._closed is True


def _assigned_self_attrs(func: ast.FunctionDef) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        for target in targets:
            for attr in ast.walk(target):
                if (isinstance(attr, ast.Attribute)
                        and isinstance(attr.value, ast.Name)
                        and attr.value.id == "self"
                        and attr.attr.startswith("_")):
                    names.add(attr.attr)
    return names


def test_state_and_runtime_proxy_field_sets_match_exactly():
    state_cls = next(
        n for n in _parse(STATE_PATH).body
        if isinstance(n, ast.ClassDef) and n.name == "MonitorState"
    )
    init = next(n for n in state_cls.body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
    assert _assigned_self_attrs(init) - {"_lock"} == set(STATE_FIELDS)

    runtime_cls = _runtime_class()
    proxy_names = {
        node.targets[0].id
        for node in runtime_cls.body
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "_StateProxy"
    }
    assert proxy_names == set(STATE_FIELDS)

    runtime_init = next(
        n for n in runtime_cls.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"
    )
    assert _assigned_self_attrs(runtime_init) & set(STATE_FIELDS) == set()


def test_real_runtime_constructs_single_state_container(tmp_path):
    rt = MonitorRuntime(root=tmp_path)
    try:
        assert set(rt.__dict__) & set(STATE_FIELDS) == set()
        for name in STATE_FIELDS:
            assert getattr(rt, name) is getattr(rt._state, name), name
        assert rt._state.transaction() is rt._state._lock
    finally:
        rt.close()


def test_state_has_only_one_reentrant_state_lock_and_runtime_has_no_lock_attr():
    state = MonitorState(day="2026-12-27")
    with state.transaction():
        with state.transaction():
            assert state.transaction() is state.transaction()
            assert state.transaction() is state._lock
    rt = MonitorRuntime.__new__(MonitorRuntime)
    rt._state = state
    assert "_lock" not in rt.__dict__
    assert not hasattr(MonitorRuntime, "_lock")
    assert not hasattr(rt, "_lock")

    # Runtime 源码中不得再出现任何 _lock 属性访问；状态锁只存在于 state.py。
    cls = _runtime_class()
    lock_attrs = [
        (node.lineno, node.attr)
        for node in ast.walk(cls)
        if isinstance(node, ast.Attribute) and node.attr == "_lock"
    ]
    assert lock_attrs == []
    state_cls = next(
        n for n in _parse(STATE_PATH).body
        if isinstance(n, ast.ClassDef) and n.name == "MonitorState"
    )
    rlock_assigns = [
        node for node in ast.walk(state_cls)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Attribute) and t.attr == "_lock" for t in node.targets)
    ]
    assert len(rlock_assigns) == 1


def test_runtime_transaction_windows_match_every_baseline_lock_site():
    contexts = _transaction_contexts()
    counts = {name: len(items) for name, items in contexts.items()}
    assert counts == BASELINE_LOCK_WINDOWS
    assert sum(counts.values()) == 53

    # 原有嵌套顺序保持：reset_stream / close / add_sample 的 _lock 必须仍嵌在 _compute_lock 内。
    for name in ("reset_stream", "close", "add_sample"):
        for chain in contexts[name]:
            assert chain[0] == "self._compute_lock", (name, chain)
            assert "self._state.transaction()" in chain[1:], (name, chain)
    assert contexts["add_sample"] == [
        ("self._compute_lock", "self._state.transaction()"),
        ("self._compute_lock", "self._state.transaction()"),
    ]
    # 其余 49 个状态锁窗口仍只有单层状态锁，没有新增或移动锁作用域。
    single = [
        chain for name, items in contexts.items()
        if name not in ("reset_stream", "close", "add_sample")
        for chain in items
    ]
    assert len(single) == 49
    assert all(chain == ("self._state.transaction()",) for chain in single)


def test_runtime_lock_windows_match_baseline_ast_structure_and_protected_body():
    # 独立于数量表的结构基线：方法归属、分支/嵌套路径、完整 with 受保护语句 AST、
    # 以及含锁方法的完整规范化 AST 都必须与阶段 2 封存基线一致。
    windows, method_hashes = _extract_state_lock_structure()
    assert len(windows) == 53
    assert windows == BASELINE_LOCK_WINDOW_STRUCTURE
    assert method_hashes == BASELINE_LOCK_METHOD_AST


def test_lock_structure_oracle_detects_moved_or_modified_lock_without_count_change():
    base_source = """
class MonitorRuntime:
    def sample(self):
        with self._state.transaction():
            value = 1
        return value
"""
    moved_source = """
class MonitorRuntime:
    def sample(self):
        value = 0
        with self._state.transaction():
            value = 1
        return value
"""
    modified_source = """
class MonitorRuntime:
    def sample(self):
        with self._state.transaction():
            value = 2
        return value
"""
    base = _extract_state_lock_structure(base_source)
    moved = _extract_state_lock_structure(moved_source)
    modified = _extract_state_lock_structure(modified_source)

    assert len(base[0]) == len(moved[0]) == len(modified[0]) == 1
    assert base != moved
    assert base != modified


def test_writer_extraction_normalizer_is_narrow_and_only_matches_approved_calls():
    cls = _runtime_class()
    writer_calls = [
        node.func.attr for node in ast.walk(cls)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Attribute)
        and node.func.value.attr == "_writer"
    ]
    assert sorted(writer_calls) == sorted([
        "cleanup_before", "flush", "close", "create_session",
        "finish_session", "add_highlight", "upsert_daily", "upsert_daily",
        "record_sample", "flush_if_due", "cleanup_before", "upsert_daily",
    ])

    approved = ast.parse(
        "def f(self):\n"
        "    with self._state.transaction():\n"
        "        self._writer.record_sample(ts=1.0)\n"
        "        self._writer.unexpected_call()\n"
    ).body[0]
    approved_text = ast.unparse(_normalize_for_baseline(approved))
    assert "self.store.insert_sample(ts=1.0, commit=False)" in approved_text
    assert "self._writer.unexpected_call()" in approved_text

    approved_flush = ast.parse(
        "def g(self):\n"
        "    with self._compute_lock:\n"
        "        try:\n"
        "            self._writer.flush_if_due(now_mono)\n"
        "        except Exception:\n"
        '            logger.exception("提交健康样本批次失败")\n'
    ).body[0]
    flush_text = ast.unparse(_normalize_for_baseline(approved_flush))
    assert "self._last_flush_mono = now_mono" in flush_text
    assert "self.store.flush()" in flush_text

    different_flush = ast.parse(
        "def h(self):\n"
        "    try:\n"
        "        self._writer.flush_if_due(other)\n"
        "    except Exception:\n"
        '        logger.exception("提交健康样本批次失败")\n'
    ).body[0]
    different_text = ast.unparse(_normalize_for_baseline(different_flush))
    assert "self._writer.flush_if_due(other)" in different_text
    assert "self.store.flush()" not in different_text


def test_derived_stats_extraction_normalizer_is_narrow_and_only_matches_approved_calls():
    cls = _runtime_class()
    derived_calls = sorted(
        node.func.attr for node in ast.walk(cls)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Attribute)
        and node.func.value.attr == "_derived"
    )
    assert derived_calls == sorted([
        "body_state", "baseline", "baseline", "baseline", "baseline",
        "daily_stats", "daily_stats", "daily_stats",
        "trend", "trend", "trend",
        "hour_distribution", "hour_distribution",
        "series_since",
    ])

    approved = ast.parse(
        "def f(self):\n"
        "    with self._state.transaction():\n"
        "        self._derived.baseline(day, 7)\n"
        "        self._derived.upsert_daily(day, avg_bpm=70)\n"
        "        self._derived.body_state(day, baseline_days=7, min_days=3)\n"
        "        self.other.baseline(day, 7)\n"
    ).body[0]
    approved_text = ast.unparse(_normalize_for_baseline(approved))
    assert "self.store.baseline(day, 7)" in approved_text
    assert "self._derived.upsert_daily(day, avg_bpm=70)" in approved_text
    assert "self._derived.body_state(day, baseline_days=7, min_days=3)" in approved_text
    assert "self.other.baseline(day, 7)" in approved_text

    changed_args = ast.parse(
        "def g(self):\n"
        "    with self._state.transaction():\n"
        "        self._derived.baseline(day, 8)\n"
    ).body[0]
    changed_text = ast.unparse(_normalize_for_baseline(changed_args))
    assert "self.store.baseline(day, 8)" in changed_text

    # snapshot 不受 DerivedStats 规范化器影响：当前源码中没有 _derived 调用，且
    # 其方法体内也不允许出现 SnapshotFormatter 直接调用，保持原锁窗口/方法哈希。
    snapshot = next(
        n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "snapshot"
    )
    snapshot_text = ast.unparse(snapshot)
    assert "self._derived." not in snapshot_text
    assert "self._formatter." not in snapshot_text