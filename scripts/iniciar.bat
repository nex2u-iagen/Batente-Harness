@echo off
setlocal
cd /d "%~dp0\.."

echo ============================================
echo  Harness Base PME - iniciar (Windows nativo)
echo ============================================

rem [1/5] Confere o uv
where uv >nul 2>nul
if errorlevel 1 (
  echo [ERRO] uv nao encontrado. Instale: https://docs.astral.sh/uv/
  exit /b 1
)

rem [2/5] Cria .env a partir do modelo (padrao SQLite local em data\)
if not exist ".env" (
  if not exist ".env.example" (
    echo [ERRO] .env.example nao encontrado.
    exit /b 1
  )
  copy /y ".env.example" ".env" >nul
  echo [2/5] .env criado a partir de .env.example (padrao SQLite).
) else (
  echo [2/5] .env ja existe - mantido.
)

rem [3/5] Dependencias
echo [3/5] Sincronizando dependencias (uv sync)...
uv sync
if errorlevel 1 (
  echo [ERRO] falha no uv sync.
  exit /b 1
)

rem [4/5] Banco: diretorio de estado runtime + migracoes
if not exist "data" mkdir "data"
echo [4/5] Aplicando migracoes...
uv run python manage.py migrate
if errorlevel 1 (
  echo [ERRO] falha nas migracoes.
  exit /b 1
)

rem Super admin unico: cria demo/admin123 so se nao existir nenhum
uv run python manage.py shell -c "from django.contrib.auth import get_user_model; print('yes' if get_user_model().objects.filter(is_superuser=True).exists() else 'no')" | findstr /c:"yes" >nul
if errorlevel 1 (
  echo       Criando super admin demo / admin123...
  set DJANGO_SUPERUSER_USERNAME=demo
  set DJANGO_SUPERUSER_EMAIL=demo@localhost
  set DJANGO_SUPERUSER_PASSWORD=admin123
  uv run python manage.py createsuperuser --noinput >nul 2>nul
  uv run python manage.py shell -c "from django.contrib.auth import get_user_model; from multi_tenant.onboarding import provisionar_tenant; u=get_user_model().objects.get(username='demo'); provisionar_tenant(nome='Empresa Demo', admin_usuario=u, nome_departamento='Geral'); print('Tenant provisionado.')"
) else (
  echo       Super admin ja existe.
)

rem [5/5] Servidor + navegador
echo [5/5] Servidor em http://127.0.0.1:8000/login/ (Ctrl+C para parar)...
start "" "http://127.0.0.1:8000/login/"
uv run python manage.py runserver 127.0.0.1:8000
endlocal
