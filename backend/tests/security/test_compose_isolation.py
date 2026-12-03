"""Isolation rules of the Compose stack (ARCHITECTURE.md §3.3, DEPLOYMENT.md §5-§6, INV-3).

Static checks on infra/compose/docker-compose.yml and .env.example: no Docker daemon needed.
Each rule is a function returning the list of violations. It is applied to the real files, and
to a crafted counter-example to show that it detects what it claims to (a rule that never fires
would otherwise pass silently, e.g. for `public-api`, which joins the stack in a later epic).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
COMPOSE_DIR = REPO_ROOT / "infra" / "compose"
COMPOSE_FILE = COMPOSE_DIR / "docker-compose.yml"
COMPOSE_PROD_FILE = COMPOSE_DIR / "docker-compose.prod.yml"
DOCKER = shutil.which("docker")
ENV_EXAMPLE = COMPOSE_DIR / ".env.example"

# Parsed YAML is untyped by nature; values are checked explicitly where they are used.
Compose = dict[str, Any]

# Services that create the accounts and therefore receive their secrets (database roles,
# MinIO service accounts); they never receive the matching *_URL or *_FILE variables.
PROVISIONERS = frozenset({"postgres", "minio-init"})
# Networks allowed to reach outside, and their only members.
NON_INTERNAL_NETWORKS = {
    "ingress": frozenset({"proxy"}),  # host ports (DEPLOYMENT.md §5)
    "egress": frozenset({"freshclam"}),  # signature updates (DEP-05)
}
PORT_PUBLISHERS = frozenset({"proxy"})
# Public zone: no private variable, secret or network (INV-3, ADR 0003).
PUBLIC_ZONE_SERVICES = frozenset({"public-api", "portal"})
PRIVATE_PREFIXES = (
    "PRIVATE_",
    "S3_PRIVATE_",
    "OPENBAO_",
    "KEY_",
    "LOCAL_MASTER_KEY",
    "MIGRATION_",
    "PUBLIC_DATABASE_WRITER_",
    "S3_PUBLIC_WRITER_",
    "ACTION_TOKEN_",
    "KEYCLOAK_ADMIN_",
)
PRIVATE_NETWORKS = frozenset({"private", "private-internal"})
FORBIDDEN_CAPABILITIES = frozenset({"ALL", "SYS_ADMIN", "NET_ADMIN", "SYS_PTRACE", "SYS_MODULE"})

_ONLY_MARKER = re.compile(r"\[UNIQUEMENT\s+([A-Za-z0-9_-]+)")
_VARIABLE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")
_SECRET_PATH = re.compile(r"^/run/secrets/([A-Za-z0-9_-]+)$")
_DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")


# --- Loading -------------------------------------------------------------------------------


def load_compose(path: Path = COMPOSE_FILE) -> Compose:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def env_example_variables(text: str) -> dict[str, str]:
    """Every variable of .env.example with its example value."""
    variables: dict[str, str] = {}
    for line in text.splitlines():
        match = _VARIABLE.match(line.strip())
        if match:
            variables[match.group(1)] = match.group(2)
    return variables


def only_markers(text: str) -> dict[str, str]:
    """Variables marked [UNIQUEMENT <service>] in .env.example, mapped to that service.

    A marker applies to the variables that directly follow its comment block, up to the next
    comment after a variable or the next blank line.
    """
    owners: dict[str, str] = {}
    owner: str | None = None
    seen_variable = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            owner, seen_variable = None, False
        elif line.startswith("#"):
            match = _ONLY_MARKER.search(line)
            if match:
                owner, seen_variable = match.group(1), False
            elif seen_variable:
                owner, seen_variable = None, False
        elif (variable := _VARIABLE.match(line)) and owner is not None:
            owners[variable.group(1)] = owner
            seen_variable = True
    return owners


def _services(compose: Compose) -> dict[str, Compose]:
    services = compose.get("services") or {}
    assert isinstance(services, dict)
    return services


def _environment_keys(service: Compose) -> set[str]:
    environment = service.get("environment") or {}
    if isinstance(environment, list):
        return {str(item).split("=", 1)[0] for item in environment}
    return set(environment)


def _secret_names(service: Compose) -> set[str]:
    names: set[str] = set()
    for secret in service.get("secrets") or []:
        names.add(secret if isinstance(secret, str) else secret["source"])
    return names


def _network_names(service: Compose) -> set[str]:
    networks = service.get("networks") or []
    return set(networks)


def _secret_of(value: str) -> str | None:
    match = _SECRET_PATH.match(value.strip())
    return match.group(1) if match else None


# --- Rules ---------------------------------------------------------------------------------


def only_marker_violations(compose: Compose, env_text: str) -> list[str]:
    """[UNIQUEMENT x] variables, and the secrets they point to, reach service x only."""
    values = env_example_variables(env_text)
    violations = []
    for variable, owner in only_markers(env_text).items():
        secret = _secret_of(values.get(variable, ""))
        for name, service in _services(compose).items():
            if name == owner:
                continue
            if variable in _environment_keys(service):
                violations.append(f"{name}: variable {variable} réservée à {owner}")
            if secret and secret in _secret_names(service) and name not in PROVISIONERS:
                violations.append(f"{name}: secret {secret} réservé à {owner}")
    return violations


def public_zone_violations(compose: Compose, env_text: str) -> list[str]:
    """public-api and portal receive no private variable, secret or network (INV-3)."""
    values = env_example_variables(env_text)
    private_secrets = {
        secret
        for variable, value in values.items()
        if variable.startswith(PRIVATE_PREFIXES) and (secret := _secret_of(value))
    }
    violations = []
    for name, service in _services(compose).items():
        if name not in PUBLIC_ZONE_SERVICES:
            continue
        for variable in sorted(_environment_keys(service)):
            if variable.startswith(PRIVATE_PREFIXES):
                violations.append(f"{name}: variable privée {variable}")
        for secret in sorted(_secret_names(service) & private_secrets):
            violations.append(f"{name}: secret privé {secret}")
        for network in sorted(_network_names(service) & PRIVATE_NETWORKS):
            violations.append(f"{name}: réseau privé {network}")
    return violations


def explicit_environment_violations(compose: Compose) -> list[str]:
    """No env_file: each service lists the variables it receives (ARCHITECTURE.md §3.3)."""
    return [
        f"{name}: env_file" for name, service in _services(compose).items() if "env_file" in service
    ]


def port_violations(compose: Compose) -> list[str]:
    """Only the proxy publishes ports on the host (DEPLOYMENT.md §5)."""
    return [
        f"{name}: ports publiés"
        for name, service in _services(compose).items()
        if service.get("ports") and name not in PORT_PUBLISHERS
    ]


def image_pinning_violations(compose: Compose) -> list[str]:
    """Every image is pinned by digest or built from this repository."""
    services = _services(compose)
    built = {service.get("image") for service in services.values() if "build" in service}
    violations = []
    for name, service in services.items():
        if "build" in service:
            context = (COMPOSE_DIR / str(service["build"].get("context", "."))).resolve()
            if not context.is_relative_to(REPO_ROOT):
                violations.append(f"{name}: contexte de construction hors du dépôt")
            continue
        image = str(service.get("image", ""))
        if image not in built and not _DIGEST.search(image):
            violations.append(f"{name}: image non épinglée par empreinte ({image})")
    return violations


def dockerfile_pinning_violations(dockerfile_text: str) -> list[str]:
    """Every base image of a Dockerfile is pinned by digest (directly or via an ARG default)."""
    defaults: dict[str, str] = {}
    stages: set[str] = set()
    violations = []
    for raw in dockerfile_text.splitlines():
        words = raw.strip().split()
        if len(words) >= 2 and words[0].upper() == "ARG" and "=" in words[1]:
            key, value = words[1].split("=", 1)
            defaults[key] = value
        elif len(words) >= 2 and words[0].upper() == "FROM":
            reference = words[1]
            if reference.startswith("${") and reference.endswith("}"):
                reference = defaults.get(reference[2:-1], reference)
            if reference not in stages and reference != "scratch" and not _DIGEST.search(reference):
                violations.append(f"FROM non épinglé : {words[1]}")
            if len(words) >= 4 and words[2].upper() == "AS":
                stages.add(words[3])
    return violations


def hardening_violations(compose: Compose) -> list[str]:
    """cap_drop: [ALL], no-new-privileges, no privileged mode, no host access."""
    violations = []
    for name, service in _services(compose).items():
        if service.get("cap_drop") != ["ALL"]:
            violations.append(f"{name}: cap_drop doit valoir [ALL]")
        if "no-new-privileges:true" not in (service.get("security_opt") or []):
            violations.append(f"{name}: no-new-privileges absent")
        for capability in FORBIDDEN_CAPABILITIES & set(service.get("cap_add") or []):
            violations.append(f"{name}: capacité interdite {capability}")
        if service.get("privileged"):
            violations.append(f"{name}: privileged")
        for key in ("network_mode", "pid", "ipc"):
            if str(service.get(key, "")).startswith("host"):
                violations.append(f"{name}: {key}=host")
        for volume in service.get("volumes") or []:
            if "docker.sock" in str(volume):
                violations.append(f"{name}: socket Docker monté")
    return violations


def network_violations(compose: Compose) -> list[str]:
    """Every network is internal except ingress (proxy) and egress (freshclam) (DEP-05)."""
    networks = compose.get("networks") or {}
    violations = []
    for network, definition in networks.items():
        internal = bool((definition or {}).get("internal"))
        if network not in NON_INTERNAL_NETWORKS and not internal:
            violations.append(f"réseau {network} : internal: true manquant")
    for name, service in _services(compose).items():
        attached = _network_names(service)
        if not attached:
            # The implicit default network is not internal: it would give Internet access.
            violations.append(f"{name}: aucun réseau déclaré (réseau par défaut avec sortie)")
        for network, members in NON_INTERNAL_NETWORKS.items():
            if network in attached and name not in members:
                violations.append(f"{name}: rattaché au réseau avec sortie {network}")
    return violations


# --- Tests on the real files ---------------------------------------------------------------


@pytest.fixture(scope="module")
def compose() -> Compose:
    return load_compose()


@pytest.fixture(scope="module")
def env_text() -> str:
    return ENV_EXAMPLE.read_text(encoding="utf-8")


def test_only_markers_are_found(env_text: str) -> None:
    owners = only_markers(env_text)
    assert owners["PUBLIC_DATABASE_WRITER_URL"] == "worker-publisher"
    assert owners["PUBLIC_DATABASE_READER_PASSWORD_FILE"] == "public-api"
    assert owners["MIGRATION_DATABASE_URL"] == "migrate"
    assert owners["S3_ORPHAN_SWEEPER_SECRET_KEY_FILE"] == "worker-default"
    assert "PRIVATE_DATABASE_URL" not in owners
    assert "S3_ENDPOINT" not in owners


def test_only_variables_reach_their_service(compose: Compose, env_text: str) -> None:
    assert only_marker_violations(compose, env_text) == []


def test_public_zone_has_nothing_private(compose: Compose, env_text: str) -> None:
    assert public_zone_violations(compose, env_text) == []


def test_environment_is_explicit(compose: Compose) -> None:
    assert explicit_environment_violations(compose) == []


def test_only_proxy_publishes_ports(compose: Compose) -> None:
    assert port_violations(compose) == []
    assert _services(compose)["proxy"].get("ports")


def test_images_are_pinned(compose: Compose) -> None:
    assert image_pinning_violations(compose) == []


@pytest.mark.parametrize(
    "dockerfile",
    sorted(
        [
            *(REPO_ROOT / "infra").glob("**/Dockerfile*"),
            *(REPO_ROOT / "backend").glob("Dockerfile*"),
            *(REPO_ROOT / "frontend" / "apps").glob("*/Dockerfile*"),
        ]
    ),
    ids=lambda p: str(p.relative_to(REPO_ROOT)),
)
def test_dockerfile_base_images_are_pinned(dockerfile: Path) -> None:
    assert dockerfile_pinning_violations(dockerfile.read_text(encoding="utf-8")) == []


def test_services_are_hardened(compose: Compose) -> None:
    assert hardening_violations(compose) == []


def test_networks_have_no_egress_except_allowed(compose: Compose) -> None:
    assert network_violations(compose) == []


# --- Staging / production override (docker-compose.prod.yml) ------------------------------

# smtp-relay: local inbox standing for the operator's mail relay (ADR 0019).
DEVELOPMENT_ONLY_SERVICES = frozenset({"keycloak-dev-users", "openbao-init", "smtp-relay"})


@pytest.fixture(scope="module")
def prod_compose() -> Compose:
    """Base file merged with the production override, as Compose itself resolves it."""
    if DOCKER is None:
        pytest.skip("the Docker CLI is required to merge the Compose files")
    result = subprocess.run(
        [
            *(DOCKER, "compose", "--env-file", str(ENV_EXAMPLE)),
            *("-f", str(COMPOSE_FILE), "-f", str(COMPOSE_PROD_FILE)),
            *("config", "--format", "json"),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        cwd=COMPOSE_DIR,
        env={**os.environ, "KIMOKO_ACME_EMAIL": "ops@example.org"},
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert isinstance(data, dict)
    return data


def test_prod_excludes_development_only_services(prod_compose: Compose) -> None:
    assert DEVELOPMENT_ONLY_SERVICES.isdisjoint(_services(prod_compose))


def test_prod_proxy_serves_no_development_site(prod_compose: Compose) -> None:
    """The dev sites directory (mail inbox, ADR 0019) is not mounted outside development."""
    volumes = _services(prod_compose)["proxy"].get("volumes") or []
    targets = [volume["target"] for volume in volumes]
    assert "/etc/caddy/Caddyfile" in targets
    assert not any(target.startswith("/etc/caddy/dev") for target in targets)


def test_prod_runs_no_development_mode(prod_compose: Compose) -> None:
    services = _services(prod_compose)
    assert "-dev" not in " ".join(services["openbao"].get("command") or [])
    assert services["keycloak"]["command"][:2] == ["start", "--optimized"]
    assert "CADDY_TLS_OPTION" in services["proxy"]["environment"]


def test_prod_secrets_come_from_host_directory(prod_compose: Compose) -> None:
    secrets = prod_compose.get("secrets") or {}
    assert secrets
    for name, definition in secrets.items():
        assert definition["file"] == f"/etc/kimoko/secrets/{name}", name


def test_prod_keeps_isolation_rules(prod_compose: Compose, env_text: str) -> None:
    assert only_marker_violations(prod_compose, env_text) == []
    assert public_zone_violations(prod_compose, env_text) == []
    assert explicit_environment_violations(prod_compose) == []
    assert port_violations(prod_compose) == []
    assert image_pinning_violations(prod_compose) == []
    assert hardening_violations(prod_compose) == []
    assert network_violations(prod_compose) == []


# --- Counter-examples: each rule detects what it claims to ---------------------------------

_ENV = """\
# [UNIQUEMENT worker-publisher] writer
PUBLIC_DATABASE_WRITER_URL=postgresql://publisher_writer@postgres/kimoko_public
PUBLIC_DATABASE_WRITER_PASSWORD_FILE=/run/secrets/public_database_writer_password
# api, workers
PRIVATE_DATABASE_URL=postgresql://app_rw@postgres/kimoko_private
PRIVATE_DATABASE_PASSWORD_FILE=/run/secrets/private_database_password
"""

_HARDENED = {"cap_drop": ["ALL"], "security_opt": ["no-new-privileges:true"]}


def test_only_rule_detects_leak() -> None:
    compose = {
        "services": {
            "api": {"environment": {"PUBLIC_DATABASE_WRITER_URL": "x"}},
            "worker-publisher": {"environment": {"PUBLIC_DATABASE_WRITER_URL": "x"}},
            "postgres": {"secrets": ["public_database_writer_password"]},
            "worker-default": {"secrets": ["public_database_writer_password"]},
        }
    }
    assert only_marker_violations(compose, _ENV) == [
        "api: variable PUBLIC_DATABASE_WRITER_URL réservée à worker-publisher",
        "worker-default: secret public_database_writer_password réservé à worker-publisher",
    ]


def test_only_marker_stops_after_its_block() -> None:
    owners = only_markers(_ENV)
    assert set(owners) == {"PUBLIC_DATABASE_WRITER_URL", "PUBLIC_DATABASE_WRITER_PASSWORD_FILE"}


def test_public_zone_rule_detects_private_access() -> None:
    compose = {
        "services": {
            "public-api": {
                "environment": ["PRIVATE_DATABASE_URL=x", "S3_ENDPOINT=x"],
                "secrets": ["private_database_password"],
                "networks": ["edge", "public", "private"],
            }
        }
    }
    assert public_zone_violations(compose, _ENV) == [
        "public-api: variable privée PRIVATE_DATABASE_URL",
        "public-api: secret privé private_database_password",
        "public-api: réseau privé private",
    ]


def test_port_rule_detects_other_publisher() -> None:
    compose = {"services": {"proxy": {"ports": ["443:443"]}, "minio": {"ports": ["9000:9000"]}}}
    assert port_violations(compose) == ["minio: ports publiés"]


def test_image_rule_detects_tag_only() -> None:
    compose = {
        "services": {
            "built": {"build": {"context": "../minio"}, "image": "kimoko-minio:1"},
            "reuse": {"image": "kimoko-minio:1"},
            "pinned": {"image": "caddy:2@sha256:" + "a" * 64},
            "tagged": {"image": "postgres:16"},
        }
    }
    assert image_pinning_violations(compose) == [
        "tagged: image non épinglée par empreinte (postgres:16)"
    ]


def test_dockerfile_rule_detects_tag_only() -> None:
    text = "ARG BASE=debian:bookworm\nFROM golang:1.24@sha256:" + "b" * 64 + " AS build\n"
    text += "FROM build\nFROM ${BASE}\n"
    assert dockerfile_pinning_violations(text) == ["FROM non épinglé : ${BASE}"]


def test_hardening_rule_detects_weak_service() -> None:
    compose = {
        "services": {
            "ok": dict(_HARDENED),
            "weak": {
                "cap_drop": ["NET_RAW"],
                "cap_add": ["SYS_ADMIN"],
                "privileged": True,
                "volumes": ["/var/run/docker.sock:/var/run/docker.sock"],
            },
        }
    }
    assert hardening_violations(compose) == [
        "weak: cap_drop doit valoir [ALL]",
        "weak: no-new-privileges absent",
        "weak: capacité interdite SYS_ADMIN",
        "weak: privileged",
        "weak: socket Docker monté",
    ]


def test_network_rule_detects_egress() -> None:
    compose = {
        "networks": {"ingress": {}, "edge": {}, "private": {"internal": True}},
        "services": {
            "proxy": {"networks": ["ingress", "edge"]},
            "keycloak": {"networks": ["ingress", "private"]},
            "orphan": {},
        },
    }
    assert network_violations(compose) == [
        "réseau edge : internal: true manquant",
        "keycloak: rattaché au réseau avec sortie ingress",
        "orphan: aucun réseau déclaré (réseau par défaut avec sortie)",
    ]


# --- Backend services receive exactly their configuration class (least privilege) ----------


@pytest.mark.parametrize(
    ("service", "process"), [("api", "api"), ("public-api", "public-api"), ("migrate", "migrate")]
)
def test_backend_service_receives_exactly_its_settings(compose: Compose, service, process):
    from kimoko.core.config import PROCESS_SETTINGS, environment_variables

    expected = environment_variables(PROCESS_SETTINGS[process])
    received = _environment_keys(_services(compose)[service])
    # OTEL export is optional for the one-shot migration and absent from its service.
    assert received - expected == set()
    assert expected - received <= {"OTEL_EXPORTER_OTLP_ENDPOINT"}
