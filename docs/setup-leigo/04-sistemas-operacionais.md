# Sistema operacional e particularidades

Este guia considera as diferenças entre Windows, macOS e Linux para instalar e rodar o Harness Base PME sem quebrar o fluxo de setup.

## Recomendação geral

- Linux: melhor experiência para desenvolvimento completo
- macOS: bom para desenvolvimento local com Docker Desktop
- Windows: recomendado usar WSL2 + Ubuntu LTS

> Se você usa Windows e quer evitar problemas, a melhor opção é instalar o WSL2 e seguir os comandos de Linux dentro do Ubuntu.

## 1) Linux

### Dependências

```bash
sudo apt update
sudo apt install -y python3.13 python3.13-venv git curl wget docker.io
```

### Instalar uv

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.cargo/env
```

### Docker

```bash
sudo systemctl enable docker
sudo systemctl start docker
sudo usermod -aG docker $USER
```

> Feche e abra o terminal depois para que o grupo do Docker seja aplicado.

## 2) macOS

### Dependências

Com Homebrew:

```bash
brew install python@3.13 git uv docker
```

Inicie o Docker Desktop depois da instalação.

### Verificar

```bash
python3 --version
uv --version
docker --version
```

## 3) Windows

### Melhor caminho recomendado

Use WSL2 + Ubuntu LTS.

```bash
wsl --install
```

Depois abra o Ubuntu e rode:

```bash
sudo apt update
sudo apt install -y python3.13 python3.13-venv git curl wget docker.io
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.cargo/env
```

Se preferir instalar o Docker no Windows, use Docker Desktop com WSL2 backend.

> O fluxo do projeto foi pensado para bash. Em Windows puro, o ideal é usar WSL2 ou Git Bash.

### Alternativa nativa (sem WSL2) — item 14

Para quem prefere rodar direto no Windows:

1. Instale o [uv](https://docs.astral.sh/uv/getting-started/installation/) — no
   PowerShell:
   `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`.
2. Clone o repositório e rode no prompt de comando (`cmd`):

```bat
scripts\iniciar.bat
```

O script (CRLF, sem acentos) confere o `uv`, cria o `.env` a partir do
`.env.example` (padrão SQLite em `data\harness_dev.sqlite3`, dentro do projeto e
fora do git), instala as dependências, cria o diretório `data\`, aplica as
migrações, cria o super admin `demo` / `admin123` só na primeira vez, sobe o
servidor em `http://127.0.0.1:8000/login/` e abre o navegador.

> O modo dev nativo não precisa de Docker. O modo full (PostgreSQL+EpochDB)
> continua exigindo WSL2 ou Docker Desktop.

## 4) Clonando o projeto

```bash
git clone <url-do-repositorio>
cd <nome-do-repositorio>
```

## 5) Modo dev (simples)

```bash
bash scripts/setup_leigo.sh 1
```

### O que é usado

- Python 3.13+
- `uv`
- SQLite local
- sem serviços extras

## 6) Modo full (completo)

```bash
docker --version
bash scripts/setup_leigo.sh 2
```

### O que é usado

- PostgreSQL
- Redis
- EpochDB (banco único do RAG)
- DuckDB
- Phoenix

## 7) Iniciar a aplicação

```bash
uv run python manage.py runserver 127.0.0.1:8000
```

Acesse:

- http://127.0.0.1:8000/
- http://127.0.0.1:8000/admin/

## 8) Super admin

Durante a instalação, o sistema pede usuário, e-mail e senha.

> Guarde essas informações em local seguro. Não existe recuperação automática.

## 9) Dicas práticas

- Linux/macOS: script bash completo funciona melhor
- Windows: use WSL2 para evitar erros de PATH, Docker e permissões
- Full mode: exige Docker funcional; a stack sobe via Docker Compose (PostgreSQL/Redis/EpochDB/Phoenix ficam na rede interna do Compose). Para acesso local às portas, use o overlay de dev (`docker-compose.dev.yml`)
- Dev mode: é a escolha mais simples para quem quer começar sem complicação

## 10) Resumo rápido

### Windows

Nativo (sem WSL2), depois de instalar o uv:

```bat
scripts\iniciar.bat
```

Com WSL2:

```bash
wsl --install
# depois no Ubuntu:
cd <nome-do-repositorio>
bash scripts/setup_leigo.sh 1
```

### macOS

```bash
brew install python@3.13 git uv docker
# iniciar Docker Desktop
cd <nome-do-repositorio>
bash scripts/setup_leigo.sh 1
```

### Linux

```bash
sudo apt update
sudo apt install -y python3.13 git docker
curl -LsSf https://astral.sh/uv/install.sh | sh
cd <nome-do-repositorio>
bash scripts/setup_leigo.sh 1
```
