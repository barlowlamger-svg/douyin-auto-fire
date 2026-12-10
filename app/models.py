from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal


MessageType = Literal["text", "image", "douyin_sticker", "random"]


@dataclass(frozen=True)
class Message:
    type: MessageType
    content: str | None = None
    path: Path | None = None
    sticker: str | None = None
    choices: tuple["Message", ...] = ()


@dataclass(frozen=True)
class Target:
    name: str
    messages: tuple[Message, ...]


@dataclass(frozen=True)
class Sticker:
    name: str
    category: str | None = None
    accessible_name: str | None = None
    fallback_index: int | None = None


@dataclass(frozen=True)
class AutoDetectConfig:
    """Auto-detect rule. Disabled by default — static list behaviour is unchanged."""
    enabled: bool = False
    min_days: int = 1
    include_broken: bool = True
    include_reigniting: bool = True
    max_targets: int = 30
    always_include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()


@dataclass(frozen=True)
class TaskConfig:
    task_id: str
    timezone: str
    targets: tuple[Target, ...]
    stickers: dict[str, Sticker]
    interval_min: float
    interval_max: float
    continue_on_error: bool
    prevent_duplicates: bool
    target_open_retries: int = 1
    target_open_timeout_seconds: float = 15.0
    auto_detect: AutoDetectConfig = AutoDetectConfig()
    # Message template used for auto-detected targets. When the fixed
    # list is cancelled (friends=[]), targets is empty and this is the
    # only place the message comes from.
    default_messages: tuple[Message, ...] = ()


@dataclass(frozen=True)
class Settings:
    task_config_path: Path
    storage_state: str | None
    cookie: str | None
    headless: bool
    browser_path: str | None
    artifacts_dir: Path
    trace: bool
    dingtalk_webhook: str | None = None
    dingtalk_secret: str | None = None
    webhook_url: str | None = None
    webhook_headers: dict[str, str] | None = None
    webhook_template: str | None = None


@dataclass(frozen=True)
class TargetResult:
    target: str
    status: Literal["success", "failed", "skipped", "duplicate", "unknown"]
    sent: int = 0
    error: str | None = None
    target_alias: str | None = None
