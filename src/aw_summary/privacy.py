"""Project untrusted watcher values onto labels suitable for a small report."""

import ipaddress
import ntpath
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from tldextract import TLDExtract

OTHER_APP = "Other application"
CONFLICT_APP = "Ambiguous application"
OTHER_SITE = "Other website"
CONFLICT_SITE = "Ambiguous website"

# Canonical labels for common desktop identifiers.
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
    "file manager": "File Manager",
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
        "zen browser": "zen",
    }
)

PUBLIC_SUFFIX = TLDExtract(
    cache_dir=None,
    suffix_list_urls=(),
    fallback_to_snapshot=True,
    include_psl_private_domains=False,
)
SPECIAL_USE_TLDS = frozenset(
    {"alt", "arpa", "example", "internal", "invalid", "local", "localhost", "onion", "test"}
)
EXECUTABLE = re.compile(r"[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*", re.ASCII)
SENSITIVE_IDENTIFIER = re.compile(
    r"^(?:[sp]k[-_]|gh[pousr]_|github_pat_|xox[baprs]-|akia[a-z0-9]{16}$|"
    r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$)"
    r"|(?:^|[-_])(?:password|passwd|credential|token|secret|confidential|private)(?:[-_]|$)"
    r"|[0-9a-f]{20,}|[a-z0-9]{32,}"
)


def application_name(raw: str) -> tuple[str, str | None, bool]:
    value = raw.strip()
    basename = ntpath.basename(value)
    name = basename.lower().removesuffix(".exe").removesuffix(".app")
    family = APP_BROWSERS.get(name)
    if family:
        return BROWSERS[family][0], family, True
    if name in APP_LABELS:
        return APP_LABELS[name], None, True
    if (
        value == basename
        and value.isascii()
        and len(name) <= 48
        and EXECUTABLE.fullmatch(name)
        and name not in SPECIAL_USE_TLDS
        and not SENSITIVE_IDENTIFIER.search(name)
    ):
        return name, None, False
    return OTHER_APP, None, False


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
    if (
        len(labels) < 2
        or len(".".join(labels)) > 253
        or any(not re.fullmatch(pattern, label) for label in labels)
    ):
        raise ValueError("Expected a DNS domain")
    return ".".join(labels)


@dataclass(frozen=True)
class Disclosure:
    blocked_domains: tuple[str, ...] | None = None
    blocked_applications: frozenset[str] | None = None

    def application(self, raw: str, device: str | None = None) -> tuple[str, str | None]:
        name, family, known = application_name(raw)
        if self.blocked_applications is None:
            return (name if known else OTHER_APP), family
        if not known and device and name == device.lower().partition(".")[0]:
            return OTHER_APP, family
        return (OTHER_APP if name.lower() in self.blocked_applications else name), family

    def site(self, url: str) -> str:
        if self.blocked_domains is None:
            return OTHER_SITE
        hostname = web_hostname(url)
        if (
            hostname is None
            or hostname.rsplit(".", 1)[-1] in SPECIAL_USE_TLDS
            or any(
                hostname == blocked or hostname.endswith("." + blocked)
                for blocked in self.blocked_domains
            )
        ):
            return OTHER_SITE
        # Use the ICANN section so a private platform tenant is treated as a subdomain.
        result = PUBLIC_SUFFIX(hostname)
        if SENSITIVE_IDENTIFIER.search(result.domain):
            return OTHER_SITE
        return result.top_domain_under_public_suffix or OTHER_SITE


def web_hostname(url: str) -> str | None:
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme in {"http", "https"}
            and parsed.hostname
            and parsed.username is None
            and not parsed.netloc.startswith("[")
        ):
            return domain(parsed.hostname)
    except (ValueError, UnicodeError):
        pass
    return None
