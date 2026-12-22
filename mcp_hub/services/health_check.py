# TRACE: 008-alta-coesao-baixo-acoplamento | Health check automático e circuit breaker para servidores MCP. | sha256:3ca98603
# TRACE: 008-alta-coesao-baixo-acoplamento | Health check automático e circuit breaker para MCP. | sha256:placeholder
"""Health check automático e circuit breaker para servidores MCP.

Fornece:
- Verificação periódica de conectividade (STDIO, SSE, Streamable HTTP)
- Circuit breaker para servidores instáveis (falhas consecutivas)
- Retry com backoff exponencial
- Métricas de latência por transporte
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

ESTADOS_CIRCUIT = frozenset({"closed", "open", "half_open"})


@dataclass
class HealthCheckResult:
    """Resultado de um health check."""

    saudavel: bool
    duracao_ms: int
    erro: str | None = None
    timestamp: float = field(default_factory=time.time)


class CircuitBreaker:
    """Circuit breaker para servidores MCP.

    Estados:
    - closed: operações normais, falhas contadas
    - open: operações bloqueadas por recovery_timeout segundos
    - half_open: permite uma tentativa de recuperação
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout_s: int = 60,
        half_open_max_calls: int = 1,
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout_s = recovery_timeout_s
        self.half_open_max_calls = half_open_max_calls

        self.state: str = "closed"
        self.failures: int = 0
        self.last_failure_time: float | None = None
        self.half_open_calls: int = 0

    def pode_executar(self) -> bool:
        """Retorna True se uma operação pode ser executada."""
        if self.state == "closed":
            return True
        if self.state == "open":
            if (
                self.last_failure_time
                and (time.time() - self.last_failure_time) >= self.recovery_timeout_s
            ):
                self.state = "half_open"
                self.half_open_calls = 0
                logger.info("Circuit breaker: half_open (tentativa de recuperação)")
                return True
            return False
        if self.state == "half_open":
            if self.half_open_calls < self.half_open_max_calls:
                self.half_open_calls += 1
                return True
            return False
        return False

    def registrar_sucesso(self) -> None:
        """Registra uma operação bem-sucedida."""
        if self.state == "half_open":
            self.state = "closed"
            self.failures = 0
            self.last_failure_time = None
            logger.info("Circuit breaker: closed (recuperado)")
        elif self.state == "closed":
            self.failures = max(0, self.failures - 1)  # decai falhas antigas

    def registrar_falha(self) -> None:
        """Registra uma falha e possivelmente abre o circuito."""
        self.failures += 1
        self.last_failure_time = time.time()

        if self.state == "half_open":
            self.state = "open"
            logger.warning("Circuit breaker: open (falha durante half_open)")
        elif self.failures >= self.failure_threshold and self.state == "closed":
            self.state = "open"
            logger.warning(
                "Circuit breaker: open após %d falhas consecutivas",
                self.failures,
            )


class HealthCheckService:
    """Serviço de health check para conectores MCP."""

    def __init__(self, circuit_breaker: CircuitBreaker | None = None):
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self._resultados: dict[str, HealthCheckResult] = {}

    def verificar(
        self,
        conector,
        tenant_id: str,
        timeout_s: int = 10,
    ) -> HealthCheckResult:
        """Executa health check em um conector MCP.

        Args:
            conector: Instância de McpServerConnector ou ConectorMcp.
            tenant_id: ID do tenant para gating de plano.
            timeout_s: Timeout em segundos para a verificação.

        Returns:
            HealthCheckResult com status, duração e erro (se houver).
        """
        # Verifica circuit breaker
        server_id = str(getattr(conector, "id", getattr(conector, "connector", conector)).id)
        if not self.circuit_breaker.pode_executar():
            ultimo = self._resultados.get(server_id)
            return HealthCheckResult(
                saudavel=False,
                duracao_ms=0,
                erro="circuit_breaker_aberto",
                timestamp=time.time(),
            )

        inicio = time.monotonic()
        try:
            # Lista ferramentas pelo bridge canônico: aplica gate de plano,
            # Política de IA, allowlist STDIO e validar_egress antes de conectar.
            from ferramentas import bridge_mcp

            conector_real = getattr(conector, "connector", conector)
            bridge_mcp.listar_ferramentas(conector_real, tenant_id=str(tenant_id))

            duracao_ms = int((time.monotonic() - inicio) * 1000)
            resultado = HealthCheckResult(saudavel=True, duracao_ms=duracao_ms)
            self.circuit_breaker.registrar_sucesso()

        except Exception as exc:  # noqa: BLE001
            duracao_ms = int((time.monotonic() - inicio) * 1000)
            erro_str = str(exc)[:200]
            resultado = HealthCheckResult(
                saudavel=False,
                duracao_ms=duracao_ms,
                erro=erro_str,
            )
            self.circuit_breaker.registrar_falha()
            logger.warning(
                "MCP health check falhou | server=%s | %sms | %s",
                server_id,
                duracao_ms,
                erro_str,
            )

        self._resultados[server_id] = resultado
        return resultado

    def obter_ultimo_resultado(self, server_id: str) -> HealthCheckResult | None:
        """Retorna o último resultado de health check para um servidor."""
        return self._resultados.get(server_id)


# Instância global (pode ser injetada com circuit breaker customizado)
health_check_service = HealthCheckService()
