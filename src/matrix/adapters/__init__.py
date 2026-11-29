"""Pure Python messaging channel adapters (zero external CLI binaries)."""

from matrix.adapters.base import BaseAdapter, EventCallback
from matrix.adapters.feishu_lark import FeishuLarkAdapter
from matrix.adapters.lark_rest import FeishuLarkRestClient
from matrix.adapters.lark_ws import FeishuLarkWSClient

__all__ = [
    "BaseAdapter",
    "EventCallback",
    "FeishuLarkAdapter",
    "FeishuLarkRestClient",
    "FeishuLarkWSClient",
]
