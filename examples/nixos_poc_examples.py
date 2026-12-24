# examples/nixos_poc_examples.py
"""Proof of Concept examples for NixOS target rendering in NjordDeploy.

Demonstrates:
1. Stage A (Native): Rendering ``caddy`` into ``services.caddy.*``.
2. Stage B (OCI Fallback): Translating ``vaultwarden`` from its existing
   ``docker-compose.template.yml`` into ``virtualisation.oci-containers``
   with Podman as backend and secret isolation via ``environmentFiles``.
"""

from pathlib import Path
from typing import Tuple

from drivers.nixos_renderer import NixConfigRenderer, NixRenderResult
from managers.component_reader import ComponentReader


def build_poc_examples(
    project_root: Path | None = None,
) -> Tuple[NixRenderResult, NixRenderResult]:
    """Renders both PoC examples against the live NjordDeploy catalog."""
    root = project_root or Path(__file__).resolve().parents[1]
    reader = ComponentReader(
        metadata_path=root / "config" / "components_metadata.json",
        templates_path=root / "component_templates",
    )
    renderer = NixConfigRenderer(component_reader=reader)

    # Example 1: Native NixOS module mapping (Caddy)
    native_result = renderer.render_components(
        component_ids=["caddy"],
        global_vars={
            "CADDY_HTTP_PORT": "80",
            "CADDY_HTTPS_PORT": "443",
            "CADDY_EMAIL": "ops@example.com",
            "CADDY_HOST": "apps.example.com",
        },
    )

    # Example 2: Automatic OCI-containers fallback (Vaultwarden with secret file)
    fallback_result = renderer.render_components(
        component_ids=["vaultwarden"],
        global_vars={
            "VAULTWARDEN_WEB_PORT": "8088",
            "SIGNUPS_ALLOWED": "false",
            "WEB_VAULT_ENABLED": "true",
            "DOTENV": {
                "VAULTWARDEN_ADMIN_TOKEN": "poc-placeholder-argon2-value",
            },
        },
    )
    return native_result, fallback_result


if __name__ == "__main__":  # pragma: no cover
    native_res, oci_res = build_poc_examples()
    print("=== PoC Example 1: Native NixOS Mapping (caddy) ===")
    print(native_res.nix_content)
    print("=== PoC Example 2: OCI-Containers Fallback (vaultwarden) ===")
    print(oci_res.nix_content)
    print("Secret files (pushed via SFTP with 0600 root:root):")
    for sec in oci_res.secret_files:
        print(f"  - {sec.remote_path} (key={sec.key})")
