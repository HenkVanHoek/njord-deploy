"""Unit tests for the Loes.ai Sovereign AI Suite (4 turnkey stacks)."""

import tempfile
from pathlib import Path
from typing import Any, Dict

import yaml

from src.managers.component_manager import ComponentManager
from src.managers.sync_manager import SyncManager

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = PROJECT_ROOT / "component_templates"
METADATA_FILE = PROJECT_ROOT / "config" / "components_metadata.json"


def _make_component_manager() -> ComponentManager:
    return ComponentManager(
        templates_path=str(TEMPLATES_DIR),
        metadata_file_path=str(METADATA_FILE),
    )


def test_loes_four_packages_registered() -> None:
    """All 4 Loes.ai Sovereign AI Suite packages exist with expected components."""
    cm = _make_component_manager()
    packages = cm.get_all_packages()

    expected = {
        "loes-ai-studio": ["open-webui", "litellm", "speaches", "searxng"],
        "loes-team-chat": ["librechat", "litellm"],
        "loes-doc-rag": ["anythingllm", "litellm"],
        "loes-agent-workflows": ["n8n", "litellm"],
    }

    for pkg_id, expected_components in expected.items():
        assert pkg_id in packages, f"Missing package '{pkg_id}'"
        pkg = packages[pkg_id]
        assert pkg["badge"] == "European Sovereign AI"
        assert pkg["network_type"] == "bridge"
        assert pkg["components"] == expected_components


def test_litellm_loes_model_config() -> None:
    """LiteLLM config.yaml routes loes and explicit EU model to HostYourAI."""
    config_path = TEMPLATES_DIR / "litellm" / "template-config" / "config.yaml"
    parsed = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    model_map = {
        entry["model_name"]: entry["litellm_params"] for entry in parsed["model_list"]
    }

    assert "loes" in model_map
    assert model_map["loes"]["model"] == "openai/loes-large-eu-eurollm-22b-2512"
    assert model_map["loes"]["api_base"] == "os.environ/HOSTYOURAI_API_BASE"
    assert model_map["loes"]["api_key"] == "os.environ/HOSTYOURAI_API_KEY"

    assert "loes-large-eu-eurollm-22b-2512" in model_map
    assert (
        model_map["loes-large-eu-eurollm-22b-2512"]["model"]
        == "openai/loes-large-eu-eurollm-22b-2512"
    )
    assert "loes-ai/*" in model_map
    assert "hostyourai/*" in model_map


