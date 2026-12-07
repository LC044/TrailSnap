"""2026-12-07 nightly · config_manager 单例污染的回归防线。

`app.core.config_manager.config_manager` 是**模块级单例**。早期用例用
`config_manager.get_user_config = MagicMock(...)` 直接赋值改写它，赋值会永久
留在 pytest 进程里：按文件名字母序排在 `test_gallery_service.py` 之后的用例
拿到的全是假配置——用户配置根本没有落库，断言随之全错（曾经把
`queue_gallery_removal` 的夜间补测直接打成红灯）。

本文件按字母序排在 `test_gallery_service.py` / `test_nightly_settings_path_*`
之后执行，用来做「单例未被污染」这条不变量的守门人：

- 任何用例再直接赋值单例，本文件就会失败（`get_user_config` 变成 MagicMock）；
- 正确改写单例的方式是 `monkeypatch.setattr(config_manager, ...)`，用完自动还原。

注意：如果某个用例用 monkeypatch 改写了单例，pytest 还原时会在实例上留下
一个等价于原方法的 bound method，因此这里断言的是「仍然指向 ConfigManager 的
真实实现」，而不是「实例上没有属性」。
"""

import inspect
from unittest.mock import MagicMock

import pytest

from app.core.config_manager import ConfigManager, config_manager

pytestmark = [pytest.mark.smoke]


@pytest.mark.parametrize("name", ["get_user_config", "update_user_config"])
def test_config_manager_singleton_still_uses_real_implementations(name):
    method = getattr(config_manager, name)
    assert not isinstance(method, MagicMock), (
        f"config_manager.{name} 被测试直接改写成了 mock，单例已污染"
    )
    assert inspect.ismethod(method)
    assert method.__func__ is getattr(ConfigManager, name)


def test_modules_share_the_same_config_manager_singleton():
    from app.api import settings as settings_api
    from app.service import gallery_service

    assert gallery_service.config_manager is config_manager
    assert settings_api.config_manager is config_manager
