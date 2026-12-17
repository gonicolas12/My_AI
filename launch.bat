@echo off
chcp 65001 >nul
REM ====================================
REM My Personal AI - Lanceur
REM ====================================

REM Configuration des couleurs ANSI (Orange)
for /F "delims=#" %%E in ('"prompt #$E# & for %%E in (1) do rem"') do set "ESC=%%E"
set "ORANGE=%ESC%[38;2;255;136;0m"
set "WHITE=%ESC%[97m"
set "RESET=%ESC%[0m"
set "BOLD=%ESC%[1m"

echo.
echo %ORANGE%%BOLD%    __  ___          ___    ____ %RESET%
echo %ORANGE%%BOLD%   /  ^|/  /_  __    /   ^|  /  _/ %RESET%
echo %ORANGE%%BOLD%  / /^|_/ / / / /   / /^| ^|  / /   %RESET%
echo %ORANGE%%BOLD% / /  / / /_/ /   / ___ ^|_/ /    %RESET%
echo %ORANGE%%BOLD%/_/  /_/\__, /___/_/  ^|_/___/   %RESET%
echo %ORANGE%%BOLD%       /____/                  %RESET%
echo.
echo %ORANGE%====================================%RESET%
echo %BOLD%           Version 9.4.0%RESET%
echo %ORANGE%====================================%RESET%
echo.

REM Verifier Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python non trouve. Installez Python depuis python.org
    pause
    exit /b 1
)

REM Activer l'environnement virtuel s'il existe
if exist "venv\Scripts\activate.bat" (
    echo [INFO] Activation environnement virtuel...
    call venv\Scripts\activate.bat
    echo [OK] Environnement virtuel active
) else (
    echo [INFO] Mode installation globale
)

REM Python 3.11 a 3.14 (cf. utils/python_version.py). En 3.10 et avant,
REM Pillow 13, websockets 17 et PyMuPDF 2 ne s'installent plus ; en 3.15,
REM onnxruntime (chromadb, faster-whisper) n'a pas encore de version pour lui.
REM Un Python sans le correctif de securite de sa branche (3.14.10 pour la 3.14)
REM est signale par launch_unified.py, lance plus bas : simple avertissement.
for /f "usebackq delims=" %%V in (`python -c "import sys; print(*sys.version_info[:2], sep='.')"`) do set "PYVER=%%V"
python -c "import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] <= (3, 14) else 1)"
if %errorlevel% neq 0 (
    echo [ERROR] Python %PYVER% detecte : My_AI demande Python 3.11 a 3.14.
    echo [AIDE]  Installez Python 3.14.10 ou plus recent depuis python.org, puis relancez ce script.
    echo         Avec un venv\ : recreez-le avec ce Python, puis
    echo         pip install -r requirements.txt
    pause
    exit /b 1
)

REM Verifier/installer dependances critiques
REM "python -m pip" : dans le Python qui lance My_AI (pip.exe peut etre celui
REM d'un autre Python) ; --user hors venv seulement (refuse dans un venv).
REM "if errorlevel 1" dans le bloc : %errorlevel% y vaudrait encore le code
REM du test d'import, lu avant l'installation.
echo [INFO] Verification des dependances...
python -c "import click, yaml, rich" 2>nul
if %errorlevel% neq 0 (
    echo [INFO] Installation des dependances critiques...
    if defined VIRTUAL_ENV (
        python -m pip install click pyyaml rich
    ) else (
        python -m pip install --user click pyyaml rich
    )
    if errorlevel 1 (
        echo [ERROR] Echec installation dependances
        pause
        exit /b 1
    )
)

REM Menu de choix
:menu
echo.
echo %WHITE%%BOLD%Que voulez-vous faire ?%RESET%
echo.
echo 1. Interface Graphique Moderne
echo 2. Benchmark mémoire vectorielle
echo 3. Benchmark 10M tokens
echo 4. RAG Pipeline Test
echo 5. Test des imports
echo.
set /p choice="%WHITE%%BOLD%Votre choix (1-5, ou Entree pour l'interface graphique): %RESET%"

if "%choice%"=="" set choice=1
if "%choice%"=="1" goto ultra
if "%choice%"=="2" goto benchmark
if "%choice%"=="3" goto benchmark_10m
if "%choice%"=="4" goto rag_pipeline
if "%choice%"=="5" goto test_imports

REM Gestion des choix invalides
echo.
echo [ERROR] Choix invalide : "%choice%"
echo Veuillez choisir un numero entre 1 et 5.
goto menu

:ultra
echo.
echo [INFO] Lancement Interface (CustomAI avec 10M tokens)...
echo [CONFIG] Configuration activee
echo.
echo %ORANGE%====================================%RESET%
echo.
python launch_unified.py
goto end

:benchmark
echo [INFO] Benchmark mémoire vectorielle...
python tests/test_real_1m_tokens.py
goto end

:benchmark_10m
echo [INFO] Benchmark 10M tokens...
python tests/benchmark_10m_tokens.py
goto end

:rag_pipeline
echo [INFO] RAG Pipeline Test...
python tests/rag_pipeline.py
goto end

:test_imports
echo [INFO] Test de tous les imports...
python tests/test_imports.py
goto end

:end
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Une erreur s'est produite
    echo [AIDE] Essayez: python main.py
    pause
)
echo.
echo Au revoir !
pause
