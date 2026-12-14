# TRACE: 008-alta-coesao-baixo-acoplamento | Configuracao do ambiente de desenvolvimento. | sha256:8eee2f89
"""Configuracao do ambiente de desenvolvimento."""

from .base import *  # noqa: F401,F403

DEBUG = True

# ``base.py`` decide CACHES no momento do import, antes desta sobrescrita de
# DEBUG. Com ``DEBUG=False`` no .env o dev/teste herdaria Redis e falharia sem
# um servidor Redis local. Em desenvolvimento o cache é sempre locmem.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}
LOG_CONTEUDO_CONVERSA = True  # item 32: conteudo em log so em dev

# Sem Redis/Celery worker em desenvolvimento: tarefas rodam sincronas
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

# Configuracao de e-mail para desenvolvimento/teste
# Usa backend de memoria (locmem) para nao exigir servidor SMTP real
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
DEFAULT_FROM_EMAIL = "noreply@harness-base-pme.local"

# WhiteNoise procura os arquivos pelos finders do Django em vez de exigir
# collectstatic a cada mudanca (T172). O backend de STORAGES e o de producao.
WHITENOISE_USE_FINDERS = True


class ReadableFormatter(logging.Formatter):
    """Formatter legivel para desenvolvimento com cores e estrutura."""

    # Cores ANSI
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    GRAY = "\033[90m"

    LEVEL_COLORS = {
        "DEBUG": GRAY,
        "INFO": GREEN,
        "WARNING": YELLOW,
        "ERROR": RED,
        "CRITICAL": RED + BOLD,
    }

    ICONS = {
        "session": "\U0001f4ac",  # speech balloon
        "llm": "\U0001f916",  # robot
        "tool": "\U0001f527",  # wrench
        "rag": "\U0001f4da",  # books
        "http": "\U0001f310",  # globe
        "celery": "\U0001f9ea",  # test tube
        "error": "\u274c",  # cross
        "ok": "\u2705",  # check
    }

    def format(self, record: logging.LogRecord) -> str:
        level = record.levelname
        color = self.LEVEL_COLORS.get(level, self.RESET)
        ts = self.formatTime(record, "%H:%M:%S")
        logger_name = record.name

        # Determinar categoria
        icon = ""
        category_color = self.RESET
        if "react_loop" in logger_name or "agente_runtime" in logger_name:
            icon = self.ICONS["session"]
            category_color = self.CYAN
        elif "httpx" in logger_name or "http" in logger_name.lower():
            icon = self.ICONS["http"]
            category_color = self.GRAY
        elif "celery" in logger_name:
            icon = self.ICONS["celery"]
            category_color = self.MAGENTA
        elif "rag" in logger_name:
            icon = self.ICONS["rag"]
            category_color = self.BLUE
        elif "ferramenta" in logger_name or "toolbus" in logger_name:
            icon = self.ICONS["tool"]
            category_color = self.YELLOW

        msg = record.getMessage()

        # Formatar mensagens especificas
        if "HTTP Request:" in msg:
            return self._format_http(ts, msg)
        if "Sessao" in msg and "finalizada" in msg:
            return self._format_session_end(ts, msg)
        if "Task" in msg and "succeeded" in msg:
            return self._format_celery_task(ts, msg)
        if "Falha" in msg or "ERROR" in level:
            return self._format_error(ts, color, icon, msg)

        # Formato padrao
        prefix = f"{self.DIM}{ts}{self.RESET} {icon} {category_color}{logger_name}{self.RESET}"
        return f"{prefix} {msg}"

    def _format_http(self, ts, msg):
        """Formata logs HTTP de forma compacta."""
        # Extrair metodo, URL, status
        try:
            parts = msg.split('"')
            method_url = parts[1] if len(parts) > 1 else ""
            status = parts[2].strip().split()[0] if len(parts) > 2 else ""
            method, url = method_url.split(" ", 1) if " " in method_url else ("", method_url)

            # Simplificar URL
            if "/chat/" in url:
                url = "/chat/..."
            elif len(url) > 40:
                url = url[:37] + "..."

            # Cor por status
            status_color = self.GREEN
            if status.startswith("4") or status.startswith("5"):
                status_color = self.RED
            elif status.startswith("3"):
                status_color = self.YELLOW

            return f"{self.DIM}{ts}{self.RESET} {self.ICONS['http']} {self.GRAY}{method}{self.RESET} {url} {status_color}{status}{self.RESET}"
        except Exception:
            return f"{self.DIM}{ts}{self.RESET} {self.GRAY}{msg}{self.RESET}"

    def _format_session_end(self, ts, msg):
        """Formata fim de sessao com destaque."""
        status_color = self.GREEN
        if "FAILED" in msg:
            status_color = self.RED
        elif "WAITING" in msg:
            status_color = self.YELLOW

        return f"{self.DIM}{ts}{self.RESET} {self.ICONS['session']} {status_color}Sessao{self.RESET} {msg}"

    def _format_celery_task(self, ts, msg):
        """Formata task Celery de forma compacta."""
        return f"{self.DIM}{ts}{self.RESET} {self.ICONS['celery']} {self.MAGENTA}celery{self.RESET} {self.GRAY}{msg}{self.RESET}"

    def _format_error(self, ts, color, icon, msg):
        """Formata erros com destaque."""
        return f"{self.DIM}{ts}{self.RESET} {self.ICONS['error']} {color}{msg}{self.RESET}"


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "readable": {"()": ReadableFormatter},
        "json": {"()": "harness_base_pme.settings.base.JSONFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "readable",
        }
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    # Reduzir ruido de libs externas
    "loggers": {
        "httpx": {"level": "WARNING"},
        "httpx2": {"level": "WARNING"},
        "httpcore": {"level": "WARNING"},
        "openai._base_client": {"level": "WARNING"},
        "urllib3": {"level": "WARNING"},
        "django.server": {"level": "WARNING"},
        "django.request": {"level": "INFO"},
        "django.db.backends": {"level": "WARNING"},
        "celery.app.trace": {"level": "WARNING"},
    },
}
