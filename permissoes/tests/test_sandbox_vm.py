# TRACE: 008-alta-coesao-baixo-acoplamento | Testes TDD do provedor VM da sandbox (máquina virtual remota via SSH). | sha256:ab363324
"""Testes TDD do provedor VM da sandbox (máquina virtual remota via SSH).

Cobre a interface ``Sandbox`` implementada por ``SandboxVM``:
- provisionar / destruir instância na VM
- executar_codigo (cópia via scp + execução via ssh)
- run_command (execução de comando via ssh)
- fail-closed quando host/usuario/key não configurados
- runner injetável para testes sem SSH real
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from permissoes.sandbox import SandboxIndisponivel
from permissoes.sandbox_vm import SandboxVM


class _RunnerFalso:
    """Registra chamadas e devolve resultado simulado.

    ``erro_em_chamada`` (opcional): índice (a partir de 0) da chamada que
    deve levantar o erro. Usado para simular falha apenas no SSH de
    execução (não no SCP de cópia do script).
    """

    def __init__(self, resultado=None, erro=None, erro_em_chamada=None):
        self.chamadas = []
        self.resultado = resultado or MagicMock(returncode=0, stdout="ok", stderr="", text=True)
        self.erro = erro
        self.erro_em_chamada = erro_em_chamada

    def __call__(self, argv, **kwargs):
        indice = len(self.chamadas)
        self.chamadas.append((list(argv), dict(kwargs)))
        if self.erro_em_chamada is not None:
            if indice == self.erro_em_chamada:
                raise self.erro
        elif self.erro is not None:
            raise self.erro
        return self.resultado


@pytest.fixture
def sessao_valida(db):
    """Cria um AgentSession válido para usar como FK de SandboxInstance."""
    from django.contrib.auth.models import User

    from agente_runtime.models import AgentSession, AgentTemplate
    from multi_tenant.models import Department, Employee, Tenant

    tenant = Tenant.objects.create(name="PME VM", active_plan_status="ACTIVE")
    dept = Department.objects.create(tenant=tenant, name="TI")
    user = User.objects.create_user(username="vmuser", password="x")
    emp = Employee.objects.create(user=user, department=dept)
    template = AgentTemplate.objects.create(department=dept, name="Agente VM", life_status="PRONTO")
    return AgentSession.objects.create(agent_template=template, employee=emp)


@pytest.fixture
def vm_config():
    return dict(
        host="vm.exemplo.com",
        user="harness",
        key_path="/tmp/chave_vm",
        port=22,
    )


def _mock_ssh_result(stdout="resultado_ok", returncode=0, stderr=""):
    resultado = MagicMock()
    resultado.returncode = returncode
    resultado.stdout = stdout
    resultado.stderr = stderr
    resultado.text = True
    return resultado


class TestProvedorVM:
    """SandboxVM segue a interface Sandbox."""

    def test_instancia_tem_interface_sandbox(self, vm_config):
        sandbox = SandboxVM(runner=_RunnerFalso(), **vm_config)
        for metodo in ("provisionar", "run_command", "executar_codigo", "destruir"):
            assert callable(getattr(sandbox, metodo))

    def test_provedor_retornado_por_obter_sandbox_quando_vm(self, monkeypatch, vm_config):
        from permissoes.sandbox import obter_sandbox

        monkeypatch.setattr("django.conf.settings.SANDBOX_PROVIDER", "vm")
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_HOST", vm_config["host"])
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_USER", vm_config["user"])
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_KEY_PATH", vm_config["key_path"])
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_PORT", vm_config["port"])

        sandbox = obter_sandbox()
        assert isinstance(sandbox, SandboxVM)

    def test_fail_closed_sem_host(self, monkeypatch):
        from permissoes.sandbox import obter_sandbox

        monkeypatch.setattr("django.conf.settings.SANDBOX_PROVIDER", "vm")
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_HOST", "")
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_USER", "harness")
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_KEY_PATH", "/tmp/chave")

        with pytest.raises(SandboxIndisponivel):
            obter_sandbox()

    def test_fail_closed_sem_usuario(self, monkeypatch):
        from permissoes.sandbox import obter_sandbox

        monkeypatch.setattr("django.conf.settings.SANDBOX_PROVIDER", "vm")
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_HOST", "vm.exemplo.com")
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_USER", "")
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_KEY_PATH", "/tmp/chave")

        with pytest.raises(SandboxIndisponivel):
            obter_sandbox()

    def test_fail_closed_sem_chave(self, monkeypatch):
        from permissoes.sandbox import obter_sandbox

        monkeypatch.setattr("django.conf.settings.SANDBOX_PROVIDER", "vm")
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_HOST", "vm.exemplo.com")
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_USER", "harness")
        monkeypatch.setattr("django.conf.settings.SANDBOX_VM_KEY_PATH", "")

        with pytest.raises(SandboxIndisponivel):
            obter_sandbox()


class TestProvisionarVM:
    """Provisiona uma instância na VM e registra no banco."""

    def test_provisionar_chama_ssh_e_registra_instancia(self, vm_config, db, sessao_valida):
        runner = _RunnerFalso()
        sandbox = SandboxVM(runner=runner, **vm_config)

        session_id = str(sessao_valida.id)
        instance_id = sandbox.provisionar(session_id)

        assert instance_id.startswith("vm-")
        assert len(runner.chamadas) == 1
        argv, kwargs = runner.chamadas[0]
        assert argv[0] == "ssh"
        assert "-i" in argv
        assert vm_config["key_path"] in argv
        assert f"{vm_config['user']}@{vm_config['host']}" in " ".join(argv)

        from permissoes.models import SandboxInstance

        inst = SandboxInstance.objects.get(instance_id=instance_id)
        assert inst.provider == "vm"
        assert inst.status == "provisioned"
        assert str(inst.session_id) == session_id

    def test_provisionar_erro_ssh_levanta_sandbox_indisponivel(self, vm_config, db):
        runner = _RunnerFalso(erro=FileNotFoundError("ssh nao encontrado"))
        sandbox = SandboxVM(runner=runner, **vm_config)

        with pytest.raises(SandboxIndisponivel):
            sandbox.provisionar("sessao-123")


class TestExecutarCodigoVM:
    """Executa código Python na VM via scp + ssh."""

    def test_executar_codigo_copia_script_e_executa_via_ssh(self, vm_config):
        runner = _RunnerFalso(resultado=_mock_ssh_result("saida do codigo", 0))
        sandbox = SandboxVM(runner=runner, **vm_config)

        resultado = sandbox.executar_codigo("print(1 + 1)", dependencias=["requests"], timeout=30)

        assert resultado["sucesso"] is True
        assert resultado["stdout"] == "saida do codigo"
        assert resultado["retorno"] == 0
        assert resultado["provider"] == "vm"

        # Pelo menos 2 chamadas: scp (copiar script) + ssh (executar)
        assert len(runner.chamadas) >= 2
        argv_scp = runner.chamadas[0][0]
        assert argv_scp[0] == "scp"
        assert "-i" in argv_scp
        assert vm_config["key_path"] in argv_scp

        argv_ssh = runner.chamadas[1][0]
        assert argv_ssh[0] == "ssh"
        assert "python3" in " ".join(argv_ssh)

    def test_timeout_retorna_retorno_menos_um(self, vm_config):
        runner = _RunnerFalso(
            erro=__import__("subprocess").TimeoutExpired("ssh", 30),
            erro_em_chamada=1,  # falha apenas no SSH de execução (2ª chamada)
        )
        sandbox = SandboxVM(runner=runner, **vm_config)

        resultado = sandbox.executar_codigo("while True: pass", timeout=30)

        assert resultado["sucesso"] is False
        assert resultado["retorno"] == -1
        assert "Timeout" in resultado["stderr"]

    def test_ssh_erro_levanta_sandbox_indisponivel(self, vm_config):
        runner = _RunnerFalso(erro=FileNotFoundError("ssh nao encontrado"))
        sandbox = SandboxVM(runner=runner, **vm_config)

        with pytest.raises(SandboxIndisponivel):
            sandbox.executar_codigo("print(1)")


class TestRunCommandVM:
    """Executa comando na VM via ssh com allowlist."""

    def test_run_command_permite_comando_da_allowlist(self, vm_config):
        from permissoes.execucao import ALLOWLIST_INTENCAO

        runner = _RunnerFalso(resultado=_mock_ssh_result("saida do comando", 0))
        sandbox = SandboxVM(runner=runner, **vm_config)

        comando = next(iter(ALLOWLIST_INTENCAO))
        resultado = sandbox.run_command("vm-abc123", f"{comando} --version")

        assert resultado["exit_code"] == 0
        assert resultado["stdout"] == "saida do comando"

        argv = runner.chamadas[0][0]
        assert "ssh" in argv
        assert comando in " ".join(argv)

    def test_run_command_bloqueia_comando_fora_da_allowlist(self, vm_config):
        runner = _RunnerFalso()
        sandbox = SandboxVM(runner=runner, **vm_config)

        with pytest.raises(__import__("permissoes.interceptador", fromlist=["*"]).PermissaoNegada):
            sandbox.run_command("vm-abc123", "rm -rf /")

        assert runner.chamadas == []

    def test_run_command_valida_caminho_absoluto_contra_raiz_sandbox(self, vm_config):
        runner = _RunnerFalso(resultado=_mock_ssh_result("ok", 0))
        sandbox = SandboxVM(runner=runner, **vm_config)

        # Caminho dentro da sandbox deve passar
        resultado = sandbox.run_command("vm-abc123", "mkdir /sandbox/script.py")
        assert resultado["exit_code"] == 0

        # Caminho fora da sandbox deve ser bloqueado
        with pytest.raises(__import__("permissoes.interceptador", fromlist=["*"]).PermissaoNegada):
            sandbox.run_command("vm-abc123", "mkdir /etc/passwd")


class TestDestruirVM:
    """Destroi a instância na VM."""

    def test_destruir_chama_ssh_e_atualiza_banco(self, vm_config, db, sessao_valida):
        runner = _RunnerFalso(resultado=_mock_ssh_result("destruido", 0))
        sandbox = SandboxVM(runner=runner, **vm_config)

        session_id = str(sessao_valida.id)
        instance_id = sandbox.provisionar(session_id)
        sandbox.destruir(instance_id)

        from permissoes.models import SandboxInstance

        inst = SandboxInstance.objects.get(instance_id=instance_id)
        assert inst.status == "destroyed"
        assert inst.destroyed_at is not None

        argv = runner.chamadas[-1][0]
        assert "ssh" in argv
