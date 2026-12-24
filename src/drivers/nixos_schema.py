# src/drivers/nixos_schema.py
"""Lightweight schema validator for generated NixOS configuration options."""

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from drivers.nixos_upstream_sync import resolve_catalog_db_path

DEFAULT_OPTIONS_SUBSET_PATH = Path(__file__).with_name("nixos_options_subset.json")


class NixSchemaValidationError(ValueError):
    """Raised when generated NixOS configuration contains invalid option paths."""

    def __init__(self, invalid_options: List[str]):
        self.invalid_options = invalid_options
        joined = ", ".join(invalid_options)
        super().__init__(f"Invalid NixOS option(s) detected: {joined}")


class NixSchemaValidator:
    """Validates NixOS option paths against subset or synced options.json schema."""

    def __init__(
        self,
        options_path: Optional[Path] = None,
        db_path: Optional[Path] = None,
    ):
        env_path = os.environ.get("NJORD_NIXOS_OPTIONS_PATH", "").strip()
        explicit_path = options_path is not None or bool(env_path)
        self.used_explicit_options_path: bool = explicit_path
        self.db_path: Optional[Path] = db_path
        self.options_path = (
            Path(options_path)
            if options_path is not None
            else (Path(env_path) if env_path else DEFAULT_OPTIONS_SUBSET_PATH)
        )
        self.options: Dict[str, Any] = self._load_options()
        if not explicit_path:
            resolved_db = resolve_catalog_db_path(db_path)
            if resolved_db.exists():
                self._merge_sqlite_option_names(resolved_db)
        self._exact_options: Set[str] = {
            opt for opt in self.options if "<name>" not in opt
        }
        self._compiled_patterns: List[re.Pattern[str]] = [
            self._compile_option_pattern(opt_name)
            for opt_name in self.options
            if "<name>" in opt_name
        ]

    def _merge_sqlite_option_names(self, db_path: Path) -> None:
        """Merges option keys from synced SQLite options table into schema."""
        conn = sqlite3.connect(str(db_path))
        try:
            for (opt_name,) in conn.execute("SELECT name FROM options"):
                if isinstance(opt_name, str) and opt_name not in self.options:
                    self.options[opt_name] = True
        finally:
            conn.close()

    def _load_options(self) -> Dict[str, Any]:
        """Loads NixOS options definitions from JSON."""
        if not self.options_path.exists():
            raise FileNotFoundError(
                f"NixOS options schema file not found: {self.options_path}"
            )
        with open(self.options_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("NixOS options schema JSON must be a dictionary.")
        return data

    @staticmethod
    def _compile_option_pattern(option_template: str) -> re.Pattern[str]:
        """Compiles a schema option key (with optional <name> wildcards) to regex."""
        parts = option_template.split(".")
        regex_parts = [
            r"[^.]+" if part == "<name>" else re.escape(part) for part in parts
        ]
        return re.compile("^" + r"\.".join(regex_parts) + "$")

    def validate_option_path(self, option_path: str) -> bool:
        """Checks whether a dotted NixOS option path matches the schema."""
        if not option_path:
            return False
        if option_path in self._exact_options:
            return True
        return any(pattern.match(option_path) for pattern in self._compiled_patterns)

    def validate_options(self, option_paths: Iterable[str]) -> Tuple[bool, List[str]]:
        """Validates an iterable of dotted option paths."""
        invalid = [opt for opt in option_paths if not self.validate_option_path(opt)]
        return len(invalid) == 0, invalid

    @staticmethod
    def _strip_comments_and_strings(nix_content: str) -> str:
        """Replaces comments and string literals so only Nix structure remains."""
        out: List[str] = []
        idx = 0
        length = len(nix_content)
        while idx < length:
            ch = nix_content[idx]
            nxt = nix_content[idx : idx + 2]
            if ch == "#":
                while idx < length and nix_content[idx] != "\n":
                    idx += 1
                continue
            if nxt == "/*":
                end = nix_content.find("*/", idx + 2)
                idx = length if end == -1 else end + 2
                continue
            if nxt == "''":
                idx += 2
                while idx < length:
                    if nix_content[idx : idx + 3] == "'''":
                        idx += 3
                        continue
                    if nix_content[idx : idx + 2] == "''":
                        idx += 2
                        break
                    idx += 1
                out.append('""')
                continue
            if ch == '"':
                idx += 1
                while idx < length:
                    if nix_content[idx] == "\\":
                        idx += 2
                        continue
                    if nix_content[idx] == '"':
                        idx += 1
                        break
                    idx += 1
                out.append('"NAME"')
                continue
            out.append(ch)
            idx += 1
        return "".join(out)

    @classmethod
    def extract_option_paths(cls, nix_content: str) -> List[str]:
        """Extracts dotted NixOS option paths from a NixOS module string."""
        cleaned = cls._strip_comments_and_strings(nix_content)
        # Drop module header '{ ... }:' if present
        colon_idx = cleaned.find("}:")
        body = cleaned[colon_idx + 2 :] if colon_idx != -1 else cleaned

        paths: List[str] = []
        scope_stack: List[List[str]] = []
        idx = 0
        length = len(body)

        while idx < length:
            ch = body[idx]
            if ch == "{":
                scope_stack.append([])
                idx += 1
                continue
            if ch == "}":
                if scope_stack:
                    scope_stack.pop()
                idx += 1
                continue

            # Look for 'attr.path =' assignment outside lists (linear, no ReDoS)
            match = re.match(
                r'\s*((?:[A-Za-z0-9_-]+|"NAME")'
                r'(?:\.(?:[A-Za-z0-9_-]+|"NAME"))*)\s*=',
                body[idx:],
            )
            if match:
                raw_key = match.group(1).replace('"NAME"', "NAME")
                segments = [seg for seg in raw_key.split(".") if seg]
                idx += match.end()
                # Skip whitespace to see if RHS opens a nested attrset
                while idx < length and body[idx].isspace():
                    idx += 1
                full_segments: List[str] = []
                for frame in scope_stack:
                    full_segments.extend(frame)
                full_segments.extend(segments)
                if idx < length and body[idx] == "{":
                    scope_stack.append(segments)
                    idx += 1
                    continue
                paths.append(".".join(full_segments))
                # Advance to statement terminator ';' while respecting brackets
                depth_list = 0
                depth_brace = 0
                while idx < length:
                    cur = body[idx]
                    if cur == "[":
                        depth_list += 1
                    elif cur == "]" and depth_list > 0:
                        depth_list -= 1
                    elif cur == "{":
                        depth_brace += 1
                    elif cur == "}" and depth_brace > 0:
                        depth_brace -= 1
                    elif cur == ";" and depth_list == 0 and depth_brace == 0:
                        idx += 1
                        break
                    idx += 1
                continue
            idx += 1
        return paths

    def validate_nix_config(self, nix_content: str) -> Tuple[bool, List[str]]:
        """Extracts and validates all NixOS option paths in generated Nix config."""
        extracted = self.extract_option_paths(nix_content)
        if not extracted:
            return False, ["<empty_or_unparseable_nix_config>"]
        return self.validate_options(extracted)
