"""
Repository 抽象基类
定义 Repository 接口规范
"""

from abc import ABC, abstractmethod
from typing import Generic, TypeVar, List, Optional, Any
from sqlmodel import SQLModel, Session as DBSession

T = TypeVar("T", bound=SQLModel)


class BaseRepository(ABC, Generic[T]):
    """
    Repository 抽象基类
    封装通用的 CRUD 操作模式
    """

    def __init__(self, session: DBSession):
        self.session = session

    @abstractmethod
    def get_by_id(self, id: Any) -> Optional[T]:
        """根据 ID 获取实体"""
        pass

    @abstractmethod
    def create(self, obj: T) -> T:
        """创建实体"""
        pass

    @abstractmethod
    def update(self, obj: T) -> T:
        """更新实体"""
        pass

    @abstractmethod
    def delete(self, id: Any) -> bool:
        """删除实体"""
        pass

    @abstractmethod
    def list_all(self, limit: int = 100, offset: int = 0) -> List[T]:
        """列出所有实体"""
        pass
