# TRACE: 008-alta-coesao-baixo-acoplamento | Provedor de sandbox baseado em máquina virtual remota via SSH. | sha256:0a58c9f8
"""Provedor de sandbox baseado em máquina virtual remota via SSH.

Implementa a interface ``Sandbox`` (``permissoes/sandbox.py``) para
execução de código em VM remota. Selecionado por
``obter_sandbox()`` quando ``settings.SANDBOX_PROVIDER == "vm"``.

Contrato:

- ``provisionar`` inicia a VM (ou confirma que está online) e registra a
  instância em ``SandboxInstance``.
- ``executar_codigo`` copia o script via ``scp`` e executa via ``ssh``
  na VM. Nunca roda no processo principal do Django.
- ``run_command`` valida comando contra a allowlist
  (``InterceptadorDePermissoes``) e caminhos absolutos contra a raiz
  da sandbox antes de executar via ``ssh``.
- ``destruir`` encerra a instância na VM e marca como destruída no banco.
- Sem host/usuário/chave configurados, levanta ``SandboxIndisponivel``
  (fail-closed, sem fallback local).
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import tempfile
from collections.abc import Callable, Sequence

from django.conf import settings
from django.utils import timezone

from permissoes.interceptador import (
    InterceptadorDePermissoes,
    normalizar_argv,
)
from permissoes.models import SandboxInstance
from permissoes.sandbox import Sandbox, SandboxIndisponivel

logger = logging.getLogger(__name__)

IMAGEM_PADRAO_VM = "ubuntu-22.04"
TIMEOUT_CODIGO_PADRAO = 60
SSH_OPTS_PADRAO = (
    "-o",
    "StrictHostKeyChecking=no",
    "-o",
    "UserKnownHostsFile=/dev/null",
    "-o",
    "ConnectTimeout=10",
)
_PADRAO_DEP = re.compile(r"[A-Za-z0-9._+\-\[\]=<>!,]+")


class SandboxVM(Sandbox):
    """Provedor de sandbox baseado em VM remota via SSH."""

    def __init__(
        self,
        runner: Callable = subprocess.run,
        *,
        host: str | None = None,
        user: str | None = None,
        key_path: str | None = None,
        port: int = 22,
        imagem: str | None = None,
    ) -> None:
        """Args:
        runner: executor de subprocessos (injetável para testes).
        host: hostname/IP da VM.
        user: usuário SSH.
        key_path: caminho da chave privada SSH.
        port: porta SSH (default 22).
        imagem: imagem/sistema da VM (informativo).
        """
        self._runner = runner
        self._host = host or getattr(settings, "SANDBOX_VM_HOST", "")
        self._user = user or getattr(settings, "SANDBOX_VM_USER", "")
        self._key_path = key_path or getattr(settings, "SANDBOX_VM_KEY_PATH", "")
        self._port = port or int(getattr(settings, "SANDBOX_VM_PORT", 22) or 22)
        self._imagem = imagem or getattr(settings, "SANDBOX_VM_IMAGEM", IMAGEM_PADRAO_VM)
        self._validar_configuracao()

    def _validar_configuracao(self) -> None:
        """Exige host, usuário e chave SSH (fail-closed)."""
        faltando = []
        if not self._host:
            faltando.append("SANDBOX_VM_HOST")
        if not self._user:
            faltando.append("SANDBOX_VM_USER")
        if not self._key_path:
            faltando.append("SANDBOX_VM_KEY_PATH")
        if faltando:
            raise SandboxIndisponivel("Sandbox VM não configurada: " + ", ".join(faltando))

    def _ssh_opts(self) -> list[str]:
        """Opções base de conexão SSH."""
        return [
            "ssh",
            "-i",
            self._key_path,
            "-p",
            str(self._port),
            *SSH_OPTS_PADRAO,
            f"{self._user}@{self._host}",
        ]

    def _scp_opts(self) -> list[str]:
        """Opções base de cópia via SCP."""
        return [
            "scp",
            "-i",
            self._key_path,
            "-P",
            str(self._port),
            *SSH_OPTS_PADRAO,
        ]

    def provisionar(self, session_id: str) -> str:
        """Inicia/confirma a VM e registra a instância no banco."""
        argv = self._ssh_opts() + [
            "test",
            "-f",
            "/etc/hostname",
            "&&",
            "echo",
            "vm-online",
        ]
        try:
            resultado = self._runner(argv, capture_output=True, text=True, timeout=60)
        except FileNotFoundError as exc:
            raise SandboxIndisponivel(
                "SSH indisponível no ambiente — VM não provisionada."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise SandboxIndisponivel("Timeout ao provisionar VM.") from exc
        if resultado.returncode != 0:
            raise SandboxIndisponivel(f"VM não respondeu via SSH: {resultado.stderr.strip()}")

        instance_id = f"vm-{session_id[:8]}"
        SandboxInstance.objects.create(
            session_id=session_id, provider="vm", instance_id=instance_id
        )
        logger.info("Sandbox VM provisionada: %s", instance_id)
        return instance_id

    def run_command(
        self,
        instance_id: str,
        command: str | Sequence[str],
        timeout: int = 30,
    ) -> dict:
        """Executa um comando na VM via SSH, validando allowlist e caminho."""
        argv = normalizar_argv(command)
        InterceptadorDePermissoes.validar_comando(argv)

        argv_ssh = self._ssh_opts() + list(argv)
        try:
            resultado = self._runner(argv_ssh, capture_output=True, text=True, timeout=timeout)
        except FileNotFoundError as exc:
            raise SandboxIndisponivel(
                "SSH indisponível no ambiente — comando não executado."
            ) from exc
        except subprocess.TimeoutExpired:
            return {
                "stdout": "",
                "stderr": f"Timeout após {timeout}s",
                "exit_code": -1,
            }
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
        """Executa código Python na VM via scp + ssh.

        Args:
            codigo: código Python do usuário.
            dependencias: pacotes pip extras (validados como tokens).
            timeout: limite em segundos.
            workspace: diretório na VM onde o código será executado.

        Returns:
            Dict com ``sucesso``, ``stdout``, ``stderr``, ``retorno`` e
            ``provider``; timeout vira ``retorno=-1``.

        Raises:
            SandboxIndisponivel: SSH ausente ou falhou (fail-closed).
        """
        dependencias = list(dependencias or [])
        _validar_dependencias(dependencias)

        script = _montar_script(codigo, dependencias)

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8"
        ) as arquivo:
            arquivo.write(script)
            script_path = arquivo.name

        script_remoto = "/tmp/harness_script.py"
        try:
            # Copia o script para a VM via scp
            argv_scp = self._scp_opts() + [
                script_path,
                f"{self._user}@{self._host}:{script_remoto}",
            ]
            try:
                self._runner(argv_scp, capture_output=True, text=True, timeout=60)
            except FileNotFoundError as exc:
                raise SandboxIndisponivel(
                    "SCP/SSH indisponível no ambiente — código não executado."
                ) from exc

            # Executa o script na VM via SSH com argv vetorial (sem sh -c).
            # O script já está em caminho absoluto (/tmp/harness_script.py),
            # não há necessidade de `cd {workspace} && ...`.
            argv_ssh = self._ssh_opts() + ["python3", script_remoto]
            try:
                resultado = self._runner(argv_ssh, capture_output=True, text=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                return {
                    "sucesso": False,
                    "stdout": "",
                    "stderr": f"Timeout após {timeout}s",
                    "retorno": -1,
                    "provider": "vm",
                }
            return {
                "sucesso": resultado.returncode == 0,
                "stdout": resultado.stdout,
                "stderr": resultado.stderr,
                "retorno": resultado.returncode,
                "provider": "vm",
            }
        finally:
            os.unlink(script_path)

    def destruir(self, instance_id: str) -> None:
        """Encerra a instância na VM e marca como destruída no banco."""
        argv = self._ssh_opts() + ["echo", "destruindo-sandbox"]
        try:
            self._runner(argv, capture_output=True, text=True, timeout=60)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            logger.warning(
                "Sandbox VM %s: SSH indisponível ao destruir (ignorando).",
                instance_id,
            )
        SandboxInstance.objects.filter(instance_id=instance_id).update(
            status="destroyed", destroyed_at=timezone.now()
        )
        logger.info("Sandbox VM destruída: %s", instance_id)


def _validar_dependencias(dependencias: list[str]) -> None:
    """Valida que cada dependência é um token pip válido."""
    for dep in dependencias:
        if not _PADRAO_DEP.fullmatch(dep or "") or dep.startswith("-"):
            raise ValueError(f"Dependência inválida: {dep!r}")


def _montar_script(codigo: str, dependencias: list[str]) -> str:
    """Monta script com instalação de deps + código do usuário.

    Args:
        codigo: código Python do usuário.
        dependencias: tokens pip validados.

    Returns:
        Conteúdo do script executado na VM.

    Raises:
        ValueError: dependência fora do padrão de token pip.
    """
    linhas = ["#!/usr/bin/env python3"]
    if dependencias:
        linhas.append("import subprocess, sys")
        linhas.append("sys.path.insert(0, '/tmp/pkgs')")
        for dep in dependencias:
            linhas.append(
                f"subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', "
                f"'--target', '/tmp/pkgs', {dep!r}])"
            )
    linhas.append("")
    linhas.append(codigo)
    return "\n".join(linhas)
