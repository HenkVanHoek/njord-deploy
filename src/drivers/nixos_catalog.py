# src/drivers/nixos_catalog.py
"""Searchable, paginated NixOS options.json & Nixpkgs catalog."""

import json
import math
import os
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from drivers.nixos_schema import DEFAULT_OPTIONS_SUBSET_PATH
from drivers.nixos_upstream_sync import (
    CATEGORY_RULES,
    SECRET_OPTION_RE,
    SYSTEM_SERVICE_IDS,
    extract_option_default,
    extract_option_description,
    infer_service_category,
    resolve_catalog_db_path,
)

__all__ = [
    "CATEGORY_RULES",
    "NixOSCatalog",
    "NixOSOption",
    "NixOSPackage",
    "NixOSServiceModule",
    "SECRET_OPTION_RE",
    "SYSTEM_SERVICE_IDS",
]

FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
VERIFIED_NIXSVC_IDS = frozenset(
    {
        "adguardhome",
        "caddy",
        "onlyoffice",
        "postgresql",
        "samba-wsdd",
        "smartd",
        "uptime-kuma",
    }
)
HARDWARE_DECLARATION_RE = re.compile(
    r"(?:^|/)(?:hardware|video|audio|printing|power|smartd|input|scanning)/",
    re.IGNORECASE,
)
DEFAULT_VERIFIED_NIXSVC_PATH = (
    Path(__file__).resolve().parents[2] / "config" / "verified_nixos_services.json"
)


def load_verified_nixsvc_ids(verified_path: Optional[Path] = None) -> Set[str]:
    """Loads curated/tested NixOS service IDs merged with base verified set."""
    verified: Set[str] = set(VERIFIED_NIXSVC_IDS)
    target = verified_path or DEFAULT_VERIFIED_NIXSVC_PATH
    if target.exists():
        # noinspection PyBroadException
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
            raw_list = (
                payload.get("verified", [])
                if isinstance(payload, dict)
                else (payload if isinstance(payload, list) else [])
            )
            verified.update(str(item).strip() for item in raw_list if str(item).strip())
        except Exception:  # nosec B110
            pass
    return verified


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


_OPTIONAL_SUBMODULE_PREFIXES = (
    "nginx.",
    "smtp.",
    "registry.",
    "reverseProxy.",
    "virtualHost.",
    "ssl.",
)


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
    option_count_override: Optional[int] = None
    secret_options_override: Optional[List[str]] = None
    verified_override: Optional[bool] = None

    def get_required_options(self) -> List[NixOSOption]:
        """Returns mandatory top-level or active-submodule options."""
        all_names = {opt.short_name for opt in self.options}
        required: List[NixOSOption] = []
        for opt in self.options:
            sn = opt.short_name
            if (
                sn == "enable"
                or "<name>" in sn
                or "*" in sn
                or opt.default is not None
                or opt.option_type.startswith("null or ")
                or sn.startswith(_OPTIONAL_SUBMODULE_PREFIXES)
            ):
                continue
            if "." in sn:
                parts = sn.split(".")
                if any(
                    f"{'.'.join(parts[:idx])}.enable" in all_names
                    for idx in range(1, len(parts))
                ):
                    continue
            required.append(opt)
        return required

    @property
    def is_verified(self) -> bool:
        """Whether this NixOS module has a verified/tuned NjordDeploy profile."""
        if self.verified_override is not None:
            return self.verified_override
        return self.service_id in VERIFIED_NIXSVC_IDS

    @property
    def is_hardware_dependent(self) -> bool:
        """Whether this module targets physical hardware/host peripherals."""
        return any(HARDWARE_DECLARATION_RE.search(decl) for decl in self.declarations)

    def to_dict(self) -> Dict[str, Any]:
        """Serializes service module for API/UI consumption."""
        option_count = (
            self.option_count_override
            if self.option_count_override is not None
            else len(self.options)
        )
        secret_options = (
            self.secret_options_override
            if self.secret_options_override is not None
            else [o.short_name for o in self.options if o.is_secret_file]
        )
        return {
            "service_id": self.service_id,
            "option_prefix": self.option_prefix,
            "description": self.description,
            "category": self.category,
            "is_system": self.is_system,
            "is_verified": self.is_verified,
            "is_hardware_dependent": self.is_hardware_dependent,
            "declarations": self.declarations,
            "option_count": option_count,
            "secret_options": secret_options,
            "options": [o.to_dict() for o in self.options],
        }


