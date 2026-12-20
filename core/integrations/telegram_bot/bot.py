"""KaAnubis Audio Workbench (KAW) - Thin Telegram Bot Adapter (aiogram 3 + httpx).

Communicates exclusively with the local KAW FastAPI Core (http://127.0.0.1:8765):
  - Zero direct SQLite access
  - Shared WorkerManager (GPU Semaphore=1 protects 4GB VRAM)
  - Live status reporting (IDLE / BUSY / ERROR) back to KAW WebSocket & dynamic TELEGRAM tab
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Any

import httpx
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

API_URL = os.environ.get("KAW_API_URL", "http://127.0.0.1:8765").rstrip("/")
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
INTERNAL_TOKEN = os.environ.get("KAW_INTERNAL_TOKEN", "").strip()

ALLOWED_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".opus"}
MSG_TO_SHA: dict[int, str] = {}

router = Router()


async def report_event(status: str | None = None, message: str | None = None) -> None:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(
                f"{API_URL}/api/bot/event",
                json={"status": status, "message": message},
                headers={"X-KAW-Internal-Token": INTERNAL_TOKEN},
            )
    except Exception:
        pass


async def get_owner_id() -> str:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{API_URL}/api/bot/status")
            if r.status_code == 200:
                return str(r.json().get("owner_telegram_id") or "")
    except Exception:
        pass
    return ""


async def is_authorized(user_id: int) -> bool:
    owner = await get_owner_id()
    return bool(owner) and str(user_id) == owner


def track_keyboard(sha: str) -> InlineKeyboardMarkup:
    s = sha[:16]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔬 X-Ray + Spec", callback_data=f"xray:{s}"),
                InlineKeyboardButton(text="🎧 MP3 320k", callback_data=f"mp3:{s}"),
            ],
            [
                InlineKeyboardButton(text="🎚 Мастеринг ▸", callback_data=f"mmenu:{s}"),
                InlineKeyboardButton(text="📄 HTML Report", callback_data=f"html:{s}"),
            ],
        ]
    )


def master_presets_keyboard(sha: str, presets: dict[str, Any]) -> InlineKeyboardMarkup:
    s = sha[:16]
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for pid, pdata in presets.items():
        name = str(pdata.get("name") or pid)
        row.append(InlineKeyboardButton(text=f"🎛 {name}", callback_data=f"mp:{pid}:{s}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="⬅ Назад", callback_data=f"mback:{s}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _esc_md(text: str) -> str:
    """Escape Markdown v1 special characters in user filenames/titles."""
    for ch in ("\\", "_", "*", "`", "["):
        text = text.replace(ch, f"\\{ch}")
    return text


def extract_performer_and_title(asset: dict[str, Any]) -> tuple[str | None, str]:
    tags = (asset.get("metadata") or {}).get("tags") or {}
    performer = (tags.get("artist") or tags.get("albumartist") or tags.get("performer") or "").strip() or None
    title = (tags.get("title") or asset.get("display_name") or "Track").strip()
    return performer, title


async def resolve_full_sha(short_sha: str) -> dict[str, Any] | None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(f"{API_URL}/api/assets")
        if r.status_code != 200:
            return None
        for a in r.json().get("assets", []):
            if a["sha256"].startswith(short_sha):
                return a
    return None


@router.message(Command("pair"))
async def cmd_pair(message: Message) -> None:
    parts = (message.text or "").split()
    if len(parts) < 2:
        await message.answer("Использование: `/pair <6-значный код>` из вкладки TELEGRAM в KAW.", parse_mode="Markdown")
        return
    code = parts[1].strip()
    uid = str(message.from_user.id) if message.from_user else ""
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.post(
            f"{API_URL}/api/bot/verify-pair",
            json={"code": code, "telegram_id": uid},
            headers={"X-KAW-Internal-Token": INTERNAL_TOKEN},
        )
    if r.status_code == 200 and r.json().get("paired"):
        await message.answer(f"✅ Успешно привязано! Ваш Telegram ID `{uid}` теперь владелец KAW.", parse_mode="Markdown")
        await report_event("IDLE", f"Paired owner {uid}")
    else:
        await message.answer("❌ Неверный или истёкший код `/pair`. Сгенерируйте новый в KAW.")


@router.message(Command("start", "help"))
async def cmd_start(message: Message) -> None:
    uid = message.from_user.id if message.from_user else 0
    if not await is_authorized(uid):
        await message.answer(
            "🔒 *KaAnubis Audio Workbench (KAW)*\n\n"
            "Доступ ограничен владельцем. Сгенерируйте 6-значный код во вкладке `TELEGRAM` на ПК "
            "и отправьте сюда:\n`/pair 123456`",
            parse_mode="Markdown",
        )
        return
    await message.answer(
        "🎛 *KaAnubis Audio Workbench (KAW) — Telegram Bridge*\n\n"
        "• Перешлите аудиофайл (MP3/WAV/FLAC/M4A до 20 МБ) → попадёт в CAS `media_pool` + авто X-Ray\n"
        "• Ответьте (reply) текстом на аудио → сохранится как лирика/промпт в `catalog.db`\n"
        "• `/recent` — последние треки и рендеры\n"
        "• `/status` — состояние ПК, GPU и очереди задач",
        parse_mode="Markdown",
    )


@router.message(Command("lan"))
async def cmd_lan(message: Message) -> None:
    if not message.from_user or not await is_authorized(message.from_user.id):
        return
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(f"{API_URL}/api/network/info")
        if r.status_code != 200:
            await message.answer("❌ Не удалось получить сетевые настройки KAW.")
            return
        info = r.json()
    enabled = bool(info.get("lan_enabled"))
    lan_url = info.get("lan_url") or "http://127.0.0.1:8765"
    pin = info.get("pin") or "------"
    status_line = "🟢 Включён" if enabled else "🔴 Выключен (включите в Настройках KAW)"
    await message.answer(
        f"📱 *LAN Web Access (Mobile Companion)*\n"
        f"• Статус: {status_line}\n"
        f"• Ссылка: {lan_url}/?mode=mobile\n"
        f"• PIN-код: `{pin}`\n\n"
        f"_Нажмите на PIN, чтобы скопировать. Команда доступна только владельцу._",
        parse_mode="Markdown",
    )


@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    if not message.from_user or not await is_authorized(message.from_user.id):
        return
    async with httpx.AsyncClient(timeout=10.0) as client:
        h = (await client.get(f"{API_URL}/api/system/health")).json()
        aj = (await client.get(f"{API_URL}/api/jobs/active")).json().get("jobs", [])
        assets = (await client.get(f"{API_URL}/api/assets")).json().get("assets", [])
    gpu = h.get("gpu", {})
    gpu_str = f"{gpu.get('name')} ({gpu.get('vram_used_mb')}/{gpu.get('vram_total_mb')} MB)" if gpu.get("available") else "CPU Only"
    jobs_str = "\n".join(f"• {j['task_type'].upper()} {j.get('progress', 0)}% — {j.get('stage', '')}" for j in aj) or "Нет активных задач"
    await message.answer(
        f"🖥 *KAW Core Online*\n"
        f"• GPU: `{gpu_str}`\n"
        f"• Треков/версий в БД: `{len(assets)}`\n"
        f"• Очередь:\n{jobs_str}",
        parse_mode="Markdown",
    )


@router.message(Command("recent"))
async def cmd_recent(message: Message) -> None:
    if not message.from_user or not await is_authorized(message.from_user.id):
        return
    async with httpx.AsyncClient(timeout=10.0) as client:
        assets = (await client.get(f"{API_URL}/api/assets")).json().get("assets", [])[:6]
    if not assets:
        await message.answer("Библиотека пуста. Отправьте аудиофайл сюда или импортируйте в KAW.")
        return
    for a in assets:
        prefix = "↳ " if a.get("parent_sha256") else "🎵 "
        sent = await message.answer(
            f"{prefix}*{a['display_name']}*\n`{a['sha256'][:10]}` · {round(a.get('duration_sec', 0), 1)}s",
            parse_mode="Markdown",
            reply_markup=track_keyboard(a["sha256"]),
        )
        MSG_TO_SHA[sent.message_id] = a["sha256"]


@router.message(F.audio | F.document)
async def handle_audio_upload(message: Message, bot: Bot) -> None:
    if not message.from_user or not await is_authorized(message.from_user.id):
        return
    media = message.audio or message.document
    if not media:
        return
    fname = getattr(media, "file_name", None) or "telegram_audio.mp3"
    ext = Path(fname).suffix.lower() or ".mp3"
    if ext not in ALLOWED_EXTS:
        return

    await report_event("BUSY", f"Importing {fname} from Telegram...")
    wait_msg = await message.answer(f"⏳ Загружаю `{fname}` в KAW CAS...", parse_mode="Markdown")
    try:
        tg_file = await bot.get_file(media.file_id)
        buf = await bot.download_file(tg_file.file_path)
        raw_bytes = buf.read()

        async with httpx.AsyncClient(timeout=60.0) as client:
            r = await client.post(
                f"{API_URL}/api/assets/import",
                files={"file": (fname, raw_bytes, "application/octet-stream")},
                data={"source": "telegram"},
            )
            r.raise_for_status()
            data = r.json()
            asset = data["asset"]
            sha = asset["sha256"]

            # Preserve Telegram Audio performer/title tags if missing in file metadata
            tg_performer = (getattr(media, "performer", None) or "").strip()
            tg_title = (getattr(media, "title", None) or "").strip()
            cur_tags = dict((asset.get("metadata") or {}).get("tags") or {})
            if (tg_performer and not cur_tags.get("artist")) or (tg_title and not cur_tags.get("title")):
                new_tags = dict(cur_tags)
                if tg_performer and not new_tags.get("artist"):
                    new_tags["artist"] = tg_performer
                if tg_title and not new_tags.get("title"):
                    new_tags["title"] = tg_title
                await client.put(
                    f"{API_URL}/api/assets/{sha}/metadata",
                    json={"tags": new_tags},
                )
                asset.setdefault("metadata", {})["tags"] = new_tags

            # Save caption as lyrics/prompt if provided
            if message.caption and message.caption.strip():
                await client.put(
                    f"{API_URL}/api/assets/{sha}/lyrics",
                    json={"lyrics_text": message.caption.strip()},
                )

        dedup = " (уже был в базе)" if data.get("deduplicated") else ""
        sent = await wait_msg.edit_text(
            f"✅ *{_esc_md(asset['display_name'])}*{dedup}\n"
            f"SHA: `{sha[:10]}` · {asset.get('sample_rate', 0)} Hz · {round(asset.get('duration_sec', 0), 1)}s\n"
            f"_Ответьте (reply) текстом на это сообщение, чтобы привязать лирику/промпт._",
            parse_mode="Markdown",
            reply_markup=track_keyboard(sha),
        )
        MSG_TO_SHA[sent.message_id] = sha
        MSG_TO_SHA[message.message_id] = sha
        await report_event("IDLE", f"Imported {fname} ({sha[:8]})")
    except Exception as exc:
        await wait_msg.edit_text(f"❌ Ошибка импорта: {exc}")
        await report_event("ERROR", f"Import failed: {exc}")


@router.message(F.reply_to_message & F.text)
async def handle_lyrics_reply(message: Message) -> None:
    if not message.from_user or not await is_authorized(message.from_user.id):
        return
    if not message.reply_to_message or not message.text:
        return
    sha = MSG_TO_SHA.get(message.reply_to_message.message_id)
    if not sha:
        return
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.put(f"{API_URL}/api/assets/{sha}/lyrics", json={"lyrics_text": message.text})
    if r.status_code == 200:
        await message.answer(f"📝 Лирика/промпт сохранены для `{sha[:10]}` (видно в Lyrics Pad на ПК).", parse_mode="Markdown")
        await report_event("IDLE", f"Updated lyrics for {sha[:8]}")


@router.callback_query()
async def handle_callbacks(cb: CallbackQuery) -> None:
    if not cb.from_user or not await is_authorized(cb.from_user.id):
        await cb.answer("Нет доступа", show_alert=True)
        return
    if not cb.data or ":" not in cb.data:
        return
    parts = cb.data.split(":")
    action = parts[0]
    preset_id = parts[1] if action == "mp" and len(parts) >= 3 else None
    short_sha = parts[2] if action == "mp" and len(parts) >= 3 else parts[1]
    asset = await resolve_full_sha(short_sha)
    if not asset:
        await cb.answer("Трек не найден в базе", show_alert=True)
        return
    sha = asset["sha256"]

    # Instant inline menu navigation (no BUSY status needed)
    if action == "mmenu":
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"{API_URL}/api/bot/presets")
            if r.status_code == 200:
                presets = r.json().get("presets", {})
            else:
                presets = (await client.get(f"{API_URL}/api/master/presets")).json().get("presets", {})
        if not presets:
            await cb.answer("В Настройках KAW не выбрано ни одного пресета для бота.", show_alert=True)
            return
        await cb.answer("Выберите пресет мастеринга")
        if cb.message:
            try:
                await cb.message.edit_reply_markup(reply_markup=master_presets_keyboard(sha, presets))
            except Exception:
                await cb.message.answer(
                    f"🎚 Выберите пресет мастеринга для *{asset['display_name']}*:",
                    parse_mode="Markdown",
                    reply_markup=master_presets_keyboard(sha, presets),
                )
        return

    if action == "mback":
        await cb.answer()
        if cb.message:
            try:
                await cb.message.edit_reply_markup(reply_markup=track_keyboard(sha))
            except Exception:
                pass
        return

    await cb.answer("Выполняю...")
    await report_event("BUSY", f"Telegram action '{action}' on {asset['display_name']}")

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            if action == "xray":
                await client.post(f"{API_URL}/api/assets/{sha}/xray")
                xr = None
                for _ in range(90):
                    d = (await client.get(f"{API_URL}/api/assets/{sha}/xray")).json()
                    if d.get("ready"):
                        xr = d
                        break
                    await asyncio.sleep(1.0)
                if not xr:
                    await cb.message.answer("⏳ X-Ray всё ещё выполняется на ПК.")
                else:
                    s = xr["summary"]
                    verdict = "\n".join(f"• {v}" for v in s.get("verdict", []))
                    txt = (
                        f"🔬 *X-Ray: {asset['display_name']}*\n"
                        f"• LUFS: `{s.get('integrated_lufs')}` · True Peak: `{s.get('true_peak_dbtp')} dBTP`\n"
                        f"• Crest: `{s.get('crest_factor_db')} dB` · Phase: `{s.get('phase_correlation')}`\n"
                        f"• BPM: `{s.get('bpm')}` · Key: `{s.get('key')}`\n"
                        f"{verdict}"
                    )
                    spec_r = await client.get(f"{API_URL}/api/assets/{sha}/spectrogram.png")
                    if spec_r.status_code == 200:
                        await cb.message.answer_photo(
                            BufferedInputFile(spec_r.content, filename="spectrogram.png"),
                            caption=txt,
                            parse_mode="Markdown",
                        )
                    else:
                        await cb.message.answer(txt, parse_mode="Markdown")

            elif action == "mp3":
                r = await client.get(f"{API_URL}/api/assets/{sha}/export?format=mp3_320")
                r.raise_for_status()
                performer, title = extract_performer_and_title(asset)
                await cb.message.answer_audio(
                    BufferedInputFile(r.content, filename=f"{asset['display_name']}.mp3"),
                    performer=performer,
                    title=title,
                )

            elif action == "html":
                r = await client.get(f"{API_URL}/api/assets/{sha}/report?format=html")
                r.raise_for_status()
                await cb.message.answer_document(
                    BufferedInputFile(r.content, filename=f"KAW_Report_{asset['display_name']}.html")
                )

            elif action in ("m14", "mp"):
                presets = (await client.get(f"{API_URL}/api/master/presets")).json().get("presets", {})
                pid = preset_id if (action == "mp" and preset_id in presets) else "streaming_14"
                pdata = presets.get(pid) or next(iter(presets.values()))
                preset_name = str(pdata.get("name") or pid)
                recipe = pdata["recipe"]

                # Restore main keyboard on the source message
                if cb.message:
                    try:
                        await cb.message.edit_reply_markup(reply_markup=track_keyboard(sha))
                    except Exception:
                        pass

                status_m = await cb.message.answer(
                    f"🎚 Запускаю мастеринг *{preset_name}* для *{asset['display_name']}*...",
                    parse_mode="Markdown",
                )
                label = preset_name
                before_shas = {
                    x["sha256"]
                    for x in (await client.get(f"{API_URL}/api/assets")).json().get("assets", [])
                    if x.get("parent_sha256") == sha
                }
                await client.post(
                    f"{API_URL}/api/assets/{sha}/master",
                    json={"recipe": recipe, "label": label},
                )
                child = None
                for _ in range(120):
                    all_a = (await client.get(f"{API_URL}/api/assets")).json().get("assets", [])
                    child = next(
                        (
                            x
                            for x in all_a
                            if x.get("parent_sha256") == sha and x["sha256"] not in before_shas
                        ),
                        None,
                    )
                    if child:
                        break
                    await asyncio.sleep(1.5)
                if not child:
                    await status_m.edit_text("⏳ Мастеринг всё ещё выполняется на ПК.")
                else:
                    ms = (child.get("metadata") or {}).get("master_summary") or {}
                    mp3_r = await client.get(f"{API_URL}/api/assets/{child['sha256']}/export?format=mp3_320")
                    mp3_r.raise_for_status()
                    await status_m.delete()
                    performer, title = extract_performer_and_title(child)
                    if not performer:
                        performer, _ = extract_performer_and_title(asset)
                    sent = await cb.message.answer_audio(
                        BufferedInputFile(mp3_r.content, filename=f"{child['display_name']}.mp3"),
                        performer=performer,
                        title=title,
                        caption=(
                            f"✅ *Мастер готов ({preset_name})*\n"
                            f"LUFS: `{ms.get('input_lufs')}` → `{ms.get('output_lufs')}` · TP: `{ms.get('output_true_peak_dbtp')} dBTP`"
                        ),
                        parse_mode="Markdown",
                        reply_markup=track_keyboard(child["sha256"]),
                    )
                    MSG_TO_SHA[sent.message_id] = child["sha256"]

        await report_event("IDLE", f"Finished '{action}' on {asset['display_name']}")
    except Exception as exc:
        await cb.message.answer(f"❌ Ошибка: {exc}")
        await report_event("ERROR", f"Action '{action}' failed: {exc}")


async def main() -> None:
    if not BOT_TOKEN:
        print("[BOT] TELEGRAM_BOT_TOKEN missing!", flush=True)
        sys.exit(1)

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)

    me = await bot.get_me()
    # Automatically register Telegram bot command menu (same as BotFather /setcommands)
    try:
        await bot.set_my_commands(
            [
                BotCommand(command="recent", description="Последние треки и рендеры"),
                BotCommand(command="lan", description="Ссылка LAN и PIN-код для телефона"),
                BotCommand(command="status", description="Статус ПК, GPU и очереди задач"),
                BotCommand(command="pair", description="Привязать аккаунт (6-значный код)"),
                BotCommand(command="help", description="Справка и возможности KAW"),
            ]
        )
    except Exception as exc:
        print(f"[BOT] set_my_commands warning: {exc}", flush=True)

    print(f"[BOT] Online as @{me.username} (id={me.id})", flush=True)
    await report_event("IDLE", f"Online as @{me.username}")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
