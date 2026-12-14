# TRACE: 008-alta-coesao-baixo-acoplamento | Testes da T136: sandbox real integrado ao runtime (gateway único). | sha256:20ce6ee8
"""Testes da T136: sandbox real integrado ao runtime (gateway único).

Cobre: ``executar_codigo`` em contêiner (argv de isolamento, deps no script,
workspace montado, timeout, provider), fail-closed sem Docker (sem fallback
local), ``run_command`` com allowlist + caminhos, ``obter_sandbox``
fail-closed, ciclo de vida (provisionar/destruir) e a task de limpeza.
Sem Docker reais: ``runner`` injetável.
"""

from __future__ import annotations

import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from django.conf import settings
from django.utils import timezone

from permissoes.interceptador import PermissaoNegada
from permissoes.sandbox import (
    SandboxDocker,
    SandboxIndisponivel,
    _montar_script,
    obter_sandbox,
)


class _Resultado:
    def __init__(self, returncode: int = 0, stdout: str = "ok", stderr: str = ""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _script_do_argv(argv: list[str]) -> str | None:
    for indice, token in enumerate(argv):
        if token == "-v" and indice + 1 < len(argv):
            destino = argv[indice + 1]
            if ":/app/script.py" in destino:
                return destino.split(":", 1)[0]
    return None


def _runner_falso(
    historico: list,
    returncode: int = 0,
    erro: Exception | None = None,
    stdout: str = "ok",
):
    def runner(argv, **kwargs):
        historico.append({"argv": argv, "kwargs": kwargs})
        if erro is not None:
            raise erro
        caminho = _script_do_argv(argv)
        historico[-1]["script"] = Path(caminho).read_text(encoding="utf-8") if caminho else None
        return _Resultado(returncode=returncode, stdout=stdout)

    return runner


# -- executar_codigo ---------------------------------------------------------


def test_executar_codigo_isola_em_container():
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico))
    resultado = sandbox.executar_codigo("print(1)")
    assert resultado == {
        "sucesso": True,
        "stdout": "ok",
        "stderr": "",
        "retorno": 0,
        "provider": "docker",
    }
    argv = historico[0]["argv"]
    assert argv[:2] == ["docker", "run"]
    assert "--rm" in argv
    assert argv[argv.index("--network") + 1] == "none"
    assert argv[argv.index("--memory") + 1] == "256m"
    assert argv[argv.index("--cpus") + 1] == "0.5"
    assert argv[-3:] == [settings.SANDBOX_IMAGEM, "python", "/app/script.py"]
    assert not any(token.endswith(":/sandbox") for token in argv)
    assert not Path(_script_do_argv(argv)).exists()


def test_executar_codigo_injeta_dependencias_no_script():
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico))
    resultado = sandbox.executar_codigo("import pandas", dependencias=["pandas>=2"])
    assert resultado["sucesso"]
    conteudo = historico[0]["script"]
    assert "pip" in conteudo
    assert "pandas>=2" in conteudo
    assert "import pandas" in conteudo


def test_executar_codigo_sem_docker_falha_fechada():
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico, erro=FileNotFoundError("docker")))
    with pytest.raises(SandboxIndisponivel, match="Docker"):
        sandbox.executar_codigo("import os")
    assert len(historico) == 1
    assert historico[0]["argv"][0] == "docker"


def test_executar_codigo_timeout_vira_retorno_menos_um():
    historico: list = []
    sandbox = SandboxDocker(
        runner=_runner_falso(historico, erro=subprocess.TimeoutExpired(cmd=["docker"], timeout=60))
    )
    resultado = sandbox.executar_codigo("while True: pass")
    assert resultado["sucesso"] is False
    assert resultado["retorno"] == -1
    assert resultado["provider"] == "docker"


@pytest.fixture
def workspace_t136(tmp_path, settings):
    # Hermético: a raiz do sandbox é derivada de BASE_DIR em runtime; apontar
    # para tmp_path evita depender de data/sandbox gravável no host.
    settings.BASE_DIR = tmp_path
    raiz = tmp_path / "data" / "sandbox" / "t136ws"
    raiz.mkdir(parents=True, exist_ok=True)
    yield raiz
    shutil.rmtree(raiz, ignore_errors=True)


def test_workspace_do_tenant_e_montado_em_sandbox(workspace_t136):
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico))
    sandbox.executar_codigo("print(1)", workspace=str(workspace_t136))
    argv = historico[0]["argv"]
    assert f"{workspace_t136.resolve()}:/sandbox" in argv


def test_workspace_fora_da_raiz_bloqueado():
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico))
    with pytest.raises(PermissaoNegada, match="fora da sandbox"):
        sandbox.executar_codigo("print(1)", workspace="/tmp")
    assert historico == []


# -- endurecimento (item 26) -------------------------------------------------

_FLAGS_OBRIGATORIAS = (
    "--pids-limit",
    "--read-only",
    "--cap-drop",
    "--security-opt",
    "--user",
    "--tmpfs",
)


def test_container_sobe_com_limites(sessao):
    """Item 26: provisionar sobe com memória, CPU, pids, rootfs e caps."""
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico, stdout="cid-abc123"))
    sandbox.provisionar(str(sessao.id))
    argv = historico[0]["argv"]

    for flag in _FLAGS_OBRIGATORIAS:
        assert flag in argv, f"{flag} ausente no provisionar"
    assert argv[argv.index("--memory") + 1] == "256m"
    assert argv[argv.index("--cpus") + 1] == "0.5"
    assert argv[argv.index("--pids-limit") + 1] == "64"
    assert argv[argv.index("--user") + 1] == "65534:65534"
    assert argv[argv.index("--cap-drop") + 1] == "ALL"
    assert "no-new-privileges" in argv
    assert argv[-2:] == ["sleep", "infinity"]


