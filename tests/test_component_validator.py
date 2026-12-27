# tests/test_component_validator.py
"""Unit tests for the centralized NjordDeploy component schema and validator."""

from __future__ import annotations

from pathlib import Path

from utils.component_validator import (
    check_sovereignty_and_exclusions,
    check_ssti_patterns,
    load_component_schema,
    render_and_validate_engines,
    strip_jinja_delimiters,
    validate_component_bundle,
    validate_compose_structure,
    validate_config_template_names,
    validate_metadata_schema,
    validate_template_headers,
    validate_variables_schema,
)

VALID_TEMPLATE = (
    '# status: "beta"\n'
    '# last_tested_version: "1.0.0"\n'
    '# platform_notes: "Docker and Podman"\n'
    '# breaking_changes: "None"\n'
    "services:\n"
    "  demo:\n"
    "    image: {{ image_name }}:{{ component_version }}\n"
    "    container_name: njorddeploy-demo\n"
    "{%- if CONTAINER_ENGINE == 'podman' %}\n"
    "    ports:\n"
    '      - "{{ DEMO_PORT }}:8080"\n'
    "{%- else %}\n"
    "    ports:\n"
    '      - "{{ DEMO_PORT }}:8080"\n'
    "{%- endif %}\n"
    "    volumes:\n"
    '      - "{{ CONFIG_BASE_PATH }}/demo/data:/data"\n'
    "    networks:\n"
    "      - njorddeploy_net\n"
    "networks:\n"
    "  njorddeploy_net:\n"
    "    external: true\n"
)

VALID_META = {
    "name": "Demo Service",
    "group": "utilities",
    "description": "A clean sovereign test component.",
    "image_name": "ghcr.io/example/demo",
    "component_version": "1.0.0",
    "has_configuration": True,
    "has_ui": True,
    "ui_port_variable": "DEMO_PORT",
    "protocol": "http",
    "requires_root": False,
    "podman_mode": "rootless",
    "supported_matrix": {
        "modes": ["lxc", "vm"],
        "engines": ["docker", "podman"],
        "notes": "",
    },
    "first_run_info": {"auth_type": "wizard"},
}

VALID_VARS = [
    {
        "id": "DEMO_PORT",
        "label": "Demo Port",
        "description": "External web port.",
        "type": "port",
        "default": "8085",
    }
]


def test_load_component_schema() -> None:
    schema = load_component_schema()
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert "component_metadata" in schema["$defs"]
    assert "variable" in schema["$defs"]


def test_strip_jinja_delimiters_handles_unclosed() -> None:
    assert strip_jinja_delimiters("a {{ VAR }} b", "{{", "}}", "X") == "a X b"
    assert strip_jinja_delimiters("a {{ unclosed", "{{", "}}", "X") == "a {{ unclosed"


def test_check_ssti_patterns() -> None:
    assert check_ssti_patterns(VALID_TEMPLATE) == []
    bad = check_ssti_patterns("{{ ''.__class__.__mro__ }}")
    assert len(bad) == 2


def test_validate_template_headers() -> None:
    assert validate_template_headers("\n" + VALID_TEMPLATE) == []
    assert validate_template_headers("# status: beta\n") != []
    missing = validate_template_headers("services:\n  a:\n    image: alpine\n")
    assert len(missing) == 1
    assert "status:" in missing[0]


def test_validate_compose_structure_cases() -> None:
    errs, warns, parsed = validate_compose_structure(VALID_TEMPLATE)
    assert errs == []
    assert warns == []
    assert "demo" in parsed["services"]

    # Invalid YAML
    errs, _, _ = validate_compose_structure(": broken: : yaml")
    assert any("YAML Parsing Failed" in e for e in errs)

    # Non-mapping YAML
    errs, _, _ = validate_compose_structure("- item1\n- item2\n")
    assert any("YAML mapping" in e for e in errs)

    # Deprecated version + missing services
    errs, warns, _ = validate_compose_structure('version: "3.8"\n')
    assert any("services" in e for e in errs)
    assert any("version" in w for w in warns)

    # Non-dict service, nested pull_policy, bad container_name, missing network
    bad_compose = (
        "services:\n"
        "  empty_svc: null\n"
        "  bad_svc:\n"
        "    container_name: wrong-prefix\n"
        "    build:\n"
        "      context: .\n"
        "      pull_policy: always\n"
    )
    errs, warns, _ = validate_compose_structure(bad_compose)
    assert any("nested inside the 'build' block" in e for e in errs)
    assert any("Naming Violation" in e for e in errs)
    assert any("njorddeploy_net" in w for w in warns)


def test_validate_metadata_schema_cases() -> None:
    assert (
        validate_metadata_schema("demo-app", VALID_META, known_component_ids={"other"})
        == []
    )

    # Non-dict metadata + bad ID
    errs = validate_metadata_schema("Bad_ID!", "not-a-dict")  # type: ignore[arg-type]
    assert len(errs) == 2

    # Missing required fields & invalid values
    bad_meta = {
        "name": "   ",
        "group": "",
        "has_configuration": "yes",
        "has_ui": True,
        "protocol": "ftp",
        "podman_mode": "privileged",
        "supported_matrix": "invalid",
        "first_run_info": {"auth_type": "magic"},
        "conflicts_with": ["demo", "ghost-app"],
    }
    errs = validate_metadata_schema("demo", bad_meta, known_component_ids={"demo"})
    assert any("description" in e for e in errs)
    assert any("'name'" in e for e in errs)
    assert any("'group'" in e for e in errs)
    assert any("has_configuration" in e for e in errs)
    assert any("ui_port_variable" in e for e in errs)
    assert any("Invalid protocol" in e for e in errs)
    assert any("Invalid podman_mode" in e for e in errs)
    assert any("supported_matrix" in e for e in errs)
    assert any("auth_type" in e for e in errs)
    assert any("Self-Conflict" in e for e in errs)
    assert any("ghost-app" in e for e in errs)

    # Bad matrix subfields & conflicts without known_component_ids
    bad_matrix_meta = dict(
        VALID_META,
        supported_matrix={"engines": ["rkt"], "modes": ["baremetal"]},
        conflicts_with=["other-app"],
    )
    errs = validate_metadata_schema("demo", bad_matrix_meta)
    assert any("engines" in e for e in errs)
    assert any("modes" in e for e in errs)


