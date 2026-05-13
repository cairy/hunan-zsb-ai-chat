"""聊天与会话相关 HTTP 请求体模型（对应 ``api.routes.chat``）。"""

from typing import Any, Dict, Optional

from pydantic import BaseModel


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    client_request_id: Optional[str] = None


class CreateSessionRequest(BaseModel):
    user_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
