# src/drivers/nixos_catalog.py
"""Searchable, paginated NixOS options.json catalog (search.nixos.org style)."""

import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from drivers.nixos_schema import DEFAULT_OPTIONS_SUBSET_PATH

SYSTEM_SERVICE_IDS = {
    "avahi",
    "dbus",
    "desktopManager",
    "displayManager",
    "journald",
    "libinput",
    "logind",
    "openssh",
    "pipewire",
    "printing",
    "pulseaudio",
    "thermald",
    "timesyncd",
    "udev",
    "xserver",
}

CATEGORY_RULES: List[tuple[str, tuple[str, ...]]] = [
    ("Web & Proxy", ("web-servers", "caddy", "nginx", "traefik", "haproxy")),
    ("Monitoring", ("monitoring", "grafana", "prometheus", "uptime-kuma", "netdata")),
    ("Security & DNS", ("security", "vaultwarden", "adguard", "dns", "wireguard")),
    ("Databases", ("databases", "postgresql", "mysql", "mariadb", "redis")),
    ("Media", ("multimedia", "jellyfin", "navidrome", "immich", "plex")),
    ("Dev & Git", ("forgejo", "gitea", "gitlab", "woodpecker", "ci")),
    ("Home & IoT", ("home-automation", "home-assistant", "mosquitto", "zigbee")),
    ("Productivity", ("web-apps", "nextcloud", "paperless", "syncthing")),
]