def test_validate_variables_schema_cases() -> None:
    assert (
        validate_variables_schema(
            VALID_VARS
            + [
                {
                    "id": "LOG_LEVEL",
                    "type": "select",
                    "options": ["info", "debug"],
                    "description": "Log verbosity",
                }
            ]
        )
        == []
    )
    assert validate_variables_schema("not-a-list")  # type: ignore[arg-type]

    bad_vars = [
        "not-a-dict",
        {"id": "123BAD", "type": "port"},
        {"id": "DUP_VAR", "type": "text"},
        {"id": "DUP_VAR", "type": "number"},
        {"id": "MODE_SEL", "type": "select", "options": []},
    ]
    errs = validate_variables_schema(bad_vars)  # type: ignore[arg-type]
    assert len(errs) == 5


def test_validate_config_template_names() -> None:
    assert validate_config_template_names({"config.yaml": "key: val"}) == []
    errs = validate_config_template_names(
        {
            "../escape.conf": "bad",
            "sub/file.conf": "bad",
            "ok.txt": 123,  # type: ignore[dict-item]
        }
    )
    assert len(errs) == 3


def test_check_sovereignty_and_exclusions(tmp_path: Path) -> None:
    failed_doc = tmp_path / "FAILED_COMPONENTS.md"
    failed_doc.write_text(
        "# Failed\n\n## Hardware-Dependent & Specialized Services\n\n"
        "### `zigbee2mqtt`\n*   **Constraint**: USB dongle required.\n",
        encoding="utf-8",
    )

    blockers, warns = check_sovereignty_and_exclusions(
        "papermark", "url: https://my.upstash.io/pipeline", failed_doc_path=failed_doc
    )
    assert len(blockers) == 2
    assert warns == []

    blockers2, warns2 = check_sovereignty_and_exclusions(
        "zigbee2mqtt", VALID_TEMPLATE, failed_doc_path=failed_doc
    )
    assert blockers2 == []
    assert len(warns2) == 1
    assert "USB dongle" in warns2[0]


def test_render_and_validate_engines_cases() -> None:
    vars_with_blanks = [
        {"id": "PORT_NO_DEF", "type": "port", "default": ""},
        {"id": "TEXT_NO_DEF", "type": "text"},
        {"type": "text"},
        "ignored-non-dict",
    ]
    docker_only_meta = dict(
        VALID_META, supported_matrix={"modes": ["vm"], "engines": ["docker"]}
    )
    res = render_and_validate_engines(
        "demo",
        docker_only_meta,
        VALID_TEMPLATE,
        vars_with_blanks,  # type: ignore[arg-type]
    )
    assert res["docker"]["ok"] is True
    assert res["docker"]["supported"] is True
    assert res["docker"]["services"] == ["demo"]
    assert res["podman"]["supported"] is False
    assert res["podman"]["ok"] is True

    # Non-services rendered output
    res_no_svc = render_and_validate_engines("demo", VALID_META, "foo: bar\n", [])
    assert res_no_svc["docker"]["ok"] is False

    # Jinja syntax error
    res_err = render_and_validate_engines("demo", VALID_META, "{% if broken", [])
    assert res_err["docker"]["ok"] is False


def test_validate_component_bundle_end_to_end(tmp_path: Path) -> None:
    failed_doc = tmp_path / "FAILED_COMPONENTS.md"
    failed_doc.write_text("# Empty\n", encoding="utf-8")

    ok = validate_component_bundle(
        "demo-app",
        VALID_META,
        VALID_TEMPLATE,
        VALID_VARS,
        config_templates={"starter.yml": "enabled: true\n"},
        known_component_ids={"grafana"},
        failed_doc_path=failed_doc,
    )
    assert ok["valid"] is True
    assert ok["render_results"]["docker"]["ok"] is True
    assert ok["render_results"]["podman"]["ok"] is True

    ok_no_hdr = validate_component_bundle(
        "demo-app",
        VALID_META,
        (
            "services:\n  demo:\n    image: alpine:latest\n"
            "    container_name: njorddeploy-demo\n"
        ),
        VALID_VARS,
        require_headers=False,
        failed_doc_path=failed_doc,
    )
    assert ok_no_hdr["valid"] is True

    # Empty template
    empty = validate_component_bundle(
        "demo-app", VALID_META, "   ", VALID_VARS, failed_doc_path=failed_doc
    )
    assert empty["valid"] is False
    assert empty["render_results"] == {}

    # SSTI skips rendering
    ssti = validate_component_bundle(
        "demo-app",
        VALID_META,
        VALID_TEMPLATE + "\n# {{ ''.__class__ }}\n",
        VALID_VARS,
        failed_doc_path=failed_doc,
    )
    assert ssti["valid"] is False
    assert ssti["render_results"] == {}