def test_executar_codigo_endurecido():
    """Item 26: o contêiner efêmero recebe as mesmas flags de endurecimento."""
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico))
    sandbox.executar_codigo("print(1)")
    argv = historico[0]["argv"]

    for flag in _FLAGS_OBRIGATORIAS:
        assert flag in argv, f"{flag} ausente em executar_codigo"
    assert argv[argv.index("--memory") + 1] == "256m"
    assert argv[argv.index("--cpus") + 1] == "0.5"
    assert "--rm" in argv
    assert argv[-3:] == [settings.SANDBOX_IMAGEM, "python", "/app/script.py"]


def test_dependencias_instalam_em_tmpfs_read_only():
    """Com rootfs imutável o pip instala em /tmp e o script enxerga o pacote."""
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico))
    sandbox.executar_codigo("import pandas", dependencias=["pandas>=2"])
    conteudo = historico[0]["script"]

    assert "'--target', '/tmp/pkgs'" in conteudo
    assert "sys.path.insert(0, '/tmp/pkgs')" in conteudo


def test_dependencia_comecando_com_traco_e_recusada():
    """Flags do pip (--index-url etc.) não podem entrar no script."""
    with pytest.raises(ValueError, match="inválida"):
        _montar_script("x", ["--upgrade"])


# -- run_command -------------------------------------------------------------


def test_run_command_bloqueia_comando_fora_da_allowlist():
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico))
    with pytest.raises(PermissaoNegada, match="allowlist"):
        sandbox.run_command("cid123", "rm -rf /")
    assert historico == []


def test_run_command_bloqueia_caminho_fora_da_raiz():
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico))
    with pytest.raises(PermissaoNegada, match="fora do sandbox"):
        sandbox.run_command("cid123", "mkdir /etc/passwd")
    assert historico == []


def test_run_command_permite_caminho_em_sandbox():
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico))
    resultado = sandbox.run_command("cid123", "mkdir /sandbox/x")
    assert resultado["exit_code"] == 0
    assert historico[0]["argv"][:3] == ["docker", "exec", "cid123"]


def test_run_command_preserva_argumento_com_espaco():
    """shlex.split mantém o argumento inteiro; não divide por espaço cego."""
    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico))
    sandbox.run_command("cid123", 'mkdir "/sandbox/a b"')
    assert historico[0]["argv"][-1] == "/sandbox/a b"


# -- provedor ----------------------------------------------------------------


def test_obter_sandbox_fail_closed(settings):
    settings.SANDBOX_PROVIDER = "docker"
    assert isinstance(obter_sandbox(), SandboxDocker)
    settings.SANDBOX_PROVIDER = "e2b"
    with pytest.raises(SandboxIndisponivel, match="E2B"):
        obter_sandbox()
    settings.SANDBOX_PROVIDER = "wat"
    with pytest.raises(SandboxIndisponivel, match="desconhecido"):
        obter_sandbox()


def test_montar_script_valida_dependencia():
    with pytest.raises(ValueError, match="inválida"):
        _montar_script("x", ["dep'; import os"])


# -- ciclo de vida -----------------------------------------------------------


@pytest.fixture
def sessao(db):
    from django.contrib.auth.models import User

    from agente_runtime.models import AgentSession, AgentTemplate
    from multi_tenant.models import Department, Employee, Tenant

    tenant = Tenant.objects.create(name="Sandbox T136", active_plan_status="ACTIVE")
    dept = Department.objects.create(tenant=tenant, name="Ops")
    user = User.objects.create_user(username="sbx136", password="x")
    emp = Employee.objects.create(user=user, department=dept)
    agente = AgentTemplate.objects.create(department=dept, name="Agente SBX")
    return AgentSession.objects.create(agent_template=agente, employee=emp, status="RUNNING")


def test_provisionar_e_destruir_registram(sessao):
    from permissoes.models import SandboxInstance

    historico: list = []
    sandbox = SandboxDocker(runner=_runner_falso(historico, stdout="cid-abc123"))
    instance_id = sandbox.provisionar(str(sessao.id))
    assert instance_id == "cid-abc123"
    assert historico[0]["argv"][-2:] == ["sleep", "infinity"]
    registro = SandboxInstance.objects.get(instance_id=instance_id)
    assert registro.status == "provisioned"
    assert registro.session_id == sessao.id

    sandbox.destruir(instance_id)
    registro.refresh_from_db()
    assert registro.status == "destroyed"
    assert registro.destroyed_at is not None


def test_limpar_sandboxes_orfas_destroi_somente_as_velhas(sessao, monkeypatch):
    from permissoes import tasks
    from permissoes.models import SandboxInstance

    velha = SandboxInstance.objects.create(
        session=sessao, provider="docker", instance_id="cid-velho"
    )
    SandboxInstance.objects.filter(pk=velha.pk).update(
        provisioned_at=timezone.now() - timedelta(hours=2)
    )
    nova = SandboxInstance.objects.create(session=sessao, provider="docker", instance_id="cid-novo")
    destruidos: list[str] = []

    class _FakeSandbox:
        def destruir(self, instance_id: str) -> None:
            destruidos.append(instance_id)
            SandboxInstance.objects.filter(instance_id=instance_id).update(
                status="destroyed", destroyed_at=timezone.now()
            )

    monkeypatch.setattr("permissoes.sandbox.obter_sandbox", lambda: _FakeSandbox())
    total = tasks.limpar_sandboxes_orfas()
    assert total == 1
    assert destruidos == ["cid-velho"]
    velha.refresh_from_db()
    assert velha.status == "destroyed"
    nova.refresh_from_db()
    assert nova.status == "provisioned"
