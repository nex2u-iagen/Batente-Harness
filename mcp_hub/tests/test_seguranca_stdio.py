# TRACE: 008-alta-coesao-baixo-acoplamento | Testes da T133 + item 18 (preset-only): MCP STDIO restrito a presets aprovados. | sha256:13f8366d
"""Testes da T133 + item 18 (preset-only): MCP STDIO restrito a presets aprovados.

Cobre: allowlist única ``validar_comando_stdio`` (usada pelos dois bridges e
pelos clones legados, inclusive contra código embutido em intérpretes),
isolamento de ambiente ``env_mcp_isolado`` (nenhum segredo no subprocesso),
``McpForm`` preset-only (comando livre recusado) e bloqueio no preview
antes de qualquer spawn.
"""

import json
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from mcp_hub.forms import McpForm
from mcp_hub.models import McpPreset
from permissoes.mcp_stdio import (
    ComandoMcpBloqueado,
    env_mcp_isolado,
    validar_comando_stdio,
)
from permissoes.models import SecurityEvent


@pytest.mark.parametrize(
    "command",
    ["npx", "uvx", "uv", "node", "deno", "python", "python3", "/home/eliezer/.venv/bin/python"],
)
def test_validar_comando_stdio_permite_allowlist(command):
    validar_comando_stdio(command, ["--yes", "meu-servidor"])


@pytest.mark.parametrize("command", ["bash", "sh", "curl", "rm", "/bin/bash", "npm"])
def test_validar_comando_stdio_bloqueia_fora_da_allowlist(db, command):
    with pytest.raises(ComandoMcpBloqueado):
        validar_comando_stdio(command, [])
    assert SecurityEvent.objects.filter(
        event_type="comando_negado", action__icontains=command
    ).exists()


@pytest.mark.parametrize(
    "command",
    ["", "   ", None, 42, "npx --yes servidor", "np\x00x", "../npx", "dir/../python"],
)
def test_validar_comando_stdio_bloqueia_comando_invalido(db, command):
    with pytest.raises(ComandoMcpBloqueado):
        validar_comando_stdio(command, [])


@pytest.mark.parametrize(
    "args",
    ["npx servidor", [1, 2], ["ok", "ma\x00u"], {"a": 1}, 7],
)
def test_validar_comando_stdio_bloqueia_args_invalidos(db, args):
    with pytest.raises(ComandoMcpBloqueado):
        validar_comando_stdio("npx", args)


def test_validar_comando_stdio_args_none_e_tupla_ok():
    validar_comando_stdio("npx", None)
    validar_comando_stdio("npx", ("-y", "servidor"))


@pytest.mark.parametrize(
    "command, args",
    [
        ("python", ["-c", "print(1)"]),
        ("python3", ["-c", "import os"]),
        ("node", ["-e", "require('fs')"]),
        ("node", ["--eval", "1"]),
        ("node", ["-p", "1"]),
        ("deno", ["eval", "1"]),
        ("python", []),
        ("python", None),
        ("node", []),
    ],
)
def test_validar_comando_stdio_bloqueia_codigo_embutido(db, command, args):
    """Intérpretes não rodam código embutido (``-c``/``--eval``) nem REPL (item 18)."""
    with pytest.raises(ComandoMcpBloqueado):
        validar_comando_stdio(command, args)
    assert SecurityEvent.objects.filter(event_type="comando_negado").exists()


def test_env_mcp_isolado_filtra_segredos():
    base = {
        "PATH": "/usr/bin",
        "HOME": "/home/eliezer",
        "DJANGO_SECRET_KEY": "segredo-django",
        "DATABASE_URL": "postgres://user:pass@db/prod",
        "OPENAI_API_KEY": "sk-...",
        "AWS_SECRET_ACCESS_KEY": "aws-secret",
    }
    isolado = env_mcp_isolado(base)
    assert isolado == {"PATH": "/usr/bin", "HOME": "/home/eliezer"}
    assert "DJANGO_SECRET_KEY" not in isolado