@dataclass(frozen=True)
class NixOSPackage:
    """Represents a single Nixpkgs package for environment.systemPackages."""

    attr_path: str
    pname: str
    version: str
    description: str
    homepage: str
    license: str
    broken: bool = False
    unfree: bool = False
    category: str = "CLI & Utilities"

    def to_dict(self) -> Dict[str, Any]:
        """Serializes package metadata for API/UI consumption."""
        return {
            "attr_path": self.attr_path,
            "pname": self.pname,
            "version": self.version,
            "description": self.description,
            "homepage": self.homepage,
            "license": self.license,
            "broken": self.broken,
            "unfree": self.unfree,
            "category": self.category,
            "component_id": f"nixpkg:{self.attr_path}",
        }


def _build_fts_query(raw_query: str) -> str:
    """Builds safe FTS5 prefix-match query string from user search input."""
    tokens = FTS_TOKEN_RE.findall(raw_query.strip())
    if not tokens:
        return ""
    return " ".join(f'"{tok}"*' for tok in tokens)


class NixOSCatalog:
    """Queries NixOS options.json modules and synced Nixpkgs SQLite catalogs."""

    def __init__(
        self,
        options_path: Optional[Path] = None,
        db_path: Optional[Path] = None,
        verified_path: Optional[Path] = None,
    ):
        env_path = os.environ.get("NJORD_NIXOS_OPTIONS_PATH", "").strip()
        self.db_path = resolve_catalog_db_path(db_path)
        self._use_sqlite = False
        self._modules: Dict[str, NixOSServiceModule] = {}
        self._verified_ids: Set[str] = load_verified_nixsvc_ids(verified_path)

        if options_path is not None:
            self.options_path = Path(options_path)
            self._modules = self._load_modules()
        elif env_path:
            self.options_path = Path(env_path)
            self._modules = self._load_modules()
        elif self.db_path.exists():
            self.options_path = self.db_path
            self._use_sqlite = True
        else:
            self.options_path = DEFAULT_OPTIONS_SUBSET_PATH
            self._modules = self._load_modules()

    @staticmethod
    def _infer_category(
        service_id: str, declarations: List[str], description: str, is_system: bool
    ) -> str:
        """Infers recognizable category from NixOS module declarations and name."""
        return infer_service_category(service_id, declarations, description, is_system)

    def _connect_db(self) -> sqlite3.Connection:
        """Opens a read-only style SQLite connection with Row factory."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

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

        grouped: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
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
                (meta for _, meta in entries if meta["_short"] == "enable"),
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
            description = extract_option_description(enable_entry.get("description"))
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
                        default=extract_option_default(opt_meta.get("default")),
                        description=extract_option_description(
                            opt_meta.get("description")
                        ),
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

    def get_sync_status(self) -> Dict[str, Any]:
        """Returns upstream sync metadata and indexed counts."""
        if not self._use_sqlite:
            return {
                "synced": False,
                "channel": "subset",
                "synced_at": "",
                "options_count": 0,
                "service_modules_count": len(self._modules),
                "packages_count": 0,
                "source": str(self.options_path.name),
                "db_path": str(self.db_path),
            }
        conn = self._connect_db()
        try:
            meta = {
                row["key"]: row["value"]
                for row in conn.execute("SELECT key, value FROM catalog_meta")
            }
        finally:
            conn.close()
        return {
            "synced": True,
            "channel": meta.get("channel", "nixos"),
            "synced_at": meta.get("synced_at", ""),
            "options_count": int(meta.get("options_count", "0")),
            "service_modules_count": int(meta.get("service_modules_count", "0")),
            "packages_count": int(meta.get("packages_count", "0")),
            "source": meta.get("source", self.db_path.name),
            "db_path": str(self.db_path),
        }

    def _apply_verified_flag(self, mod: NixOSServiceModule) -> NixOSServiceModule:
        """Applies verified status override from curated registry."""
        mod.verified_override = mod.service_id in self._verified_ids
        return mod

    def get_service(self, service_id: str) -> Optional[NixOSServiceModule]:
        """Returns a NixOS service module by ID if present in options catalog."""
        if not self._use_sqlite:
            found = self._modules.get(service_id)
            return self._apply_verified_flag(found) if found is not None else None
        conn = self._connect_db()
        try:
            row = conn.execute(
                "SELECT * FROM service_modules WHERE service_id = ?", (service_id,)
            ).fetchone()
            if row is None:
                return None
            opt_rows = conn.execute(
                "SELECT * FROM options WHERE service_id = ? ORDER BY name",
                (service_id,),
            ).fetchall()
        finally:
            conn.close()

        options_list = [
            NixOSOption(
                name=opt["name"],
                short_name=opt["short_name"],
                option_type=opt["option_type"],
                default=json.loads(opt["default_json"]),
                description=opt["description"],
                is_secret_file=bool(opt["is_secret_file"]),
            )
            for opt in opt_rows
        ]
        return self._apply_verified_flag(
            NixOSServiceModule(
                service_id=row["service_id"],
                option_prefix=row["option_prefix"],
                description=row["description"],
                category=row["category"],
                is_system=bool(row["is_system"]),
                declarations=json.loads(row["declarations_json"]),
                options=options_list,
            )
        )

    def _search_sqlite_services(
        self,
        query: str,
        category: str,
        include_system: bool,
        verified_only: bool,
        page: int,
        page_size: int,
    ) -> Dict[str, Any]:
        """Queries synced SQLite service_modules with facets and pagination."""
        q = query.strip().lower()
        cat_norm = category.strip().lower() or "all"
        like_q = f"%{q}%"
        inc_sys_int = 1 if include_system else 0

        conn = self._connect_db()
        try:
            source_row = conn.execute(
                "SELECT value FROM catalog_meta WHERE key = 'source'"
            ).fetchone()
            source = source_row["value"] if source_row else self.db_path.name

            if verified_only:
                raw_rows = conn.execute(
                    "SELECT * FROM service_modules "
                    "WHERE (? = 1 OR is_system = 0) ORDER BY service_id",
                    (inc_sys_int,),
                ).fetchall()
                verified_mods = [
                    self._apply_verified_flag(
                        NixOSServiceModule(
                            service_id=row["service_id"],
                            option_prefix=row["option_prefix"],
                            description=row["description"],
                            category=row["category"],
                            is_system=bool(row["is_system"]),
                            declarations=json.loads(row["declarations_json"]),
                            options=[],
                            option_count_override=int(row["option_count"]),
                            secret_options_override=json.loads(
                                row["secret_options_json"]
                            ),
                        )
                    )
                    for row in raw_rows
                    if row["service_id"] in self._verified_ids
                ]
                return self._paginate_memory_modules(
                    mods=verified_mods,
                    q=q,
                    cat_norm=cat_norm,
                    page=page,
                    page_size=page_size,
                    source=source,
                )

            cat_rows = conn.execute(
                "SELECT category, COUNT(*) AS cnt FROM service_modules "
                "WHERE (? = 1 OR is_system = 0) "
                "AND (? = '' OR LOWER(service_id) LIKE ? "
                "OR LOWER(option_prefix) LIKE ? OR LOWER(description) LIKE ?) "
                "GROUP BY category ORDER BY category",
                (inc_sys_int, q, like_q, like_q, like_q),
            ).fetchall()
            categories = {row["category"]: row["cnt"] for row in cat_rows}

            total_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM service_modules "
                "WHERE (? = 1 OR is_system = 0) "
                "AND (? = '' OR LOWER(service_id) LIKE ? "
                "OR LOWER(option_prefix) LIKE ? OR LOWER(description) LIKE ?) "
                "AND (? = 'all' OR LOWER(category) = ?)",
                (inc_sys_int, q, like_q, like_q, like_q, cat_norm, cat_norm),
            ).fetchone()
            total = int(total_row["cnt"])
            safe_size = max(1, min(page_size, 100))
            total_pages = max(1, math.ceil(total / safe_size))
            safe_page = max(1, min(page, total_pages))
            offset = (safe_page - 1) * safe_size

            rows = conn.execute(
                "SELECT * FROM service_modules "
                "WHERE (? = 1 OR is_system = 0) "
                "AND (? = '' OR LOWER(service_id) LIKE ? "
                "OR LOWER(option_prefix) LIKE ? OR LOWER(description) LIKE ?) "
                "AND (? = 'all' OR LOWER(category) = ?) "
                "ORDER BY CASE WHEN LOWER(service_id) = ? THEN 0 ELSE 1 END, "
                "service_id LIMIT ? OFFSET ?",
                (
                    inc_sys_int,
                    q,
                    like_q,
                    like_q,
                    like_q,
                    cat_norm,
                    cat_norm,
                    q,
                    safe_size,
                    offset,
                ),
            ).fetchall()
        finally:
            conn.close()

        items = [
            self._apply_verified_flag(
                NixOSServiceModule(
                    service_id=row["service_id"],
                    option_prefix=row["option_prefix"],
                    description=row["description"],
                    category=row["category"],
                    is_system=bool(row["is_system"]),
                    declarations=json.loads(row["declarations_json"]),
                    options=[],
                    option_count_override=int(row["option_count"]),
                    secret_options_override=json.loads(row["secret_options_json"]),
                )
            ).to_dict()
            for row in rows
        ]
        return {
            "items": items,
            "total": total,
            "page": safe_page,
            "page_size": safe_size,
            "total_pages": total_pages,
            "categories": categories,
            "source": source,
        }

    @staticmethod
    def _paginate_memory_modules(
        mods: List[NixOSServiceModule],
        q: str,
        cat_norm: str,
        page: int,
        page_size: int,
        source: str,
    ) -> Dict[str, Any]:
        """Filters by query/category and paginates in-memory NixOS modules."""
        if q:
            mods = [
                mod
                for mod in mods
                if q in mod.service_id.lower()
                or q in mod.option_prefix.lower()
                or q in mod.description.lower()
            ]

        categories: Dict[str, int] = {}
        for mod in mods:
            categories[mod.category] = categories.get(mod.category, 0) + 1

        if cat_norm and cat_norm != "all":
            filtered = [mod for mod in mods if mod.category.lower() == cat_norm]
        else:
            filtered = mods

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
            "source": source,
        }

    def search(
        self,
        query: str = "",
        category: str = "all",
        include_system: bool = False,
        verified_only: bool = False,
        page: int = 1,
        page_size: int = 24,
    ) -> Dict[str, Any]:
        """Searches, filters by category facet, and paginates NixOS modules."""
        if self._use_sqlite:
            return self._search_sqlite_services(
                query=query,
                category=category,
                include_system=include_system,
                verified_only=verified_only,
                page=page,
                page_size=page_size,
            )

        q = query.strip().lower()
        cat_norm = category.strip().lower()

        base_items = [
            self._apply_verified_flag(mod)
            for mod in self._modules.values()
            if (include_system or not mod.is_system)
            and (not verified_only or mod.service_id in self._verified_ids)
        ]

        return self._paginate_memory_modules(
            mods=base_items,
            q=q,
            cat_norm=cat_norm,
            page=page,
            page_size=page_size,
            source=str(self.options_path.name),
        )

    def get_package(self, attr_path: str) -> Optional[NixOSPackage]:
        """Returns a Nixpkgs package record by attribute path if synced."""
        if not self._use_sqlite:
            return None
        conn = self._connect_db()
        try:
            row = conn.execute(
                "SELECT * FROM packages WHERE attr_path = ?", (attr_path,)
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return NixOSPackage(
            attr_path=row["attr_path"],
            pname=row["pname"],
            version=row["version"],
            description=row["description"],
            homepage=row["homepage"],
            license=row["license"],
            broken=bool(row["broken"]),
            unfree=bool(row["unfree"]),
            category=row["category"],
        )

    def search_packages(
        self,
        query: str = "",
        category: str = "all",
        include_unfree: bool = True,
        include_broken: bool = False,
        page: int = 1,
        page_size: int = 24,
    ) -> Dict[str, Any]:
        """Searches, filters, and paginates Nixpkgs packages (~130k+ packages)."""
        safe_size = max(1, min(page_size, 100))
        if not self._use_sqlite:
            return {
                "items": [],
                "total": 0,
                "page": 1,
                "page_size": safe_size,
                "total_pages": 1,
                "categories": {},
                "source": "not-synced",
                "synced": False,
            }

        q = query.strip().lower()
        fts_query = _build_fts_query(query)
        cat_norm = category.strip().lower() or "all"
        inc_broken = 1 if include_broken else 0
        inc_unfree = 1 if include_unfree else 0

        conn = self._connect_db()
        try:
            ch_row = conn.execute(
                "SELECT value FROM catalog_meta WHERE key = 'channel'"
            ).fetchone()
            channel = ch_row["value"] if ch_row else "nixos"

            if fts_query:
                cat_rows = conn.execute(
                    "SELECT p.category, COUNT(*) AS cnt "
                    "FROM packages p "
                    "JOIN packages_fts ON packages_fts.rowid = p.rowid "
                    "WHERE packages_fts MATCH ? "
                    "AND (? = 1 OR p.broken = 0) AND (? = 1 OR p.unfree = 0) "
                    "GROUP BY p.category ORDER BY p.category",
                    (fts_query, inc_broken, inc_unfree),
                ).fetchall()
                total_row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM packages p "
                    "JOIN packages_fts ON packages_fts.rowid = p.rowid "
                    "WHERE packages_fts MATCH ? "
                    "AND (? = 1 OR p.broken = 0) AND (? = 1 OR p.unfree = 0) "
                    "AND (? = 'all' OR LOWER(p.category) = ?)",
                    (fts_query, inc_broken, inc_unfree, cat_norm, cat_norm),
                ).fetchone()
                total = int(total_row["cnt"])
                total_pages = max(1, math.ceil(total / safe_size))
                safe_page = max(1, min(page, total_pages))
                offset = (safe_page - 1) * safe_size
                rows = conn.execute(
                    "SELECT p.* FROM packages p "
                    "JOIN packages_fts ON packages_fts.rowid = p.rowid "
                    "WHERE packages_fts MATCH ? "
                    "AND (? = 1 OR p.broken = 0) AND (? = 1 OR p.unfree = 0) "
                    "AND (? = 'all' OR LOWER(p.category) = ?) "
                    "ORDER BY CASE WHEN LOWER(p.attr_path) = ? THEN 0 "
                    "WHEN LOWER(p.pname) = ? THEN 1 "
                    "WHEN LOWER(p.attr_path) LIKE ? THEN 2 ELSE 3 END, "
                    "LENGTH(p.attr_path), p.attr_path LIMIT ? OFFSET ?",
                    (
                        fts_query,
                        inc_broken,
                        inc_unfree,
                        cat_norm,
                        cat_norm,
                        q,
                        q,
                        f"{q}%",
                        safe_size,
                        offset,
                    ),
                ).fetchall()
            else:
                like_q = f"%{q}%"
                cat_rows = conn.execute(
                    "SELECT p.category, COUNT(*) AS cnt FROM packages p "
                    "WHERE (? = 1 OR p.broken = 0) AND (? = 1 OR p.unfree = 0) "
                    "AND (? = '' OR LOWER(p.attr_path) LIKE ? "
                    "OR LOWER(p.description) LIKE ?) "
                    "GROUP BY p.category ORDER BY p.category",
                    (inc_broken, inc_unfree, q, like_q, like_q),
                ).fetchall()
                total_row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM packages p "
                    "WHERE (? = 1 OR p.broken = 0) AND (? = 1 OR p.unfree = 0) "
                    "AND (? = '' OR LOWER(p.attr_path) LIKE ? "
                    "OR LOWER(p.description) LIKE ?) "
                    "AND (? = 'all' OR LOWER(p.category) = ?)",
                    (inc_broken, inc_unfree, q, like_q, like_q, cat_norm, cat_norm),
                ).fetchone()
                total = int(total_row["cnt"])
                total_pages = max(1, math.ceil(total / safe_size))
                safe_page = max(1, min(page, total_pages))
                offset = (safe_page - 1) * safe_size
                rows = conn.execute(
                    "SELECT p.* FROM packages p "
                    "WHERE (? = 1 OR p.broken = 0) AND (? = 1 OR p.unfree = 0) "
                    "AND (? = '' OR LOWER(p.attr_path) LIKE ? "
                    "OR LOWER(p.description) LIKE ?) "
                    "AND (? = 'all' OR LOWER(p.category) = ?) "
                    "ORDER BY p.attr_path LIMIT ? OFFSET ?",
                    (
                        inc_broken,
                        inc_unfree,
                        q,
                        like_q,
                        like_q,
                        cat_norm,
                        cat_norm,
                        safe_size,
                        offset,
                    ),
                ).fetchall()
            categories = {row["category"]: row["cnt"] for row in cat_rows}
        finally:
            conn.close()

        items = [
            NixOSPackage(
                attr_path=row["attr_path"],
                pname=row["pname"],
                version=row["version"],
                description=row["description"],
                homepage=row["homepage"],
                license=row["license"],
                broken=bool(row["broken"]),
                unfree=bool(row["unfree"]),
                category=row["category"],
            ).to_dict()
            for row in rows
        ]
        return {
            "items": items,
            "total": total,
            "page": safe_page,
            "page_size": safe_size,
            "total_pages": total_pages,
            "categories": categories,
            "source": f"{channel}/packages.json",
            "synced": True,
        }
