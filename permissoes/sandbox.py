# TRACE: 008-alta-coesao-baixo-acoplamento | Gateway único de execução externa em sandbox descartável (zero-trust) — T136. | sha256:317bca39
"""Gateway único de execução externa em sandbox descartável (zero-trust) — T136.

Um módulo, um conceito: todo processo externo de execução de código passa
por aqui (adapter Docker; interface pronta para E2B/Daytona em produção).

Contrato:

- ``executar_codigo`` roda em contêiner efêmero ``--rm --network none`` com
  ``FLAGS_ENDURECIDAS`` (``--memory 256m --cpus 0.5 --pids-limit 64
  --read-only --cap-drop ALL --security-opt no-new-privileges --user
  65534:65534 --tmpfs /tmp``) — **nunca** no processo principal; sem Docker
  ou provedor não configurado o erro é ``SandboxIndisponivel`` (fail-closed,
  sem fallback local).
- ``run_command`` valida comando (allowlist) e caminhos absolutos
  (``InterceptadorDePermissoes``) antes de ``docker exec``.
- Workspace do tenant (raiz T135) só é montado em ``/sandbox`` se existir
  sob ``data/sandbox`` do host.
- Imagem via ``settings.SANDBOX_IMAGEM``; destruição garantida pela task
  ``permissoes.tasks.limpar_sandboxes_orfas`` (beat, promessa da docstring).
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from permissoes.models import SandboxInstance

logger = logging.getLogger(__name__)

IMAGEM_PADRAO = "python:3.11-slim"
TIMEOUT_CODIGO_PADRAO = 60
# Provedores que conseguem executar código fora do processo principal.
PROVEDORES_ISOLAMENTO = frozenset({"docker", "microvm", "vm", "e2b", "daytona"})
_PADRAO_DEP = re.compile(r"[A-Za-z0-9._+\-\[\]=<>!,]+")

# Item 26: endurecimento padrão de todo contêiner — memória, CPU, número de
# processos, rootfs imutável, sem capabilities, sem elevação de privilégio,
# usuário sem privilégios e /tmp em tmpfs (único ponto de escrita, onde o
# pip instala com --target).
FLAGS_ENDURECIDAS = (
    "--memory",
    "256m",
    "--cpus",
    "0.5",
    "--pids-limit",
    "64",
    "--read-only",
    "--cap-drop",
    "ALL",
    "--security-opt",
    "no-new-privileges",
    "--user",
    "65534:65534",
    "--tmpfs",
    "/tmp:rw,nosuid,nodev,size=256m",
    "--env",
    "HOME=/tmp",
    "--env",
    "PYTHONDONTWRITEBYTECODE=1",
)


class SandboxIndisponivel(Exception):
    """Falha ao provisionar/executar na sandbox (fail-closed, sem fallback)."""


def microvm_disponivel() -> bool:
    """True quando Firecracker ou QEMU/KVM está instalado no host."""
    from permissoes.sandbox_microvm import FIRECRACKER_BIN, QEMU_BIN

    return shutil.which(FIRECRACKER_BIN) is not None or shutil.which(QEMU_BIN) is not None


def docker_disponivel() -> bool:
    """True quando o binário ``docker`` está no PATH."""
    return shutil.which("docker") is not None


def validar_isolamento_disponivel(*, micro_vm: bool, execucao_isolada: bool) -> None:
    """Valida que a política de isolamento pode ser honrada neste host.

    A publicação da Política de IA não pode aceitar ``micro_vm_obrigatorio``
    ou ``execucao_isolada`` quando o ambiente não tem o provedor necessário:
    o runtime recusaria toda tool sensível (fail-closed), mas o tenant teria
    publicado uma promessa falsa. Aqui a falha é antecipada com mensagem
    clara (issue #9, caminho "mínimo honesto").

    Args:
        micro_vm: se a política exige micro-VM para tools sensíveis.
        execucao_isolada: se a política exige execução isolada.

    Raises:
        SandboxIndisponivel: quando o isolamento exigido não está disponível.
    """
    if not micro_vm and not execucao_isolada:
        return

    provider = getattr(settings, "SANDBOX_PROVIDER", "docker")
    if provider not in PROVEDORES_ISOLAMENTO:
        raise SandboxIndisponivel(
            f"Provedor de sandbox desconhecido: {provider!r}. "
            f"Use um destes: {', '.join(sorted(PROVEDORES_ISOLAMENTO))}."
        )

    if micro_vm and provider != "microvm":
        raise SandboxIndisponivel(
            "micro_vm_obrigatorio exige SANDBOX_PROVIDER=microvm; "
            f"o provedor configurado é {provider!r}."
        )

    if provider == "microvm" and not microvm_disponivel():
        raise SandboxIndisponivel(
            "micro_vm_obrigatorio exige Firecracker ou QEMU/KVM instalado no host."
        )

    if provider == "vm" and not (
        getattr(settings, "SANDBOX_VM_HOST", "") and getattr(settings, "SANDBOX_VM_USER", "")
    ):
        raise SandboxIndisponivel(
            "Execução isolada via VM exige SANDBOX_VM_HOST e SANDBOX_VM_USER configurados."
        )

    if provider == "docker" and not docker_disponivel():
        raise SandboxIndisponivel(
            "Execução isolada via Docker exige o binário 'docker' disponível no host."
        )

    if provider in ("e2b", "daytona"):
        raise SandboxIndisponivel(f"Provedor {provider!r} ainda não implementado neste ambiente.")


class Sandbox:
    """Interface de provedor de sandbox."""

    def provisionar(self, session_id: str) -> str:
        """Provisiona a instância e registra no banco."""
        raise NotImplementedError

    def run_command(
        self, instance_id: str, command: str | Sequence[str], timeout: int = 30
    ) -> dict:
        """Executa um comando dentro da sandbox (string ou argv vetorial)."""
        raise NotImplementedError

    def executar_codigo(
        self,
        codigo: str,
        *,
        dependencias: list[str] | None = None,
        timeout: int = TIMEOUT_CODIGO_PADRAO,
        workspace: str | None = None,
    ) -> dict:
        """Executa código Python num contêiner efêmero (nunca no processo principal)."""
        raise NotImplementedError

    def destruir(self, instance_id: str) -> None:
        """Destrói a sandbox (no-op se já destruída)."""
        raise NotImplementedError


class SandboxDocker(Sandbox):
    """Provedor Docker (dev) e gateway de ``executar_codigo``."""

    def __init__(
        self,
        runner: Callable = subprocess.run,
        *,
        imagem: str | None = None,
    ) -> None:
        """Args:
        runner: executor de subprocessos (injetável para testes).
        imagem: imagem base; default ``settings.SANDBOX_IMAGEM``.
        """
        self._runner = runner
        self._imagem = imagem or getattr(settings, "SANDBOX_IMAGEM", IMAGEM_PADRAO)

    def provisionar(self, session_id: str) -> str:
        container = self._runner(
            [
                "docker",
                "run",
                "-d",
                "--network",
                "none",
                *FLAGS_ENDURECIDAS,
                "--name",
                f"sandbox-{session_id[:8]}",
                self._imagem,
                "sleep",
                "infinity",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if container.returncode != 0:
            raise SandboxIndisponivel(container.stderr.strip())
        instance_id = container.stdout.strip()
        SandboxInstance.objects.create(
            session_id=session_id, provider="docker", instance_id=instance_id
        )
        logger.info("Sandbox docker provisionada: %s", instance_id)
        return instance_id

    def run_command(
        self,
        instance_id: str,
        command: str | Sequence[str],
        timeout: int = 30,
    ) -> dict:
        from permissoes.interceptador import InterceptadorDePermissoes, normalizar_argv

        argv = normalizar_argv(command)
        InterceptadorDePermissoes.validar_comando(argv)
        resultado = self._runner(
            ["docker", "exec", instance_id, *argv],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "stdout": resultado.stdout,
            "stderr": resultado.stderr,
            "exit_code": resultado.returncode,
        }

    def executar_codigo(
        self,
        codigo: str,
        *,
        dependencias: list[str] | None = None,
        timeout: int = TIMEOUT_CODIGO_PADRAO,
        workspace: str | None = None,
    ) -> dict:
        """Executa código Python num contêiner efêmero sem rede.

        Args:
            codigo: código Python do usuário (entra via script montado).
            dependencias: pacotes pip extras (validados como tokens).
            timeout: limite em segundos.
            workspace: diretório do tenant (T135) montado em ``/sandbox``.

        Returns:
            Dict com ``sucesso``, ``stdout``, ``stderr``, ``retorno`` e
            ``provider``; timeout vira ``retorno=-1``.

        Raises:
            SandboxIndisponivel: Docker ausente ou imagem falhou (fail-closed).
            PermissaoNegada: workspace fora de ``data/sandbox`` do host.
        """
        caminho_workspace = self._workspace_valido(workspace)
        script = _montar_script(codigo, list(dependencias or []))
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8"
        ) as arquivo:
            arquivo.write(script)
            script_path = arquivo.name
        try:
            argv = [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                *FLAGS_ENDURECIDAS,
                "-v",
                f"{script_path}:/app/script.py:ro",
            ]
            if caminho_workspace:
                argv += ["-v", f"{caminho_workspace}:/sandbox"]
            argv += [self._imagem, "python", "/app/script.py"]
            try:
                resultado = self._runner(argv, capture_output=True, text=True, timeout=timeout)
            except FileNotFoundError as exc:
                raise SandboxIndisponivel(
                    "Docker indisponível no ambiente — código não executado."
                ) from exc
            except subprocess.TimeoutExpired:
                return {
                    "sucesso": False,
                    "stdout": "",
                    "stderr": f"Timeout após {timeout}s",
                    "retorno": -1,
                    "provider": "docker",
                }
            return {
                "sucesso": resultado.returncode == 0,
                "stdout": resultado.stdout,
                "stderr": resultado.stderr,
                "retorno": resultado.returncode,
                "provider": "docker",
            }
        finally:
            os.unlink(script_path)

    def destruir(self, instance_id: str) -> None:
        self._runner(["docker", "rm", "-f", instance_id], capture_output=True, timeout=60)
        SandboxInstance.objects.filter(instance_id=instance_id).update(
            status="destroyed", destroyed_at=timezone.now()
        )
        logger.info("Sandbox docker destruída: %s", instance_id)

    @staticmethod
    def _workspace_valido(workspace: str | None) -> str | None:
        """Confere que o workspace está sob ``data/sandbox`` do host (T135)."""
        if not workspace:
            return None
        from permissoes.interceptador import PermissaoNegada

        raiz = (Path(settings.BASE_DIR) / "data" / "sandbox").resolve()
        alvo = Path(workspace).resolve()
        if not alvo.is_dir() or not alvo.is_relative_to(raiz):
            raise PermissaoNegada(f"Workspace fora da sandbox do host: {workspace}")
        return str(alvo)


def _montar_script(codigo: str, dependencias: list[str]) -> str:
    """Monta script com instalação de deps + código do usuário.

    Args:
        codigo: código Python do usuário.
        dependencias: tokens pip validados (``[A-Za-z0-9._+\\-\\[\\]]``).

    Returns:
        Conteúdo do script executado no contêiner.

    Raises:
        ValueError: dependência fora do padrão de token pip.
    """
    linhas = ["#!/usr/bin/env python3"]
    if dependencias:
        linhas.append("import subprocess, sys")
        # rootfs é read-only (item 26): o pip instala em /tmp (tmpfs) e o
        # caminho entra no sys.path antes do código do usuário rodar.
        linhas.append("sys.path.insert(0, '/tmp/pkgs')")
        for dep in dependencias:
            if not _PADRAO_DEP.fullmatch(dep or "") or dep.startswith("-"):
                raise ValueError(f"Dependência inválida: {dep!r}")
            linhas.append(
                f"subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', "
                f"'--target', '/tmp/pkgs', {dep!r}])"
            )
    linhas.append("")
    linhas.append(codigo)
    return "\n".join(linhas)


def obter_sandbox() -> Sandbox:
    """Retorna o provedor de sandbox conforme a configuração (fail-closed)."""
    provider = getattr(settings, "SANDBOX_PROVIDER", "docker")
    if provider == "e2b":
        # TODO: implementar adaptador E2B (microVM efêmera) em produção.
        raise SandboxIndisponivel("Provedor E2B ainda não configurado neste ambiente.")
    if provider == "daytona":
        raise SandboxIndisponivel("Provedor Daytona ainda não configurado neste ambiente.")
    if provider == "vm":
        from permissoes.sandbox_vm import SandboxVM

        return SandboxVM()
    if provider == "microvm":
        from permissoes.sandbox_microvm import SandboxMicroVM

        return SandboxMicroVM()
    if provider != "docker":
        raise SandboxIndisponivel(f"Provedor de sandbox desconhecido: {provider!r}.")
    return SandboxDocker()
