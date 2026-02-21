# ADR-004: Ollama Nativo no Host, Não no Docker

- **Status**: Accepted
- **Date**: 2026-02-21

---

## Context

O Life OS roda em um Mac Mini M4 como servidor pessoal. A stack principal (PostgreSQL, Redis, backend Python, frontend Next.js) é orquestrada via Docker Compose. Para modelos locais de LLM (Llama3, Qwen, Mistral), usamos Ollama — especificamente no agente Teaching, onde privacidade e custo zero por token são requisitos.

O problema central: **Docker Desktop no macOS não expõe o hardware de aceleração do Apple Silicon para containers**.

Containers rodam dentro de uma VM Linux gerenciada pelo Docker Desktop (via Apple Virtualization.framework). Essa VM não tem acesso direto ao Metal (API gráfica da Apple) nem ao Neural Engine do chip M4. Um container Ollama no Mac executa inferência apenas em CPU via emulação, desperdiçando o hardware que torna o M4 competitivo para modelos locais.

Nativamente no host macOS, o Ollama usa Metal para offload de camadas na GPU unificada do M4, entregando 5–6× mais tokens por segundo do que em um container no mesmo hardware.

---

## Decision

O Ollama será instalado e executado **nativamente no host macOS**, fora do Docker Compose, como daemon do sistema via `launchctl`. Containers Docker acessam o Ollama via DNS especial do Docker Desktop: `host.docker.internal:11434`.

### Instalação e gerenciamento no host

```bash
# Instalar Ollama
brew install ollama

# Iniciar como daemon (sobe automaticamente no boot)
brew services start ollama

# Verificar status
brew services list | grep ollama

# Baixar modelos usados pelo sistema
ollama pull llama3.2          # agente Teaching — 2.0 GB
ollama pull qwen2.5-coder:7b  # alternativa para código — 4.7 GB

# Verificar modelos disponíveis
ollama list
```

### Configuração do Docker Compose

A variável `OLLAMA_BASE_URL` é passada para o container do backend. O Docker Desktop resolve `host.docker.internal` para o IP do host automaticamente no macOS:

```yaml
# docker/docker-compose.yml
services:
  backend:
    build:
      context: ..
      dockerfile: docker/Dockerfile.backend
    environment:
      DATABASE_URI: "postgresql://life_os:${POSTGRES_PASSWORD}@postgres:5432/life_os"
      REDIS_URI: "redis://redis:6379/0"
      OLLAMA_BASE_URL: "http://host.docker.internal:11434" # aponta para Ollama nativo
      ANTHROPIC_API_KEY: "${ANTHROPIC_API_KEY}"
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_started
    extra_hosts:
      - "host.docker.internal:host-gateway" # necessário em Linux; no-op no macOS
```

```yaml
# .env.example
OLLAMA_BASE_URL=http://host.docker.internal:11434
```

### Configuração do agente Teaching

O YAML do agente usa `base_url` para apontar ao Ollama nativo. O `init_chat_model` repassa esse parâmetro ao cliente Ollama sem código adicional:

```yaml
# configs/agents/teaching.yaml
name: "teaching"
model:
  name: "llama3.2"
  provider: "ollama"
  temperature: 0.5
  base_url: "http://host.docker.internal:11434"
```

O código do agente não muda — `get_model(config["model"])` já recebe o `base_url` do YAML:

```python
# src/shared/models.py — sem código especial para Ollama
def get_model(model_config: dict) -> BaseChatModel:
    return init_chat_model(
        model=model_config["name"],
        model_provider=model_config["provider"],
        temperature=model_config.get("temperature", 0.3),
        base_url=model_config.get("base_url"),   # passado direto quando presente
    )
```

### Verificação de conectividade

```bash
# No host — verificar que Ollama responde
curl http://localhost:11434/api/tags

# Dentro do container backend — verificar acesso via host.docker.internal
docker compose exec backend curl http://host.docker.internal:11434/api/tags
```

### Benchmark de referência (Mac Mini M4, 16 GB)

| Cenário                          | Tokens/s (llama3.2 3B) |
| -------------------------------- | ---------------------- |
| Ollama nativo no host (Metal)    | ~35 t/s                |
| Ollama em container Docker (CPU) | ~6 t/s                 |
| Fator de degradação              | **5.8×**               |

A diferença torna o chat inaceitável no container: uma resposta de 200 tokens leva ~5s nativo vs ~33s em Docker.

---

## Alternatives Considered

### 1. Ollama dentro do Docker Compose

Adicionar um serviço `ollama` ao `docker-compose.yml` com a imagem oficial:

```yaml
# abordagem rejeitada
services:
  ollama:
    image: ollama/ollama:latest
    volumes:
      - ollama_data:/root/.ollama
    ports:
      - "11434:11434"

  backend:
    environment:
      OLLAMA_BASE_URL: "http://ollama:11434" # serviço interno na rede Docker
```

**Razão para rejeição**: No macOS com Docker Desktop, o container `ollama` roda dentro da VM Linux sem acesso ao Metal ou ao Neural Engine do Apple Silicon. A inferência cai para CPU pura (~6 t/s para llama3.2 3B), tornando o agente Teaching inutilizável em tempo real. O ganho operacional de ter tudo no Docker Compose não compensa a degradação de 5–6× no desempenho. Em Linux com GPU NVIDIA e `nvidia-container-toolkit`, esta alternativa seria viável — mas o hardware disponível é Mac Mini M4.

---

### 2. Não usar modelos locais (apenas APIs remotas)

Eliminar o Ollama completamente e usar apenas Anthropic e OpenAI para todos os agentes:

```yaml
# configs/agents/teaching.yaml — sem Ollama
model:
  name: "claude-haiku-4-5"
  provider: "anthropic"
  temperature: 0.5
```

**Razão para rejeição**: Modelos locais são requisito para dois casos de uso específicos:

1. **Privacidade**: sessões de prática de inglês contêm dados pessoais (erros gramaticais, nível de fluência, contexto de vida) que o usuário pode preferir não enviar para APIs externas
2. **Custo zero por sessão**: o agente Teaching é o mais frequentemente invocado (sessões diárias de vocabulário). Com Claude Haiku a ~$0.25/1M tokens de input, 20 sessões de revisão/mês com contexto de vocabulário acumulado geram custo não-nulo desnecessário quando um modelo local resolve o mesmo problema

O servidor pessoal deve funcionar offline sem custo de API para tarefas de baixa complexidade.

---

### 3. Servidor remoto de inferência (RunPod, Replicate, Together AI)

Usar um serviço de inferência de modelos open-source hospedado remotamente:

```yaml
# configs/agents/teaching.yaml — servidor remoto hipotético
model:
  name: "meta-llama/Llama-3.2-3B-Instruct"
  provider: "openai" # API compatível com OpenAI
  base_url: "https://api.together.xyz/v1"
  temperature: 0.5
```

**Razão para rejeição**: Introduz dependência de internet e de um serviço pago para funcionalidade que pode rodar localmente com desempenho superior. O Mac Mini M4 com 16 GB de memória unificada roda llama3.2 3B inteiramente em memória com Metal — latência de primeira resposta <1s. Servidores remotos adicionam ~200–500ms de latência de rede além do tempo de inferência, reintroduzem custo por token e falham quando a internet está indisponível. A premissa do servidor pessoal é justamente autonomia e baixo custo operacional.

---

## Consequences

### Positivas

- **Desempenho máximo no M4**: Metal + Neural Engine entregam 35+ t/s para modelos de 3B parâmetros — respostas de 200 tokens em ~6s, viabilizando chat em tempo real
- **Custo zero por sessão de Teaching**: nenhum token cobrado para as sessões diárias de vocabulário e gramática
- **Privacidade por padrão**: dados de sessões de estudo não saem do dispositivo
- **Independência de internet**: o agente Teaching funciona offline; apenas agentes que usam Anthropic/OpenAI requerem conectividade
- **Isolamento de falhas**: se o Docker Compose cair, o Ollama continua disponível no host; a dependência é unidirecional (backend → Ollama, nunca o contrário)
- **Atualização independente**: modelos e versão do Ollama são gerenciados separadamente do ciclo de deploy dos containers via `ollama pull` e `brew upgrade ollama`

### Negativas

- **Estado fora do Docker**: os modelos baixados ficam em `~/.ollama/models/` no host, fora do controle do Docker Compose — quebra o princípio de infraestrutura 100% containerizada; trade-off aceito conscientemente
- **`host.docker.internal` é macOS/Windows only**: em Linux puro, este hostname não existe; a configuração requer `--add-host=host-gateway` ou IP estático do host — documentado como requisito para eventual migração de plataforma
- **Modelos não são provisionados automaticamente**: `ollama pull llama3.2` precisa ser executado manualmente no host antes do primeiro uso; não há mecanismo declarativo equivalente ao `docker compose pull` — mitigado com script `scripts/setup-ollama.sh` que baixa todos os modelos necessários
- **Sem health check nativo no Docker Compose**: o Compose não consegue verificar se o Ollama está saudável antes de iniciar o backend; mitigado com retry logic no `get_model()` e health check no endpoint `/health` da API