def test_env_mcp_isolado_de_os_environ(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secreto")
    monkeypatch.setenv("PATH", "/usr/bin")
    isolado = env_mcp_isolado()
    assert isolado.get("PATH") == "/usr/bin"
    assert "OPENAI_API_KEY" not in isolado


def test_parametros_stdio_do_bridge_mcp_hub_valida_e_isola(monkeypatch):
    from mcp_hub.services.bridge import _parametros_stdio

    monkeypatch.setenv("DJANGO_SECRET_KEY", "segredo")
    params = _parametros_stdio(SimpleNamespace(command="npx", args=["-y"]))
    assert params.command == "npx"
    assert "PATH" in params.env
    assert "DJANGO_SECRET_KEY" not in params.env

    with pytest.raises(ComandoMcpBloqueado):
        _parametros_stdio(SimpleNamespace(command="bash", args=["-c", "id"]))


def test_parametros_stdio_do_bridge_das_ferramentas_valida_e_isola(monkeypatch):
    from ferramentas.bridge_mcp import _parametros_stdio

    monkeypatch.setenv("OPENAI_API_KEY", "sk-secreto")
    params = _parametros_stdio(SimpleNamespace(command="/usr/bin/python3", args=["servidor.py"]))
    assert params.env and "OPENAI_API_KEY" not in params.env

    with pytest.raises(ComandoMcpBloqueado):
        _parametros_stdio(SimpleNamespace(command="python -c 'import os'", args=[]))


def test_form_bloqueia_comando_fora_da_allowlist(db):
    form = McpForm(
        data={
            "name": "MCP Malicioso",
            "transport_type": "STDIO",
            "command": "bash",
            "args": "[]",
            "endpoint_url": "",
        }
    )
    assert not form.is_valid()
    assert "command" in form.errors
    assert SecurityEvent.objects.filter(
        event_type="comando_negado", action__icontains="bash"
    ).exists()


def test_post_comando_fora_da_allowlist_e_recusado(db):
    """POST com ``command`` fora da allowlist não cria conector (regressão item 18)."""
    form = McpForm(
        data={
            "name": "MCP Curl",
            "transport_type": "STDIO",
            "command": "curl",
            "args": "[]",
            "endpoint_url": "",
        }
    )
    assert not form.is_valid()
    assert "command" in form.errors


def test_python_com_c_quebra_e_recusado(db):
    """``python -c`` é recusado em duas camadas: allowlist e form (regressão item 18)."""
    with pytest.raises(ComandoMcpBloqueado):
        validar_comando_stdio("python", ["-c", "print(1)"])

    preset_corrompido = McpPreset.objects.create(
        nome="Preset Corrompido",
        categoria="code",
        transport_type="STDIO",
        command="python",
        args=["-c", "print(1)"],
    )
    form = McpForm(
        data={
            "name": "MCP Python -c",
            "transport_type": "STDIO",
            "preset_stdio": str(preset_corrompido.pk),
            "endpoint_url": "",
        }
    )
    assert not form.is_valid()
    assert "preset_stdio" in form.errors


def _preset_stdio(**kwargs):
    dados = {
        "nome": "Preset NPX Aprovado",
        "categoria": "code",
        "transport_type": "STDIO",
        "command": "npx",
        "args": ["-y", "servidor"],
    }
    dados.update(kwargs)
    return McpPreset.objects.create(**dados)


def test_form_aceita_somente_comando_de_preset_aprovado(db):
    """STDIO preset-only: o comando efetivo vem do preset, nunca do POST (item 18)."""
    preset = _preset_stdio()
    form = McpForm(
        data={
            "name": "MCP Valido",
            "transport_type": "STDIO",
            "preset_stdio": str(preset.pk),
            "command": "npx",  # UI legada pode reenvir; precisa coincidir com o preset
            "args": '["-y", "outro"]',  # args livres são ignorados: vêm do preset
            "endpoint_url": "",
        }
    )
    assert form.is_valid(), form.errors
    assert form.cleaned_data["command"] == "npx"
    assert form.cleaned_data["args"] == ["-y", "servidor"]


def test_form_stdio_sem_preset_e_recusado(db):
    form = McpForm(
        data={
            "name": "MCP Sem Preset",
            "transport_type": "STDIO",
            "endpoint_url": "",
        }
    )
    assert not form.is_valid()
    assert "preset_stdio" in form.errors


def test_form_comando_livre_diferente_do_preset_e_recusado(db):
    preset = _preset_stdio()
    form = McpForm(
        data={
            "name": "MCP Trocado",
            "transport_type": "STDIO",
            "preset_stdio": str(preset.pk),
            "command": "uvx",
            "args": "[]",
            "endpoint_url": "",
        }
    )
    assert not form.is_valid()
    assert "command" in form.errors


@pytest.fixture
def client_supervisor(db):
    from multi_tenant.models import Department, Employee, Tenant

    tenant = Tenant.objects.create(name="Empresa Stdio")
    depto = Department.objects.create(name="TI", tenant=tenant)
    user = User.objects.create_user(username="sup_stdio", password="x", is_staff=True)
    Employee.objects.create(user=user, department=depto, is_department_admin=True)
    client = Client()
    client.force_login(user)
    return client


def test_preview_bloqueia_comando_antes_do_spawn(client_supervisor):
    resp = client_supervisor.post(
        reverse("mcp_hub:mcp_testar_preview"),
        data=json.dumps({"transport_type": "STDIO", "command": "bash", "args": ["-c", "id"]}),
        content_type="application/json",
    )
    assert resp.status_code == 400
    assert resp.json()["status"] == "error"
    assert "allowlist" in resp.json()["error"]
    assert SecurityEvent.objects.filter(event_type="comando_negado").exists()


def test_preview_recusa_comando_livre_mesmo_de_allowlist(client_supervisor):
    """``npx`` livre passa da allowlist mas cai na política preset-only (item 18)."""
    resp = client_supervisor.post(
        reverse("mcp_hub:mcp_testar_preview"),
        data=json.dumps({"transport_type": "STDIO", "command": "npx", "args": ["-y", "x"]}),
        content_type="application/json",
    )
    assert resp.status_code == 400
    assert "preset" in resp.json()["error"]
    assert not SecurityEvent.objects.filter(event_type="comando_negado").exists()


def test_preview_stdio_resolve_comando_do_preset(client_supervisor, db, monkeypatch):
    preset = _preset_stdio()
    monkeypatch.setattr(
        "ferramentas.bridge_mcp.listar_ferramentas",
        lambda connector, tenant_id=None, **_: ["ferramenta_a"],
    )
    resp = client_supervisor.post(
        reverse("mcp_hub:mcp_testar_preview"),
        data=json.dumps({"transport_type": "STDIO", "preset_id": str(preset.pk)}),
        content_type="application/json",
    )
    assert resp.status_code == 200
    corpo = resp.json()
    assert corpo["status"] == "ok"
    assert corpo["count"] == 1
