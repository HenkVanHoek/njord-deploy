# src/managers/component_manager.py

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from managers.component_reader import ComponentReader
from managers.component_renderer import (
    build_traefik_labels,
    build_traefik_labels_yaml_block,
)
from managers.component_renderer import (
    generate_deployment_artifacts as _generate_deployment_artifacts,
)
from managers.component_renderer import (
    render_component_template as _render_component_template,
)
from managers.component_writer import ComponentWriter
from utils.resource_utils import resource_path

logger = logging.getLogger(__name__)


class ComponentManager:
    """Manages component metadata and template files."""

    def __init__(
        self,
        templates_path: str,
        metadata_file_path: str,
        private_templates_path: Optional[str] = None,
        private_metadata_path: Optional[str] = None,
    ):
        self.templates_path = Path(templates_path)
        self.metadata_file = Path(metadata_file_path)

        # Auto-detect default private components overlay if present in project root
        if private_templates_path is None:
            default_priv = resource_path("private_components")
            if default_priv.exists():
                private_templates_path = str(default_priv)
                default_priv_meta = default_priv / "components_metadata.json"
                if default_priv_meta.exists():
                    private_metadata_path = str(default_priv_meta)

        self.private_templates_path = (
            Path(private_templates_path) if private_templates_path else None
        )
        self.private_metadata_path = (
            Path(private_metadata_path) if private_metadata_path else None
        )

        # Initialize Query & Command side DAL
        self.reader = ComponentReader(
            metadata_path=self.metadata_file,
            templates_path=self.templates_path,
            private_templates_path=self.private_templates_path,
            private_metadata_path=self.private_metadata_path,
        )
        self.writer = ComponentWriter(
            metadata_path=self.metadata_file,
            templates_path=self.templates_path,
            private_templates_path=self.private_templates_path,
        )

        self._components_data: Dict[str, Any] = self._load_metadata()
        self._variables_cache: Dict[str, List[Dict[str, Any]]] = (
            self._load_all_variables()
        )

    def load_metadata(self) -> Dict[str, Any]:
        """Loads and returns the main components metadata dict."""
        return self._load_metadata()

    def save_metadata(self):
        """Saves the current components data back to the JSON file."""
        self._save_metadata()

    def _load_metadata(self) -> Dict[str, Any]:
        """Loads the main components metadata file."""
        data = self.reader.get_all_metadata()
        if not data:
            return {"_njorddeploy": {}, "components": {}}
        return data

    def _load_all_variables(self) -> Dict[str, List[Dict[str, Any]]]:
        """
        Scans all component directories for variables.json and loads them
        into a central cache.
        """
        variables: Dict[str, List[Dict[str, Any]]] = {}
        components = self._components_data.get("components", {})
        for comp_id in components:
            variables[comp_id] = self.reader.get_component_variables(comp_id)
        return variables

    def _save_metadata(self):
        """Saves current components data, safely excluding private overlays."""
        clean_data = self._components_data.copy()
        comps = clean_data.get("components", {})
        if isinstance(comps, dict):
            clean_data["components"] = {
                k: v
                for k, v in comps.items()
                if not (
                    isinstance(v, dict) and (v.get("private") or v.get("is_private"))
                )
            }
        self.writer.save_metadata(clean_data)

        if self.private_metadata_path and self.private_metadata_path.exists():
            priv_comps = {
                k: v
                for k, v in comps.items()
                if isinstance(v, dict) and (v.get("private") or v.get("is_private"))
            }
            if priv_comps:
                # noinspection PyBroadException
                try:
                    with open(self.private_metadata_path, "r", encoding="utf-8") as f:
                        priv_data = json.load(f)
                except Exception:
                    priv_data = {"_njorddeploy": {}, "components": {}}
                priv_data.setdefault("components", {}).update(priv_comps)
                with open(self.private_metadata_path, "w", encoding="utf-8") as f:
                    json.dump(priv_data, f, indent=4)

    def create_package(self, pkg_id: str, name: str):
        """Adds a new package definition to the metadata."""
        if "packages" not in self._components_data:
            self._components_data["packages"] = {}
        if pkg_id in self._components_data["packages"]:
            raise ValueError(f"Package ID '{pkg_id}' already exists.")
        self._components_data["packages"][pkg_id] = {
            "name": name,
            "description": "",
            "network_type": "bridge",
        }
        self._save_metadata()

    def update_package_metadata(self, pkg_id: str, update_data: dict):
        """Updates existing package metadata fields."""
        if (
            "packages" not in self._components_data
            or pkg_id not in self._components_data["packages"]
        ):
            raise ValueError("Package not found.")
        self._components_data["packages"][pkg_id].update(update_data)
        self._save_metadata()

    def delete_package(self, pkg_id: str):
        """Removes a package definition if no components are assigned to it."""
        in_use = any(
            c.get("package_id") == pkg_id
            for c in self._components_data.get("components", {}).values()
        )
        if in_use:
            raise ValueError("Cannot delete package: components are still assigned.")
        if (
            "packages" in self._components_data
            and pkg_id in self._components_data["packages"]
        ):
            del self._components_data["packages"][pkg_id]
            self._save_metadata()

    def get_all_components(
        self, include_variables: bool = False
    ) -> List[Dict[str, Any]]:
        """Returns a list of all components with their essential data."""
        self._components_data = self._load_metadata()
        components = self._components_data.get("components", {})
        all_comps: List[Dict[str, Any]] = []
        for comp_id, comp_data in components.items():
            full_data = comp_data.copy()
            full_data["id"] = comp_id
            if "test_status" not in full_data:
                full_data["test_status"] = self.reader.get_template_status(comp_id)
            if include_variables:
                full_data["required_variables"] = self.reader.get_component_variables(
                    comp_id
                )
                full_data["variables"] = full_data["required_variables"]
            else:
                full_data["required_variables"] = []
                full_data["variables"] = []
            all_comps.append(full_data)
        return all_comps

    def get_all_packages(self) -> dict:
        """Returns the 'packages' section from the metadata file."""
        self._components_data = self._load_metadata()
        return self._components_data.get("packages", {})

    def get_component_details(self, component_id: str) -> Optional[Dict[str, Any]]:
        """Returns the full details for a single component, including AI metadata."""
        self._components_data = self._load_metadata()
        component_data = self._components_data.get("components", {}).get(component_id)
        if not component_data:
            return None

        details = component_data.copy()
        details["id"] = component_id
        if "test_status" not in details:
            details["test_status"] = self.reader.get_template_status(component_id)
        details["required_variables"] = self.reader.get_component_variables(
            component_id
        )
        details["variables"] = details["required_variables"]

        # Explicitly ensure the new AI and Package fields are present for the UI
        details.setdefault("package_id", "general-stack")
        details.setdefault("tags", [])
        details.setdefault(
            "resource_profile",
            {"cpu": "medium", "ram": "medium", "storage_type": "persistent"},
        )
        details.setdefault(
            "supported_matrix",
            {
                "modes": ["lxc", "vm"],
                "engines": ["docker", "podman"],
                "notes": "",
            },
        )

        details["has_traefik_support"] = component_data.get(
            "has_traefik_support", False
        )
        details["traefik_internal_port"] = component_data.get(
            "traefik_internal_port", None
        )
        details["conflicts_with"] = component_data.get("conflicts_with", [])

        return details

    def get_supported_matrix(self, component_id: str) -> Dict[str, Any]:
        """Returns the supported environment matrix for a component."""
        self._components_data = self._load_metadata()
        comp = self._components_data.get("components", {}).get(component_id, {})
        default_matrix = {
            "modes": ["lxc", "vm"],
            "engines": ["docker", "podman"],
            "notes": "",
        }
        matrix = comp.get("supported_matrix")
        if not isinstance(matrix, dict):
            return default_matrix
        raw_modes = matrix.get("modes")
        modes = raw_modes if isinstance(raw_modes, list) else ["lxc", "vm"]
        raw_engines = matrix.get("engines")
        engines = raw_engines if isinstance(raw_engines, list) else ["docker", "podman"]
        return {
            "modes": modes,
            "engines": engines,
            "notes": str(matrix.get("notes") or ""),
        }

    def is_mode_supported(self, component_id: str, mode: str) -> bool:
        """Checks if a target mode (lxc or vm) is supported by the component."""
        matrix = self.get_supported_matrix(component_id)
        modes = [m.lower() for m in matrix.get("modes", [])]
        return mode.lower() in modes

    def is_engine_supported(self, component_id: str, engine: str) -> bool:
        """Checks if a container engine (docker or podman) is supported by component."""
        matrix = self.get_supported_matrix(component_id)
        engines = [e.lower() for e in matrix.get("engines", [])]
        return engine.lower() in engines

    def update_component_matrix_constraint(
        self,
        component_id: str,
        modes: Optional[List[str]] = None,
        engines: Optional[List[str]] = None,
        notes: Optional[str] = None,
    ) -> bool:
        """Updates the supported matrix constraints for a component."""
        self._components_data = self._load_metadata()
        components = self._components_data.setdefault("components", {})
        if component_id not in components:
            raise KeyError(f"Component '{component_id}' not found.")

        current = self.get_supported_matrix(component_id)
        if modes is not None:
            current["modes"] = modes
        if engines is not None:
            current["engines"] = engines
        if notes is not None:
            current["notes"] = notes

        components[component_id]["supported_matrix"] = current
        self.update_component_metadata(component_id, {"supported_matrix": current})
        return True

    def validate_component_configuration(
        self,
        _component_id: str,
        template_content: str,
        _variables: List[Dict[str, Any]],
    ) -> None:
        """Validates a component's template and variables."""
        import re

        try:
            cleaned_yaml = re.sub(r"\{#.*?#\}", "", template_content, flags=re.DOTALL)
            cleaned_yaml = re.sub(r"\{%.*?%\}", "# jinja block", cleaned_yaml)
            cleaned_yaml = re.sub(r"\{\{.*?\}\}", "JINJA_VAR", cleaned_yaml)

            data = yaml.safe_load(cleaned_yaml)

        except yaml.YAMLError as e:
            raise ValueError(
                f"YAML Parsing Failed: The template content is not valid YAML. "
                f"Error: {e}"
            )
        services = data.get("services", {}) if isinstance(data, dict) else {}
        for service_name, service_data in services.items():
            if not isinstance(service_data, dict):
                continue

            # Check if pull_policy is nested inside the build block
            build_data = service_data.get("build")
            if isinstance(build_data, dict) and "pull_policy" in build_data:
                raise ValueError(
                    f"Validation Error: In service '{service_name}', 'pull_policy' "
                    "is nested inside the 'build' block. It must be placed at the "
                    "service level instead."
                )

            container_name = service_data.get("container_name")
            if isinstance(container_name, str) and container_name:
                mandatory_prefix = "njorddeploy-"
                if not container_name.lower().startswith(mandatory_prefix):
                    raise ValueError(
                        f"Naming Violation: The container_name '{container_name}' "
                        f"for service '{service_name}' must begin with the "
                        f"mandatory prefix '{mandatory_prefix}'."
                    )

    def validate_metadata_conflicts(
        self, component_id: str, conflicts_with_list: List[str]
    ) -> None:
        """Validates the 'conflicts_with' list for a component."""
        if component_id in conflicts_with_list:
            raise ValueError(
                f"Self-Conflict Error: Component '{component_id}' cannot "
                "conflict with itself."
            )
        self._components_data = self._load_metadata()
        all_component_ids = set(self._components_data.get("components", {}).keys())
        non_existent_conflicts = [
            cid for cid in conflicts_with_list if cid not in all_component_ids
        ]
        if non_existent_conflicts:
            non_existent_str = ", ".join(non_existent_conflicts)
            raise ValueError(
                "Non-Existent ID Error: The following component ID(s) "
                f"listed in 'Conflicts With' do not exist: "
                f"{non_existent_str}."
            )

    def create_component(self, component_id: str, component_name: str):
        """Creates the folder structure and initial files for a new component."""
        self._components_data = self._load_metadata()
        components = self._components_data.setdefault("components", {})
        if component_id in components:
            raise ValueError(f"Component '{component_id}' already exists.")

        self.writer.create_component_skeleton(
            component_id,
            {
                "name": component_name,
                "group": self.get_njorddeploy_meta().get("default_group", None),
                "description": "",
                "has_ui": False,
                "has_configuration": True,
                "depends_on": [],
                "conflicts_with": [],
                "ui_port_variable": None,
            },
        )

        self._components_data = self._load_metadata()
        self._variables_cache[component_id] = []

    def get_docker_service_name(self, component_id: str) -> str:
        """Gets the primary service name for a component's template."""
        component_details = self.get_component_details(component_id)
        if component_details:
            return component_details.get("docker_service_name", component_id)
        return component_id

    def update_component_metadata(self, component_id: str, update_data: Dict[str, Any]):
        self._components_data = self._load_metadata()
        components = self._components_data.setdefault("components", {})
        if component_id not in components:
            raise KeyError(f"Component '{component_id}' not found.")
        current_comp = components[component_id]
        merged_has_ui = update_data.get("has_ui", current_comp.get("has_ui", False))
        merged_ui_port_var = update_data.get(
            "ui_port_variable", current_comp.get("ui_port_variable")
        )
        if merged_has_ui and (
            merged_ui_port_var is None or not str(merged_ui_port_var).strip()
        ):
            raise ValueError(
                "Validation Error: 'ui_port_variable' is required "
                "when 'has_ui' is enabled."
            )
        new_group_id = update_data.get("group")
        if isinstance(new_group_id, str) and new_group_id:
            njorddeploy_meta = self._components_data.setdefault("_njorddeploy", {})
            group_rules = njorddeploy_meta.setdefault("group_rules", {})
            if new_group_id not in group_rules:
                group_rules[new_group_id] = {
                    "name": new_group_id.replace("_", " ").title(),
                    "is_exclusive": False,
                }
                njorddeploy_meta.setdefault("group_order", []).append(new_group_id)
        if "test_status" in update_data:
            self.writer.update_template_status(
                component_id, str(update_data["test_status"])
            )
            update_data["last_tested"] = datetime.now(timezone.utc).isoformat()

        update_data["last_updated"] = datetime.now(timezone.utc).isoformat()
        components[component_id].update(update_data)
        self._save_metadata()

    def mark_component_tested(self, component_id: str, test_status: str = "stable"):
        self._components_data = self._load_metadata()
        components = self._components_data.setdefault("components", {})
        if component_id not in components:
            raise KeyError(f"Component '{component_id}' not found.")
        now_iso = datetime.now(timezone.utc).isoformat()
        components[component_id]["last_tested"] = now_iso
        components[component_id]["test_status"] = test_status
        self.writer.update_template_status(component_id, test_status)
        self._save_metadata()

    def update_component_group(self, component_id: str, new_group_id: str):
        self._components_data = self._load_metadata()
        components = self._components_data.get("components", {})
        if component_id in components:
            components[component_id]["group"] = new_group_id
            self._save_metadata()
        else:
            raise KeyError(f"Component '{component_id}' not found.")

    def get_njorddeploy_meta(self) -> Dict[str, Any]:
        self._components_data = self._load_metadata()
        return self._components_data.get("_njorddeploy", {})

    def sort_components_by_master_order(self, component_ids: List[str]) -> List[str]:
        master_order = self.get_njorddeploy_meta().get("components_order", [])
        order_map = {comp_id: i for i, comp_id in enumerate(master_order)}
        return sorted(
            component_ids, key=lambda cid: order_map.get(cid, len(master_order))
        )

    def update_group_order(self, new_order: List[str]):
        self._components_data = self._load_metadata()
        njorddeploy_meta = self._components_data.setdefault("_njorddeploy", {})
        njorddeploy_meta["group_order"] = new_order
        self._save_metadata()

    def update_components_order(self, new_order: List[str]):
        self._components_data = self._load_metadata()
        njorddeploy_meta = self._components_data.setdefault("_njorddeploy", {})
        njorddeploy_meta["components_order"] = new_order
        self._save_metadata()

    def delete_group(self, group_id: str):
        all_components = self.get_all_components()
        is_in_use = any(comp.get("group") == group_id for comp in all_components)
        if is_in_use:
            raise ValueError(
                f"Group '{group_id}' is still in use and cannot be deleted."
            )
        self._components_data = self._load_metadata()
        njorddeploy_meta = self._components_data.setdefault("_njorddeploy", {})
        if (
            "group_rules" in njorddeploy_meta
            and group_id in njorddeploy_meta["group_rules"]
        ):
            del njorddeploy_meta["group_rules"][group_id]
        if (
            "group_order" in njorddeploy_meta
            and group_id in njorddeploy_meta["group_order"]
        ):
            njorddeploy_meta["group_order"].remove(group_id)
        self._save_metadata()

    def rename_group(self, group_id: str, new_name: str):
        """Renames the display name of an existing group."""
        self._components_data = self._load_metadata()
        njorddeploy_meta = self._components_data.setdefault("_njorddeploy", {})
        group_rules = njorddeploy_meta.setdefault("group_rules", {})
        if group_id not in group_rules:
            raise ValueError(f"Group '{group_id}' not found.")
        group_rules[group_id]["name"] = new_name
        self._save_metadata()

    def _get_component_config_path(self, component_id: str) -> Path:
        return self.templates_path / component_id / "template-config"

    def update_component_variables(
        self, component_id: str, variables_payload: Dict[str, Any]
    ):
        """Performs a non-destructive update of the variables.json file."""
        original_data = self.reader.get_component_variables_raw(component_id)
        if not isinstance(original_data, dict):
            original_data = {}

        original_data["variables"] = variables_payload.get("variables", [])

        self.writer.save_component_variables_raw(component_id, original_data)
        self._variables_cache[component_id] = original_data["variables"]

    def get_component_template_content(self, component_id: str) -> str:
        return self.reader.get_template_content(component_id)

    def update_component_template_content(self, component_id: str, content: str):
        self.writer.update_template_content(component_id, content)

    def delete_component(self, component_id: str):
        self._components_data = self._load_metadata()
        components = self._components_data.get("components", {})
        if component_id not in components:
            raise KeyError(f"Component '{component_id}' not found.")
        del components[component_id]
        njorddeploy_meta = self._components_data.get("_njorddeploy", {})
        if (
            "components_order" in njorddeploy_meta
            and component_id in njorddeploy_meta["components_order"]
        ):
            njorddeploy_meta["components_order"].remove(component_id)

        self.writer.delete_component_files(component_id)
        self._save_metadata()

    def _get_traefik_labels(
        self,
        component_id: str,
        traefik_host: str,
        fqdn_suffix: str,
        traefik_internal_port: int,
    ) -> List[str]:
        """Generates the standard Traefik labels for a service."""
        return build_traefik_labels(
            component_id, traefik_host, fqdn_suffix, traefik_internal_port
        )

    def _get_traefik_labels_yaml_block(
        self,
        component_id: str,
        traefik_host: str,
        fqdn_suffix: str,
        traefik_internal_port: int,
    ) -> str:
        """Generates the standard Traefik labels as an indented YAML block string."""
        return build_traefik_labels_yaml_block(
            component_id, traefik_host, fqdn_suffix, traefik_internal_port
        )

    def render_component_template(
        self,
        component_id: str,
        context: Dict[str, Any],
    ) -> str:
        """Loads a component's template, injects Traefik labels, and renders it."""
        return _render_component_template(self, component_id, context)

    def generate_deployment_artifacts(
        self,
        selected_components_data: List[Dict[str, Any]],
        global_vars: Dict[str, Any],
        output_path: Path,
    ) -> None:
        """Generates docker-compose.yml, deployment_context.json, and .env files."""
        _generate_deployment_artifacts(
            self, selected_components_data, global_vars, output_path
        )

    def get_component_configs(self, component_id: str) -> Dict[str, str]:
        """Returns all configuration templates for a component."""
        return self.reader.get_component_configs(component_id)

    def save_component_config(
        self, component_id: str, filename: str, content: str
    ) -> bool:
        """Saves a configuration template file and registers in metadata."""
        return self.writer.save_component_config(component_id, filename, content)

    def delete_component_config(self, component_id: str, filename: str) -> bool:
        """Deletes a configuration template file and unregisters from metadata."""
        return self.writer.delete_component_config(component_id, filename)
