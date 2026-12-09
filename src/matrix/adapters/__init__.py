"""消息通道适配层。入站走官方 SDK 长连接，出站走 REST + MessageGateway。"""

from matrix.adapters.base import BaseAdapter, EventCallback
from matrix.adapters.dedupe import EventDedupe
from matrix.adapters.feishu_lark import FeishuLarkAdapter
from matrix.adapters.lark_rest import FeishuLarkRestClient, LarkRestError
from matrix.adapters.lark_ws_sdk import LarkWSSubscriber, parse_p2_event

__all__ = [
    "BaseAdapter",
    "EventCallback",
    "EventDedupe",
    "FeishuLarkAdapter",
    "FeishuLarkRestClient",
    "LarkRestError",
    "LarkWSSubscriber",
    "parse_p2_event",
]
