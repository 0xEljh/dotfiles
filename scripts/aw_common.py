from __future__ import annotations

import os
import json
import re
import subprocess
from collections import defaultdict
from datetime import datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo


_THIS_DIR = os.path.dirname(os.path.abspath(__file__))

TARGET_TZ = ZoneInfo(os.getenv("TARGET_TZ", "Asia/Singapore"))

AW_DATA_DIR = os.getenv("AW_DATA_DIR", os.path.join(_THIS_DIR, "aw-data"))

BOT_DIR = os.path.join(_THIS_DIR, "personal_telegram_bot")


def botctl_summary(subcommand: str, date_str: str) -> dict | None:
    # Phone and sleep summaries use the bot's local records without a Telegram token.
    try:
        proc = subprocess.run(
            [
                "uv",
                "run",
                "--frozen",
                "--project",
                BOT_DIR,
                "botctl",
                subcommand,
                "--date",
                date_str,
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=BOT_DIR,
        )
    except Exception as e:
        print(f"  {subcommand} subprocess error for {date_str}: {e}")
        return None

    if proc.returncode != 0:
        print(f"  {subcommand} failed for {date_str}: {proc.stderr.strip()[:200]}")
        return None

    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        print(f"  {subcommand} bad JSON for {date_str}: {e}")
        return None


def fetch_phone_hours(date_str: str) -> dict[int, dict[str, float]]:
    """Per-hour {app: seconds} of phone foreground use for date_str."""
    summary = botctl_summary("phone-summary", date_str)
    hours = (summary or {}).get("hours", {})
    return {
        int(hour): {app: float(seconds) for app, seconds in apps.items()}
        for hour, apps in hours.items()
    }


CODING_APPS = {
    "kitty",
    "terminal",
    "iterm2",
    "alacritty",
    "warp",
    "hyper",
    "wezterm",
    "wezterm-gui",
    "windowsterminal",
    "powershell",
    "pwsh",
    "cmd",
    "conhost",
    "code",
    "vscode",
    "visual studio code",
    "code - insiders",
    "t3 code",
    "t3 code (alpha)",
    "opencode",
    "claude code",
    "windsurf",
    "cursor",
    "devin",
    "vim",
    "nvim",
    "neovim",
    "nano",
    "xcode",
    "android studio",
    "eclipse",
    "notepad++",
    "jupyter",
    "jupyterlab",
    "jupyter lab",
    "jupyter-notebook",
    "jupyter notebook",
    "marimo",
    "docker",
    "postman",
    "insomnia",
    "dbeaver",
    "tableplus",
    "sequel pro",
    "pgadmin",
}

TERMINAL_APPS = {
    "kitty",
    "terminal",
    "iterm2",
    "alacritty",
    "warp",
    "hyper",
    "wezterm",
    "wezterm-gui",
    "gnome-terminal",
    "konsole",
    "xterm",
    "windowsterminal",
    "powershell",
    "pwsh",
    "cmd",
    "conhost",
    "windows terminal",
}

# First match wins; put more specific title patterns first.
TERMINAL_TOOL_PATTERNS = {
    "✳ ": "Claude Code",  # Modified indicator (asterisk-like)
    "⠐ ": "Claude Code",  # Braille dot spinner (running state)
    "⠂ ": "Claude Code",  # Braille dot spinner (alternate state)
    "claude code": "Claude Code",
    "opencode": "OpenCode",
    "oc |": "OpenCode",
    "oc:": "OpenCode",
    "nvim": "Neovim",
    "neovim": "Neovim",
    "vim": "Vim",
    "hx ": "Helix",
    "helix": "Helix",
    "lazygit": "LazyGit",
    "lazydocker": "LazyDocker",
    "htop": "htop",
    "btop": "btop",
    "aider": "Aider",
    "gemini-cli": "Gemini CLI",
    "goose": "Goose",
    "ssh ": "SSH",
    "kitten ssh": "SSH",
    "[ssh:": "SSH",  # VS Code/Windsurf remote indicator
}

AI_CHAT_SITES = {
    "chatgpt.com",
    "chat.openai.com",
    "claude.ai",
    "claude.com",
    "gemini.google.com",
    "bard.google.com",
    "aistudio.google.com",
    "grok.com",
    "perplexity.ai",
    "t3.chat",
    "poe.com",
    "you.com",
    "phind.com",
    "chat.mistral.ai",
    "chat.z.ai",
    "pi.ai",
    "character.ai",
    "copilot.microsoft.com",
}

AI_CHAT_APPS = {
    "claude",
    "chatgpt",
    "t3 chat",
    "t3.chat",
}

PLANNING_APPS = {
    "notion",
    "logseq",
    "obsidian",
    "roam",
    "craft",
    "bear",
    "apple notes",
    "notes",
    "evernote",
    "onenote",
    "remnote",
    "anytype",
    "capacities",
    "miro",
    "whimsical",
    "excalidraw",
    "tldraw",
    "figjam",
}

# Browser-based dev tools observed in ActivityWatch data. Host-wide rules are
# reserved for sites whose primary observed use is development; mixed-purpose
# sites use path rules in get_browser_dev_tool_name instead.
DEV_TOOL_SITES = {
    "github.com": "GitHub",
    "colab.research.google.com": "Google Colab",
    "devin.ai": "Devin",
    "opencode.ai": "OpenCode",
    "huggingface.co": "Hugging Face",
    "docs.z.ai": "Z.ai Docs",
    "wandb.ai": "Weights & Biases",
    "lore.kernel.org": "Linux Kernel Mailing List",
}

PLANNING_SITES = {
    "notion.so": "Notion",
    "notion.com": "Notion",
    "docs.google.com": "Google Docs",
    "drive.google.com": "Google Drive",
    "drive.usercontent.google.com": "Google Drive",
    "mail.google.com": "Gmail",
    "meet.google.com": "Google Meet",
    "teams.microsoft.com": "Microsoft Teams",
    "artificialanalysis.ai": "AI Model Research",
    "arxiv.org": "arXiv",
    "macroscope.com": "Macroscope Planning",
    "0xeljh.com": "Expedition Log",
    "ma.to": "Event Planning",
    "thinkingmachines.ai": "Technical Reading",
    "gwern.net": "Technical Reading",
    "distill.pub": "Technical Reading",
    "readthedocs.io": "Documentation",
}

# ActivityWatch has used both names for the same MacBook. Keep this explicit:
# generic DNS-suffix or trailing-number stripping can merge distinct devices.
AW_HOST_ALIASES = {
    "elijahs-macbook-air-2.tail82ff8b.ts.net": "elijahs-macbook-air.local",
}

T3_CODE_HOST = "sleeper-service.tail82ff8b.ts.net"
T3_CODE_PORT = 3773
T3_CODE_HTTPS_PORTS = {
    "sleeper-service.inanga-kardashev.ts.net": (None, 443, 9443),
    "contents-may-differ.inanga-kardashev.ts.net": (None, 443, 9443),
}

LOCALHOST_HOSTS = {
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "::1",
}

JUPYTER_LOCAL_PATH_PREFIXES = (
    "/lab",
    "/notebooks",
    "/tree",
)

EXCLUDED_APPS = {
    "loginwindow",  # macOS lock screen / sleep state
    "screensaverengine",
    "screeninactivity",  # Idle state indicator
    "explorer",  # Task View, Task Switching, Program Manager
    "searchhost",  # Windows Search
    "shellexperiencehost",  # Windows Shell
    "lockapp",
    "systemsettings",  # Settings app during idle
    # Games / shared-computer noise
    "forzahorizon6",
}


# Mobile-only additions to the desktop categories.
PHONE_CODING_APPS = {
    "termux",
    "termius",
    "juicessh",
    "connectbot",
    "pydroid 3",
    "pydroid",
    "github",
    "working copy",
    "spck editor",
    "acode",
    "code editor",
    "dcoder",
}
PHONE_PLANNING_APPS = {
    "com.openai.chatgpt",
    "gemini",
    "perplexity",
    "copilot",
    "poe",
}


CODING_APP_DISPLAY_NAMES: dict[str, str] = {
    "code": "VS Code",
    "vscode": "VS Code",
    "visual studio code": "VS Code",
    "code - insiders": "VS Code",
    "t3 code": "T3 Code",
    "t3 code (alpha)": "T3 Code",
    "opencode": "OpenCode",
    "claude code": "Claude Code",
    "nvim": "Neovim",
    "neovim": "Neovim",
    "jupyter": "Jupyter",
    "jupyterlab": "Jupyter",
    "jupyter lab": "Jupyter",
    "jupyter-notebook": "Jupyter",
    "jupyter notebook": "Jupyter",
    "marimo": "Marimo",
}

# First matching substring wins.
AI_CHAT_DISPLAY_RULES: list[tuple[str, str]] = [
    ("chat.z.ai", "Z.ai Chat"),
    ("chatgpt", "ChatGPT"),
    ("openai", "ChatGPT"),
    ("claude", "Claude"),
    ("gemini", "Gemini"),
    ("bard", "Gemini"),
    ("grok", "Grok"),
    ("perplexity", "Perplexity"),
    ("aistudio", "AI Studio"),
    ("t3.chat", "T3"),
    ("copilot", "Copilot"),
    ("phind", "Phind"),
    ("poe", "Poe"),
]

AI_CHAT_APP_DISPLAY_NAMES: dict[str, str] = {
    "claude": "Claude",
    "chatgpt": "ChatGPT",
    "com.openai.chatgpt": "ChatGPT",
    "t3 chat": "T3",
    "t3.chat": "T3",
}


def coding_app_display_name(normalized_app: str) -> str:
    return CODING_APP_DISPLAY_NAMES.get(normalized_app, normalized_app.title())


def ai_chat_display_name_from_site(ai_site: str) -> str:
    site_low = ai_site.lower()
    for needle, label in AI_CHAT_DISPLAY_RULES:
        if needle in site_low:
            return label
    return ai_site.replace("www.", "").split(".")[0].title()


def ai_chat_app_display_name(normalized_app: str) -> str:
    return AI_CHAT_APP_DISPLAY_NAMES.get(normalized_app, normalized_app.title())


def match_ai_chat_site(domain: str) -> str | None:
    d = domain.lower()
    for ai_site in AI_CHAT_SITES:
        if is_domain_or_subdomain(d, ai_site):
            return ai_chat_display_name_from_site(ai_site)
    return None


def parse_timestamp(ts_str: str) -> datetime:
    dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    return dt.astimezone(TARGET_TZ)


def get_event_time_range(event: dict) -> tuple[datetime, datetime] | tuple[None, None]:
    ts_str = event.get("timestamp", "")
    if not ts_str:
        return None, None
    start = parse_timestamp(ts_str)
    duration = event.get("duration", 0) or 0
    end = start + timedelta(seconds=duration)
    return start, end


def canonical_aw_host(hostname: str) -> str:
    hostname = hostname.lower()
    return AW_HOST_ALIASES.get(hostname, hostname)


def extract_host_from_bucket(bucket_name: str) -> str | None:
    if not bucket_name:
        return None
    match = re.match(r"^aw-watcher-(?:window|afk)_(.+)$", bucket_name)
    if match:
        return canonical_aw_host(match.group(1))
    match = re.match(r"^aw-watcher-web(?:-[^_]+)?_(.+)$", bucket_name)
    if match:
        return canonical_aw_host(match.group(1))
    return None


def merge_intervals(
    intervals: list[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    if not intervals:
        return []
    sorted_intervals = sorted(intervals, key=lambda x: x[0])
    merged = [sorted_intervals[0]]
    for start, end in sorted_intervals[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def build_not_afk_periods_by_host(afk_events_by_host: dict) -> dict:
    periods_by_host = defaultdict(list)
    for host, events in afk_events_by_host.items():
        intervals = []
        for event in events:
            status = event.get("data", {}).get("status", "")
            if status != "not-afk":
                continue
            start, end = get_event_time_range(event)
            if not start or not end or end <= start:
                continue
            intervals.append((start, end))
        periods_by_host[canonical_aw_host(host)].extend(intervals)
    return {
        host: merge_intervals(intervals) for host, intervals in periods_by_host.items()
    }


def filter_events_by_afk(events: list, not_afk_periods_by_host: dict) -> list:
    """Keep only event portions covered by same-host ``not-afk`` periods."""

    filtered_events = []

    for event in events:
        bucket_name = event.get("_bucket", "")
        host = extract_host_from_bucket(bucket_name)
        if not host:
            continue

        host_periods = not_afk_periods_by_host.get(host)
        if not host_periods:
            continue

        event_start, event_end = get_event_time_range(event)
        if not event_start or not event_end:
            continue

        for active_start, active_end in host_periods:
            overlap_start = max(event_start, active_start)
            overlap_end = min(event_end, active_end)

            if overlap_start < overlap_end:
                filtered_event = event.copy()
                filtered_event["timestamp"] = overlap_start.isoformat()
                filtered_event["duration"] = (
                    overlap_end - overlap_start
                ).total_seconds()
                filtered_events.append(filtered_event)

    return filtered_events


def normalize_app_name(app: str) -> str:
    app = app.lower()
    if app.endswith(".exe"):
        app = app[:-4]
    return app


def phone_app_category(app: str) -> str | None:
    name = normalize_app_name(app)
    if name in CODING_APPS or name in PHONE_CODING_APPS:
        return "coding"
    if name in AI_CHAT_APPS or name in PLANNING_APPS or name in PHONE_PLANNING_APPS:
        return "planning"
    return None


def detect_terminal_tool(title: str) -> str | None:
    title_lower = title.lower() if isinstance(title, str) else ""
    for pattern, tool_name in TERMINAL_TOOL_PATTERNS.items():
        if pattern in title_lower:
            return tool_name
    return None


def is_domain_or_subdomain(hostname: str, domain: str) -> bool:
    if not hostname:
        return False
    hostname = hostname.lower()
    domain = domain.lower()
    if hostname == domain:
        return True
    # urlparse accepts malformed hosts such as "bad host.notion.com".
    return hostname.endswith(f".{domain}") and bool(re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", hostname))


def is_docs_subdomain(hostname: str) -> bool:
    if not hostname:
        return False
    return hostname.startswith("docs.") or ".docs." in hostname


def get_planning_site_name(url: str) -> str | None:
    parsed_url = urlparse(url)
    hostname = (parsed_url.hostname or "").lower()
    path = (parsed_url.path or "").lower()
    if not hostname:
        return None

    # Development sites (docs.github.com) must not also hit the docs-subdomain rule.
    if any(is_domain_or_subdomain(hostname, site) for site in DEV_TOOL_SITES):
        return None

    if hostname == "z.ai" and path.startswith(("/manage-apikey", "/subscribe")):
        return "Z.ai API Platform"

    for site, display_name in PLANNING_SITES.items():
        if is_domain_or_subdomain(hostname, site):
            return display_name

    if is_domain_or_subdomain(hostname, "github.io"):
        return "Documentation"
    if is_domain_or_subdomain(hostname, "goodfire.ai") and path.startswith(
        "/research"
    ):
        return "AI Research"
    if is_docs_subdomain(hostname):
        return "Documentation"
    return None


def get_browser_dev_tool_name(url: str, title: str = "") -> str | None:
    parsed_url = urlparse(url)
    hostname = (parsed_url.hostname or "").lower()
    path = (parsed_url.path or "").lower()
    title_lower = title.lower() if isinstance(title, str) else ""

    if hostname == T3_CODE_HOST and parsed_url.port == T3_CODE_PORT:
        return "T3 Code"

    if (
        parsed_url.scheme == "https"
        and hostname in T3_CODE_HTTPS_PORTS
        and parsed_url.port in T3_CODE_HTTPS_PORTS[hostname]
    ):
        return "T3 Code"

    if is_domain_or_subdomain(hostname, "kimi.com") and path.startswith("/code"):
        return "Kimi Code"

    for site, display_name in DEV_TOOL_SITES.items():
        if is_domain_or_subdomain(hostname, site):
            return display_name

    if hostname in LOCALHOST_HOSTS:
        if "marimo" in title_lower or "marimo" in path:
            return "Marimo"
        if "jupyterlab" in title_lower or "jupyter notebook" in title_lower:
            return "Jupyter"
        for prefix in JUPYTER_LOCAL_PATH_PREFIXES:
            if path.startswith(prefix):
                return "Jupyter"
        return "Localhost"

    return None
