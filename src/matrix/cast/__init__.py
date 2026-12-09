"""话术投放（cast）：解析编号文本 → 排期 → 按序发送。"""

from matrix.cast.parser import ScriptLine, parse_script, parse_script_file
from matrix.cast.runner import CastRunner, RunSummary
from matrix.cast.store import CastMessage, CastRecord, CastStore

__all__ = [
    "ScriptLine",
    "parse_script",
    "parse_script_file",
    "CastRunner",
    "RunSummary",
    "CastMessage",
    "CastRecord",
    "CastStore",
]
