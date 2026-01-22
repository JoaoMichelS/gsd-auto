# Auto-GSD - Guia de Configuração e Setup

Este guia detalha todos os passos necessários para configurar e executar o Auto-GSD.

## Sumário

1. [Pré-requisitos](#pré-requisitos)
2. [Instalação](#instalação)
3. [Configuração](#configuração)
4. [Setup do Docker](#setup-do-docker)
5. [Ferramentas CLI](#ferramentas-cli)
6. [Verificação](#verificação)
7. [Uso Básico](#uso-básico)
8. [Solução de Problemas](#solução-de-problemas)

---

## Pré-requisitos

### Sistema Operacional

- Linux (testado em Ubuntu 22.04+, WSL2)
- macOS 12+
- Windows com WSL2

### Software Necessário

| Software | Versão Mínima | Verificar |
|----------|---------------|-----------|
| Python | 3.11+ | `python --version` |
| pip | 23.0+ | `pip --version` |
| Docker | 24.0+ | `docker --version` |
| Node.js | 18.0+ | `node --version` |
| Git | 2.30+ | `git --version` |

### Ferramentas CLI (assinaturas necessárias)

| Ferramenta | Propósito | Verificar |
|------------|-----------|-----------|
| Claude Code CLI | Routing, QA, Coding | `claude --version` |
| Gemini CLI | Design Agent | `gemini --version` |

---

## Instalação

### Passo 1: Clonar o Repositório

```bash
git clone <repo-url> auto-gsd
cd auto-gsd
```

### Passo 2: Criar Ambiente Virtual

```bash
# Criar venv
python -m venv .venv

# Ativar no Linux/macOS
source .venv/bin/activate

# Ativar no Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
```

### Passo 3: Instalar Dependências

```bash
# Instalação básica
pip install -e .

# Instalação com ferramentas de desenvolvimento
pip install -e ".[dev]"
```

### Passo 4: Verificar Instalação

```bash
# Deve importar sem erros
python -c "from auto_gsd import get_settings; print(get_settings().to_dict())"
```

---

## Configuração

### Variáveis de Ambiente

O Auto-GSD usa o prefixo `AUTO_GSD_` para todas as variáveis de ambiente.

Crie um arquivo `.env` na raiz do projeto:

```bash
# .env

# Configurações Gerais
AUTO_GSD_DEBUG=false
AUTO_GSD_LOG_LEVEL=INFO

# Timeouts (em segundos)
AUTO_GSD_CLI_TIMEOUT_SECONDS=300    # 5 minutos para CLI do Claude/Gemini
AUTO_GSD_API_TIMEOUT_SECONDS=30     # 30 segundos para APIs

# Retry (para falhas transientes)
AUTO_GSD_MAX_RETRIES=3              # Máximo de tentativas
AUTO_GSD_RETRY_BASE_DELAY=1.0       # Delay base em segundos

# Caminhos
AUTO_GSD_PLANNING_DIR=.planning     # Diretório de estado
AUTO_GSD_GSD_PATH=/path/to/js-gsd   # Caminho do JS GSD (opcional)
```

### Arquivo config.json (Alternativa)

```json
{
  "debug": false,
  "log_level": "INFO",
  "cli_timeout_seconds": 300,
  "api_timeout_seconds": 30,
  "max_retries": 3,
  "retry_base_delay": 1.0,
  "planning_dir": ".planning"
}
```

### Prioridade de Configuração

1. **Variáveis de ambiente** (maior prioridade)
2. **Arquivo .env**
3. **Arquivo config.json** (menor prioridade)

### Tabela de Configurações

| Variável | Tipo | Padrão | Descrição |
|----------|------|--------|-----------|
| `AUTO_GSD_DEBUG` | bool | `false` | Modo debug com logs verbosos |
| `AUTO_GSD_LOG_LEVEL` | str | `INFO` | Nível de log (DEBUG, INFO, WARNING, ERROR, CRITICAL) |
| `AUTO_GSD_CLI_TIMEOUT_SECONDS` | int | `300` | Timeout para subprocessos CLI (1-3600s) |
| `AUTO_GSD_API_TIMEOUT_SECONDS` | int | `30` | Timeout para chamadas de API (1-300s) |
| `AUTO_GSD_MAX_RETRIES` | int | `3` | Tentativas máximas para erros transientes (0-10) |
| `AUTO_GSD_RETRY_BASE_DELAY` | float | `1.0` | Delay base para backoff exponencial (0.1-60s) |
| `AUTO_GSD_PLANNING_DIR` | path | `.planning` | Diretório para arquivos de estado |
| `AUTO_GSD_GSD_PATH` | path | `null` | Caminho para instalação do JS GSD |

---

## Setup do Docker

O Docker é **obrigatório** para execução segura de testes (sandbox).

### Passo 1: Instalar Docker

**Ubuntu/Debian:**
```bash
# Adicionar repositório oficial
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Adicionar usuário ao grupo docker (evita sudo)
sudo usermod -aG docker $USER

# Relogar para aplicar mudanças
newgrp docker
```

**macOS:**
```bash
# Via Homebrew
brew install --cask docker

# Iniciar Docker Desktop
open /Applications/Docker.app
```

**Windows (WSL2):**
```powershell
# Instalar Docker Desktop com backend WSL2
# Download: https://www.docker.com/products/docker-desktop
```

### Passo 2: Verificar Docker

```bash
# Verificar daemon rodando
docker info

# Testar execução de container
docker run --rm hello-world
```

### Passo 3: Baixar Imagem Base

```bash
# Imagem usada pelo sandbox (pré-baixar para evitar delays)
docker pull python:3.12-slim
```

### Configurações do Sandbox

O sandbox usa as seguintes configurações de segurança por padrão:

| Recurso | Limite | Propósito |
|---------|--------|-----------|
| Memória | 512MB | Previne ataques OOM |
| CPU | 50% | Previne monopolização |
| PIDs | 100 | Previne fork bombs |
| Rede | none | Previne exfiltração de dados |
| Filesystem | read-only | Previne persistência |

---

## Ferramentas CLI

### Claude Code CLI

O Claude Code CLI é usado para task routing, QA, e coding.

**Instalação:**
```bash
# Via npm (requer assinatura Claude)
npm install -g @anthropic-ai/claude-code
```

**Verificação:**
```bash
claude --version
claude --help
```

**Configuração:**
```bash
# Login (abre browser para autenticação)
claude auth login
```

### Gemini CLI

O Gemini CLI é usado pelo Design Agent para raciocínio visual.

**Instalação:**
```bash
# Via npm (requer conta Google AI)
npm install -g @anthropic-ai/gemini
# OU via Python
pip install gemini-cli
```

**Verificação:**
```bash
gemini --version
gemini --help
```

**Configuração:**
```bash
# Configurar API key
export GOOGLE_API_KEY=your-api-key

# OU via arquivo de config
gemini auth login
```

### JS GSD (Opcional)

O JS GSD original é necessário apenas se você usar a integração com o sistema GSD existente.

**Instalação:**
```bash
# Clonar repositório
git clone https://github.com/glittercowboy/get-shit-done /path/to/js-gsd
cd /path/to/js-gsd
npm install

# Configurar caminho
export AUTO_GSD_GSD_PATH=/path/to/js-gsd
```

---

## Verificação

### Verificar Todas as Dependências

Execute o script de verificação:

```bash
# Criar script de verificação
cat > check_setup.py << 'EOF'
#!/usr/bin/env python
"""Verificação de setup do Auto-GSD."""

import subprocess
import sys

def check_command(cmd: list[str], name: str) -> bool:
    """Verifica se um comando está disponível."""
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=10)
        print(f"✓ {name}: OK")
        return True
    except FileNotFoundError:
        print(f"✗ {name}: NÃO ENCONTRADO")
        return False
    except subprocess.TimeoutExpired:
        print(f"✗ {name}: TIMEOUT")
        return False

def check_import(module: str) -> bool:
    """Verifica se um módulo pode ser importado."""
    try:
        __import__(module)
        print(f"✓ {module}: OK")
        return True
    except ImportError as e:
        print(f"✗ {module}: {e}")
        return False

def main():
    print("=" * 50)
    print("Auto-GSD Setup Verification")
    print("=" * 50)

    print("\n[1] Verificando comandos do sistema...")
    checks = [
        (["python", "--version"], "Python"),
        (["docker", "--version"], "Docker"),
        (["node", "--version"], "Node.js"),
        (["git", "--version"], "Git"),
    ]

    cli_checks = [
        (["claude", "--version"], "Claude CLI"),
        (["gemini", "--version"], "Gemini CLI"),
    ]

    all_ok = True
    for cmd, name in checks:
        if not check_command(cmd, name):
            all_ok = False

    print("\n[2] Verificando CLIs de LLM (opcional)...")
    for cmd, name in cli_checks:
        check_command(cmd, name)  # Não falha se não encontrar

    print("\n[3] Verificando módulos Python...")
    modules = [
        "auto_gsd",
        "pydantic",
        "pydantic_settings",
        "anyio",
        "docker",
        "statemachine",
    ]
    for mod in modules:
        if not check_import(mod):
            all_ok = False

    print("\n[4] Verificando Docker daemon...")
    try:
        result = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            timeout=10
        )
        if result.returncode == 0:
            print("✓ Docker daemon: RODANDO")
        else:
            print("✗ Docker daemon: NÃO RODANDO")
            all_ok = False
    except Exception as e:
        print(f"✗ Docker daemon: {e}")
        all_ok = False

    print("\n" + "=" * 50)
    if all_ok:
        print("✓ Setup completo! Pronto para usar.")
        sys.exit(0)
    else:
        print("✗ Alguns componentes faltando. Verifique acima.")
        sys.exit(1)

if __name__ == "__main__":
    main()
EOF

# Executar verificação
python check_setup.py
```

### Executar Testes

```bash
# Todos os testes
pytest

# Com cobertura
pytest --cov=auto_gsd

# Testes específicos
pytest tests/test_config.py -v

# Testes do sandbox (requer Docker)
pytest tests/test_sandbox.py -v
```

---

## Uso Básico

### Exemplo: Configuração

```python
from auto_gsd import get_settings, clear_settings_cache

# Obter configurações (singleton)
settings = get_settings()
print(settings.to_dict())

# Recarregar após mudança de env vars
import os
os.environ["AUTO_GSD_DEBUG"] = "true"
clear_settings_cache()
settings = get_settings()
print(settings.debug)  # True
```

### Exemplo: Logging com Correlation ID

```python
from auto_gsd import get_logger, set_correlation_id

# Definir correlation ID para rastreamento
set_correlation_id("task-123")

# Logger com JSON estruturado
logger = get_logger(__name__)
logger.info("Iniciando tarefa", task_id="task-123", phase="routing")
```

### Exemplo: Retry com Backoff

```python
from auto_gsd import retry_with_backoff
from auto_gsd.exceptions import TransientError

@retry_with_backoff(max_retries=3)
async def call_api():
    # Se falhar com TransientError, faz retry automático
    response = await make_request()
    if response.status == 503:
        raise TransientError("Service unavailable")
    return response
```

### Exemplo: Claude CLI

```python
from auto_gsd import ClaudeCLIWrapper

async def main():
    wrapper = ClaudeCLIWrapper()

    result = await wrapper.execute(
        prompt="Explique o que este código faz",
        context_files=["src/main.py"],
        model="haiku"  # ou "sonnet", "opus"
    )

    print(result.content)
    print(f"Tokens: {result.token_usage}")
```

### Exemplo: Sandbox Execution

```python
from auto_gsd import DockerSandbox, ContainerConfig

async def run_tests():
    config = ContainerConfig(
        image="python:3.12-slim",
        mem_limit="256m",
        timeout_seconds=60
    )

    sandbox = DockerSandbox(config)

    result = await sandbox.run(
        command="pytest tests/ -v",
        workdir="/app",
        mounts={"/path/to/project": "/app"}
    )

    print(f"Exit code: {result.exit_code}")
    print(f"Output: {result.stdout}")
    print(f"Duration: {result.duration_ms}ms")
```

---

## Solução de Problemas

### Docker: Permission Denied

```bash
# Erro: permission denied while trying to connect to Docker daemon
# Solução: Adicionar usuário ao grupo docker
sudo usermod -aG docker $USER
newgrp docker
```

### Claude CLI: Autenticação

```bash
# Erro: Not authenticated
# Solução: Fazer login
claude auth login

# Se persistir, verificar token
claude auth status
```

### Gemini CLI: API Key

```bash
# Erro: API key not found
# Solução: Configurar variável de ambiente
export GOOGLE_API_KEY=your-key-here

# Ou usar arquivo de configuração
gemini config set api_key YOUR_KEY
```

### Import Error: auto_gsd

```bash
# Erro: ModuleNotFoundError: No module named 'auto_gsd'
# Solução: Instalar em modo editável
pip install -e .

# Verificar instalação
pip show auto-gsd
```

### Testes do Sandbox Falhando

```bash
# Erro: docker.errors.DockerException
# Verificar:

# 1. Docker está rodando?
docker info

# 2. Imagem existe?
docker pull python:3.12-slim

# 3. Permissões?
docker run --rm hello-world
```

### Timeout em CLI

```bash
# Se operações demoram muito, aumentar timeout
export AUTO_GSD_CLI_TIMEOUT_SECONDS=600  # 10 minutos
```

---

## Estrutura do Projeto

```
auto-gsd/
├── src/
│   └── auto_gsd/
│       ├── __init__.py          # Exports públicos
│       ├── config.py            # Configuração (pydantic-settings)
│       ├── logging.py           # JSON logging estruturado
│       ├── context.py           # Correlation ID tracking
│       ├── exceptions.py        # TransientError, PermanentError
│       ├── retry.py             # Retry decorator com backoff
│       ├── error_classifier.py  # Classificação de erros
│       ├── state.py             # Persistência de estado
│       ├── checkpoint.py        # Checkpointing e rollback
│       ├── protocol.py          # Protocolo JS GSD
│       ├── gsd_wrapper.py       # Wrapper do JS GSD
│       ├── claude_cli.py        # Claude Code CLI wrapper
│       ├── gemini_cli.py        # Gemini CLI wrapper
│       ├── prompt_template.py   # Templates de prompt
│       ├── queue.py             # Task queue com prioridade
│       ├── tracing.py           # Tracing de operações
│       ├── router.py            # Task router
│       ├── orchestrator.py      # FSM de orquestração
│       ├── validation.py        # Validation gates
│       ├── qa_agent.py          # QA agent
│       ├── feedback.py          # Feedback loops
│       ├── escalation.py        # Escalação humana
│       ├── design_spec.py       # Design specifications
│       ├── design_agent.py      # Gemini Design Agent
│       ├── design_handoff.py    # Design-to-coder handoff
│       ├── sandbox.py           # Docker sandbox
│       ├── async_sandbox.py     # Async sandbox wrapper
│       └── metrics.py           # Métricas por agente
├── tests/                       # Testes (779 testes)
├── .planning/                   # Estado do projeto GSD
├── pyproject.toml               # Configuração do projeto
├── .env                         # Variáveis de ambiente (não commitado)
├── config.json                  # Configuração opcional
└── README.md                    # Documentação básica
```

---

## Referências

- [Documentação Pydantic Settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
- [Documentação Docker SDK for Python](https://docker-py.readthedocs.io/)
- [Documentação anyio](https://anyio.readthedocs.io/)
- [Claude Code CLI](https://docs.anthropic.com/claude-code)
- [Gemini CLI](https://cloud.google.com/vertex-ai/docs/generative-ai/gemini-cli)

---

*Guia criado: 2026-01-22*
*Versão: v1.0*