SECRET_OPTION_RE = re.compile(
    r"(passwordFile|tokenFile|secretFile|environmentFile|environmentFiles|keyFile)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class NixOSOption:
    """Represents a single NixOS module option from options.json."""

    name: str
    short_name: str
    option_type: str
    default: Any
    description: str
    is_secret_file: bool = False

    def to_dict(self) -> Dict[str, Any]:
        """Serializes option for API/UI consumption."""
        return {
            "name": self.name,
            "short_name": self.short_name,
            "type": self.option_type,
            "default": self.default,
            "description": self.description,
            "is_secret_file": self.is_secret_file,
        }


@dataclass
class NixOSServiceModule:
    """Grouped NixOS services.<id>.* module mirroring search.nixos.org/options."""

    service_id: str
    option_prefix: str
    description: str
    category: str
    is_system: bool
    declarations: List[str] = field(default_factory=list)
    options: List[NixOSOption] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serializes service module for API/UI consumption."""
        return {
            "service_id": self.service_id,
            "option_prefix": self.option_prefix,
            "description": self.description,
            "category": self.category,
            "is_system": self.is_system,
            "declarations": self.declarations,
            "option_count": len(self.options),
            "secret_options": [o.short_name for o in self.options if o.is_secret_file],
            "options": [o.to_dict() for o in self.options],
        }


class NixOSCatalog:
    """Parses NixOS options.json into searchable, categorized service modules."""

    def __init__(self, options_path: Optional[Path] = None):
        env_path = os.environ.get("NJORD_NIXOS_OPTIONS_PATH", "").strip()
        if options_path is not None:
            self.options_path = Path(options_path)
        elif env_path:
            self.options_path = Path(env_path)
        else:
            self.options_path = DEFAULT_OPTIONS_SUBSET_PATH
        self._modules: Dict[str, NixOSServiceModule] = self._load_modules()

    @staticmethod
    def _infer_category(
        service_id: str, declarations: List[str], description: str, is_system: bool
    ) -> str:
        """Infers recognizable category from NixOS module declarations and name."""
        if is_system:
            return "System"
        haystack = " ".join([service_id, *declarations, description]).lower()
        for cat_name, keywords in CATEGORY_RULES:
            if any(kw in haystack for kw in keywords):
                return cat_name
        return "Other"

    def _load_modules(self) -> Dict[str, NixOSServiceModule]:
        """Loads and groups services.<name>.* options from options.json."""
        if not self.options_path.exists():
            raise FileNotFoundError(
                f"NixOS options catalog not found: {self.options_path}"
            )
        with open(self.options_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raise ValueError("NixOS options.json must be a JSON object.")

        grouped: Dict[str, List[tuple[str, Dict[str, Any]]]] = {}
        for opt_key, opt_meta in raw.items():
            if not isinstance(opt_key, str) or not opt_key.startswith("services."):
                continue
            if not isinstance(opt_meta, dict):
                continue
            parts = opt_key.split(".")
            if len(parts) < 3:
                continue
            _, svc_id, *rest = parts
            short_name = ".".join(rest)
            grouped.setdefault(svc_id, []).append(
                (opt_key, {**opt_meta, "_short": short_name})
            )

        modules: Dict[str, NixOSServiceModule] = {}
        for svc_id, entries in sorted(grouped.items()):
            enable_entry = next(
                (meta for key, meta in entries if meta["_short"] == "enable"),
                None,
            )
            if enable_entry is None:
                continue

            declarations_raw = enable_entry.get("declarations", [])
            declarations = (
                [str(d) for d in declarations_raw]
                if isinstance(declarations_raw, list)
                else []
            )
            description = str(enable_entry.get("description") or "").strip()
            is_system = svc_id in SYSTEM_SERVICE_IDS or any(
                marker in decl
                for decl in declarations
                for marker in ("/x11/", "/printing/", "/hardware/")
            )
            category = self._infer_category(
                svc_id, declarations, description, is_system
            )

            options_list: List[NixOSOption] = []
            for opt_key, opt_meta in sorted(entries, key=lambda item: item[0]):
                short_name = str(opt_meta["_short"])
                options_list.append(
                    NixOSOption(
                        name=opt_key,
                        short_name=short_name,
                        option_type=str(opt_meta.get("type") or "unspecified"),
                        default=opt_meta.get("default"),
                        description=str(opt_meta.get("description") or "").strip(),
                        is_secret_file=bool(SECRET_OPTION_RE.search(short_name)),
                    )
                )

            modules[svc_id] = NixOSServiceModule(
                service_id=svc_id,
                option_prefix=f"services.{svc_id}",
                description=description,
                category=category,
                is_system=is_system,
                declarations=declarations,
                options=options_list,
            )
        return modules

    def get_service(self, service_id: str) -> Optional[NixOSServiceModule]:
        """Returns a NixOS service module by ID if present in options.json."""
        return self._modules.get(service_id)

    def search(
        self,
        query: str = "",
        category: str = "all",
        include_system: bool = False,
        page: int = 1,
        page_size: int = 24,
    ) -> Dict[str, Any]:
        """Searches, filters by category facet, and paginates NixOS modules."""
        q = query.strip().lower()
        cat_norm = category.strip()

        base_items = [
            mod for mod in self._modules.values() if include_system or not mod.is_system
        ]

        if q:
            base_items = [
                mod
                for mod in base_items
                if q in mod.service_id.lower()
                or q in mod.option_prefix.lower()
                or q in mod.description.lower()
            ]

        categories: Dict[str, int] = {}
        for mod in base_items:
            categories[mod.category] = categories.get(mod.category, 0) + 1

        if cat_norm and cat_norm.lower() != "all":
            filtered = [
                mod for mod in base_items if mod.category.lower() == cat_norm.lower()
            ]
        else:
            filtered = base_items

        safe_size = max(1, min(page_size, 100))
        total = len(filtered)
        total_pages = max(1, math.ceil(total / safe_size))
        safe_page = max(1, min(page, total_pages))
        start = (safe_page - 1) * safe_size
        page_items = filtered[start : start + safe_size]

        return {
            "items": [mod.to_dict() for mod in page_items],
            "total": total,
            "page": safe_page,
            "page_size": safe_size,
            "total_pages": total_pages,
            "categories": dict(sorted(categories.items())),
            "source": str(self.options_path.name),
        }
