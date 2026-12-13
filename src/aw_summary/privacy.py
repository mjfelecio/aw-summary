"""Project untrusted watcher values onto labels suitable for a small report."""

import ipaddress
import ntpath
import re
from urllib.parse import urlsplit

OTHER_APP = "Other application"
CONFLICT_APP = "Ambiguous application"
OTHER_SITE = "Other website"
CONFLICT_SITE = "Ambiguous website"

# General desktop identifiers. Unrecognized values are withheld.
APP_LABELS = {
    "alacritty": "Terminal",
    "cmd": "Terminal",
    "gnome-terminal": "Terminal",
    "gnome-terminal-server": "Terminal",
    "konsole": "Terminal",
    "powershell": "Terminal",
    "terminal": "Terminal",
    "kitty": "Terminal",
    "xfce4-terminal": "Terminal",
    "x-terminal-emulator": "Terminal",
    "windows terminal": "Terminal",
    "windowsterminal": "Terminal",
    "code": "Visual Studio Code",
    "visual studio code": "Visual Studio Code",
    "codium": "VSCodium",
    "discord": "Discord",
    "obsidian": "Obsidian",
    "slack": "Slack",
    "vlc": "VLC",
    "libreoffice": "LibreOffice",
    "soffice.bin": "LibreOffice",
    "explorer": "File Manager",
    "nautilus": "File Manager",
    "nemo": "File Manager",
    "thunar": "File Manager",
    "finder": "File Manager",
}
BROWSERS = {
    "arc": ("Arc", "arc"),
    "brave": ("Brave", "brave-browser brave-browser-stable"),
    "chrome": ("Chrome", "chrome"),
    "chromium": ("Chromium", "chromium chromium-browser"),
    "edge": ("Edge", "msedge microsoft-edge microsoft-edge-stable"),
    "firefox": ("Firefox", "firefox firefox-bin firefox-esr"),
    "floorp": ("Floorp", "floorp"),
    "librewolf": ("LibreWolf", "librewolf"),
    "opera": ("Opera", "opera opera-stable"),
    "safari": ("Safari", "safari"),
    "vivaldi": ("Vivaldi", "vivaldi vivaldi-bin vivaldi-stable"),
    "waterfox": ("Waterfox", "waterfox"),
    "zen": ("Zen Browser", "zen zen-bin zen-browser"),
}
APP_BROWSERS = {
    alias: family for family, (_, aliases) in BROWSERS.items() for alias in aliases.split()
}
APP_BROWSERS.update(
    {
        "google chrome": "chrome",
        "google-chrome": "chrome",
        "google-chrome-stable": "chrome",
        "mozilla firefox": "firefox",
        "brave browser": "brave",
        "brave-browser": "brave",
        "microsoft edge": "edge",
    }
)


def application(raw: str) -> tuple[str, str | None]:
    name = ntpath.basename(raw.strip()).lower().removesuffix(".exe").removesuffix(".app")
    family = APP_BROWSERS.get(name)
    if family:
        return BROWSERS[family][0], family
    return APP_LABELS.get(name, OTHER_APP), None


def domain(value: str) -> str:
    """Normalize explicit DNS domains and URL hostnames without resolving them."""
    value = value.lower().rstrip(".")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        raise ValueError("Expected a DNS domain")
    labels = value.encode("idna").decode("ascii").split(".")
    pattern = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if len(labels) < 2 or len(value) > 253 or any(not re.fullmatch(pattern, x) for x in labels):
        raise ValueError("Expected a DNS domain")
    return ".".join(labels)


def site(url: str, approved_domains: tuple[str, ...]) -> str:
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return OTHER_SITE
        hostname = domain(parsed.hostname)
    except (ValueError, UnicodeError):
        return OTHER_SITE
    return next(
        (name for name in approved_domains if hostname == name or hostname.endswith("." + name)),
        OTHER_SITE,
    )
