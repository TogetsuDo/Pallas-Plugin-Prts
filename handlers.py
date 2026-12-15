from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import TYPE_CHECKING

from nonebot import logger
from pallas.api.paths import plugin_data_dir

from .config import get_config
from .corpus import CorpusError, CorpusStore, parse_pack_ids, sync_packs_locked

if TYPE_CHECKING:
    from pallas.api.commands import PluginHandlerContext

PLUGIN_ID = "prts_corpus"
ARKNIGHTS_PACKS = "official_game,reviewed_wiki,terra_journey,entities,references"
ENDFIELD_PACKS = "endfield_official_game,endfield_reviewed_knowledge"
ALL_PACKS = f"{ARKNIGHTS_PACKS},{ENDFIELD_PACKS}"
PACK_LABELS = {
    "official_game": "明日方舟官方文本",
    "reviewed_wiki": "明日方舟审核百科",
    "terra_journey": "明日方舟大地寻旅",
    "entities": "明日方舟角色与活动",
    "references": "明日方舟时间线与年表",
    "endfield_official_game": "终末地官方文本",
    "endfield_reviewed_knowledge": "终末地整理资料",
}


def pack_names(pack_ids: list[str]) -> str:
    return "、".join(PACK_LABELS.get(str(pack_id), "其他资料") for pack_id in pack_ids) or "未记录"


def requested_packs(command_text: str, cfg) -> list[str]:
    text = str(command_text or "").strip()
    scope = ""
    for prefix in ("PRTS更新", "PRTS 更新", "PRTS同步"):
        if text.casefold().startswith(prefix.casefold()):
            scope = text[len(prefix) :].strip().casefold()
            break
    if not scope:
        packs = parse_pack_ids(cfg.packs, include_endfield=cfg.include_endfield)
        if not packs:
            raise CorpusError("当前没有配置可更新的资料范围，请管理员检查插件配置。")
        return packs
    scopes = [item for item in re.split(r"[,，+\s]+", scope) if item]
    ak_scopes = {"ak", "arknights", "方舟", "明日方舟"}
    ef_scopes = {"ef", "endfield", "终末地"}
    if scopes and set(scopes) <= ak_scopes:
        return parse_pack_ids(ARKNIGHTS_PACKS)
    if scopes and set(scopes) <= ef_scopes:
        return parse_pack_ids(ENDFIELD_PACKS)
    if scope in {"all", "全部", "所有"} or (ak_scopes.intersection(scopes) and ef_scopes.intersection(scopes)):
        return parse_pack_ids(ALL_PACKS)
    raise CorpusError("用法：PRTS更新 方舟 / PRTS更新 终末地 / PRTS更新 全部（也可写 ak、ef、all）。")


async def handle_status(ctx: PluginHandlerContext) -> None:
    try:
        status = CorpusStore(Path(plugin_data_dir(PLUGIN_ID))).status()
    except Exception:  # noqa: BLE001
        logger.exception("PRTS 语料状态读取失败")
        await ctx.finish("PRTS 语料状态读取失败，请稍后再试或联系管理员。")
        return
    if not status["installed"]:
        await ctx.finish("PRTS 语料还没有准备好，请管理员发送「PRTS更新」。")
        return
    packs = pack_names([item["pack_id"] for item in status["packs"]])
    await ctx.finish(f"PRTS 语料已就绪。\n已安装资料：{packs}")


async def handle_sync(ctx: PluginHandlerContext) -> None:
    cfg = get_config()
    if not cfg.enabled:
        await ctx.finish("PRTS 语料工具当前已关闭，请管理员在插件配置中启用后再更新。")
        return
    try:
        packs = requested_packs(ctx.plain_text, cfg)
    except CorpusError as exc:
        await ctx.finish(str(exc))
        return
    await ctx.bot.send(
        ctx.event,
        f"PRTS 语料开始更新\n资料范围：{pack_names(packs)}\n完成后会再回复结果。",
    )
    try:
        pointer = await asyncio.to_thread(
            sync_packs_locked,
            Path(plugin_data_dir(PLUGIN_ID)),
            packs,
            timeout=cfg.download_timeout_sec,
        )
    except CorpusError as exc:
        logger.warning("PRTS 语料更新失败：[{}]", exc)
        await ctx.finish("PRTS 语料更新失败，请稍后再试；若持续失败，请联系管理员查看日志。")
    except Exception:  # noqa: BLE001
        logger.exception("PRTS 语料更新发生异常")
        await ctx.finish("PRTS 语料更新失败，请稍后再试；若持续失败，请联系管理员查看日志。")
    else:
        await ctx.finish(f"PRTS 语料更新完成。\n已安装资料：{pack_names(pointer['packs'])}")
