from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from importlib import import_module
from inspect import getmembers, isabstract, isclass
from pkgutil import walk_packages
from typing import TYPE_CHECKING, Any

from src import char
from src.char import BASE_CHAR_NAME, normalize_binding_name
from src.char.base_char import BaseChar

if TYPE_CHECKING:
    from src.combat.combat import Combat


def _char_classes() -> Iterator[type[BaseChar]]:
    """查找角色模块自己定义的公开、可实例化的 BaseChar 子类。"""
    prefix = char.__name__ + "."
    for module_info in sorted(walk_packages(char.__path__, prefix), key=lambda info: info.name):
        parts = module_info.name.removeprefix(prefix).split(".")
        if module_info.name == BaseChar.__module__ or any(part.startswith("_") for part in parts):
            continue
        module = import_module(module_info.name)
        for name, cls in getmembers(module, isclass):
            if name.startswith("_") or cls.__module__ != module.__name__ or name != cls.__name__:
                continue
            if issubclass(cls, BaseChar) and not isabstract(cls):
                yield cls


def _display_msgid(cls: type[BaseChar]) -> str:
    display_name = cls.__dict__.get("display_name")
    return display_name if isinstance(display_name, str) and display_name else cls.__name__


@dataclass(frozen=True)
class CharSpec:
    canonical_name: str
    display_msgid: str
    cls: type[BaseChar]
    kwargs: dict[str, Any]


class CharFactory:
    """按专属角色类的稳定类名提供选项并实例化，未知槽位使用基类。"""

    def __init__(self, default_char_cls: type[BaseChar] = BaseChar) -> None:
        self.default_char_cls = default_char_cls
        self._entries: dict[str, CharSpec] = {}
        for cls in _char_classes():
            name = cls.__name__
            if normalize_binding_name(name) == BASE_CHAR_NAME or name in self._entries:
                raise ValueError(f"Reserved or duplicate Char name: {name!r} in {cls.__module__}")
            self._entries[name] = CharSpec(name, _display_msgid(cls), cls, {})

    def register(self, name: str, cls: type[BaseChar], *, display_msgid: str | None = None,
                 **kwargs: Any) -> CharSpec:
        """为已发现的专属类配置显示名或构造参数。"""
        previous = self.get_spec(name) if isinstance(name, str) else None
        if previous is None or previous.cls is not cls:
            raise ValueError(f"No matching Char class in src.char for {name!r}")
        spec = CharSpec(name, display_msgid or previous.display_msgid, cls, kwargs)
        self._entries[name] = spec
        return spec

    @property
    def characters(self) -> tuple[CharSpec, ...]:
        return tuple(self._entries.values())

    def get_spec(self, name: str | None) -> CharSpec | None:
        return self._entries.get(name) if name else None

    def resolve_name(self, name: str | None) -> str:
        spec = self.get_spec(name)
        return spec.canonical_name if spec else BASE_CHAR_NAME

    def name_for_behavior(self, cls: type[BaseChar]) -> str:
        """专属打法沿用其内置角色的绑定名，独立实现用自己的稳定类名。"""
        for base in cls.__mro__:
            spec = self.get_spec(base.__name__)
            if spec is not None and spec.cls is base:
                return spec.canonical_name
        return cls.__name__

    def display_msgid(self, name: str | None) -> str:
        if spec := self.get_spec(name):
            return spec.display_msgid
        name = normalize_binding_name(name)
        if name == BASE_CHAR_NAME:
            return _display_msgid(BaseChar)
        return name

    def create(self, combat: Combat, index: int, name: str | None, confidence: float,
               previous: BaseChar | None = None, *, behavior: type[BaseChar] | None = None) -> BaseChar:
        spec = self.get_spec(name)
        cls = behavior or (spec.cls if spec else self.default_char_cls)
        key = name if name and (spec or behavior) else BASE_CHAR_NAME
        score = confidence if key != BASE_CHAR_NAME else 0.0
        if type(previous) is cls and previous.combat is combat and previous.index == index and previous.char_name == key:
            previous.confidence = score
            return previous
        return cls(combat, index, char_name=key, confidence=score, **(spec.kwargs if spec else {}))
