from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "prts_messages_under_test"

if PACKAGE not in sys.modules:
    module = types.ModuleType(PACKAGE)
    module.__path__ = [str(PLUGIN_ROOT)]
    sys.modules[PACKAGE] = module

handlers = importlib.import_module(f"{PACKAGE}.handlers")
corpus_module = importlib.import_module(f"{PACKAGE}.corpus")


class Finished(Exception):
    pass


class Ctx:
    def __init__(self) -> None:
        self.sent: list[object] = []

    async def finish(self, message=None, **_kwargs) -> None:
        self.sent.append(message)
        raise Finished


def test_pack_names_uses_user_friendly_labels() -> None:
    assert handlers.pack_names(["official_game", "terra_journey", "references"]) == (
        "明日方舟官方文本、明日方舟大地寻旅、明日方舟时间线与年表"
    )
    assert handlers.pack_names([]) == "未记录"


def test_requested_packs_rejects_invalid_scope_and_empty_config() -> None:
    cfg = SimpleNamespace(packs="references", include_endfield=False)
    with pytest.raises(corpus_module.CorpusError) as exc:
        handlers.requested_packs("PRTS更新 不存在", cfg)
    assert "用法：PRTS更新 方舟 / PRTS更新 终末地 / PRTS更新 全部" in str(exc.value)

    empty_cfg = SimpleNamespace(packs="", include_endfield=False)
    with pytest.raises(corpus_module.CorpusError, match="当前没有配置可更新的资料范围"):
        handlers.requested_packs("PRTS更新", empty_cfg)


@pytest.mark.asyncio
async def test_status_uses_chinese_pack_names_without_internal_ids(monkeypatch) -> None:
    class FakeStore:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def status(self) -> dict:
            return {
                "installed": True,
                "release_id": "r-secret",
                "data_version": "a" * 64,
                "packs": [{"pack_id": "references"}, {"pack_id": "terra_journey"}],
            }

    monkeypatch.setattr(handlers, "CorpusStore", FakeStore)
    ctx = Ctx()
    with pytest.raises(Finished):
        await handlers.handle_status(ctx)
    text = str(ctx.sent[0])
    assert "明日方舟时间线与年表、明日方舟大地寻旅" in text
    assert "r-secret" not in text
    assert "a" * 12 not in text
    assert "references" not in text