def test_open_webui_and_searxng_auto_wiring() -> None:
    """Open WebUI auto-wires to SearXNG JSON search when deployed together."""
    cm = _make_component_manager()
    open_webui = cm.get_component_details("open-webui")
    searxng = cm.get_component_details("searxng")
    assert open_webui is not None and searxng is not None

    custom_vars: Dict[str, Any] = {
        "OPEN_WEBUI_PORT": "3000",
        "SEARXNG_WEB_PORT": "8888",
        "SEARXNG_SECRET": "test-searxng-secret-value",
        "LITELLM_WEB_PORT": "4000",
        "LITELLM_MASTER_KEY": "sk-test-master-key",
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = Path(tmp_dir)
        cm.generate_deployment_artifacts([open_webui, searxng], custom_vars, out_path)
        compose = yaml.safe_load(
            (out_path / "docker-compose.yml").read_text(encoding="utf-8")
        )
        searxng_settings = yaml.safe_load(
            (out_path / "data" / "searxng" / "settings.yml").read_text(encoding="utf-8")
        )

    owui_env = compose["services"]["open-webui"]["environment"]
    assert "ENABLE_RAG_WEB_SEARCH=True" in owui_env
    assert "RAG_WEB_SEARCH_ENGINE=searxng" in owui_env
    assert "ENABLE_WEB_SEARCH=True" in owui_env
    assert "WEB_SEARCH_ENGINE=searxng" in owui_env
    assert (
        "SEARXNG_QUERY_URL=http://searxng:8080/search?q=<query>&format=json" in owui_env
    )

    searx_env = compose["services"]["searxng"]["environment"]
    assert "SEARXNG_BASE_URL=http://localhost:8888/" in searx_env

    formats = searxng_settings["search"]["formats"]
    assert "html" in formats and "json" in formats


def test_librechat_litellm_yaml_wiring() -> None:
    """LibreChat conditionally mounts librechat.yaml and passes LITELLM_MASTER_KEY."""
    cm = _make_component_manager()
    librechat = cm.get_component_details("librechat")
    assert librechat is not None
    assert (
        librechat.get("config_templates", {}).get("librechat.yaml")
        == "librechat/librechat.yaml"
    )

    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = Path(tmp_dir)
        cm.generate_deployment_artifacts(
            [librechat],
            {
                "LIBRECHAT_WEB_PORT": "3080",
                "LITELLM_WEB_PORT": "4000",
                "LITELLM_MASTER_KEY": "sk-test-master-key",
            },
            out_path,
        )
        compose = yaml.safe_load(
            (out_path / "docker-compose.yml").read_text(encoding="utf-8")
        )
        lc_yaml = yaml.safe_load(
            (out_path / "data" / "librechat" / "librechat.yaml").read_text(
                encoding="utf-8"
            )
        )

    lc_svc = compose["services"]["librechat"]
    assert "LITELLM_MASTER_KEY=sk-test-master-key" in lc_svc["environment"]
    assert "CONFIG_PATH=/app/librechat.yaml" in lc_svc["environment"]
    assert any(
        vol.endswith("/librechat/librechat.yaml:/app/librechat.yaml:ro")
        for vol in lc_svc["volumes"]
    )

    custom_endpoints = lc_yaml["endpoints"]["custom"]
    primary_endpoint, *_ = custom_endpoints
    assert primary_endpoint["name"] == "Loes.ai (LiteLLM)"
    assert primary_endpoint["baseURL"] == "http://litellm:4000/v1"
    assert primary_endpoint["apiKey"] == "${LITELLM_MASTER_KEY}"
    assert "loes" in primary_endpoint["models"]["default"]
    assert "loes-large-eu-eurollm-22b-2512" in primary_endpoint["models"]["default"]


def test_anythingllm_metadata_and_litellm_wiring() -> None:
    """AnythingLLM adheres to metadata contracts and auto-wires to LiteLLM."""
    cm = _make_component_manager()
    details = cm.get_component_details("anythingllm")
    assert details is not None
    assert details["name"] == "AnythingLLM"
    assert details["docker_service_name"] == "anythingllm"
    assert details["image_name"] == "mintplexlabs/anythingllm"
    assert details["has_ui"] is True
    assert details["ui_port_variable"] == "ANYTHINGLLM_WEB_PORT"
    assert details["has_traefik_support"] is True
    assert details["traefik_internal_port"] == 3001

    tpl = cm.get_component_template_content("anythingllm")
    variables = cm.reader.get_component_variables("anythingllm")
    cm.validate_component_configuration("anythingllm", tpl, variables)

    sync_mgr = SyncManager(METADATA_FILE, TEMPLATES_DIR)
    assert sync_mgr.validate_metadata_header("anythingllm")

    # 1. With LiteLLM auto-wiring
    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = Path(tmp_dir)
        cm.generate_deployment_artifacts(
            [details],
            {
                "ANYTHINGLLM_WEB_PORT": "3001",
                "ANYTHINGLLM_JWT_SECRET": "test-jwt-secret-123456",
                "LITELLM_WEB_PORT": "4000",
                "LITELLM_MASTER_KEY": "sk-test-master-key",
            },
            out_path,
        )
        compose = yaml.safe_load(
            (out_path / "docker-compose.yml").read_text(encoding="utf-8")
        )

    svc = compose["services"]["anythingllm"]
    assert svc["container_name"] == "njorddeploy-anythingllm"
    assert "3001:3001" in svc["ports"]
    assert "cap_add" not in svc
    env = svc["environment"]
    assert "EMBEDDING_ENGINE=native" in env
    assert "LLM_PROVIDER=generic-openai" in env
    assert "GENERIC_OPEN_AI_BASE_PATH=http://litellm:4000/v1" in env
    assert "GENERIC_OPEN_AI_API_KEY=sk-test-master-key" in env
    assert "GENERIC_OPEN_AI_MODEL_PREF=loes" in env

    # 2. Standalone without LiteLLM
    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = Path(tmp_dir)
        cm.generate_deployment_artifacts(
            [details],
            {
                "ANYTHINGLLM_WEB_PORT": "3001",
                "ANYTHINGLLM_JWT_SECRET": "test-jwt-secret-123456",
            },
            out_path,
        )
        standalone_compose = yaml.safe_load(
            (out_path / "docker-compose.yml").read_text(encoding="utf-8")
        )

    standalone_env = standalone_compose["services"]["anythingllm"]["environment"]
    assert not any(item.startswith("LLM_PROVIDER=") for item in standalone_env)
