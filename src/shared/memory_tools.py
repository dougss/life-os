"""Shared memory tools — cross-agent long-term memory via memories table."""
from __future__ import annotations

from langchain_core.tools import tool

from src.shared.database import get_pool
from src.shared.tools import safe_tool_call
from src.shared.tools import safe_tool_call

DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"

VALID_CATEGORIES = {"preference", "fact", "goal", "reflection", "context"}


@tool
@safe_tool_call
async def remember_fact(fact: str, category: str = "fact") -> str:
    """Salva um fato sobre o usuário na memória de longo prazo.

    Use quando o usuário compartilhar informações pessoais importantes como
    nome, idade, preferências, objetivos ou contexto relevante.

    Args:
        fact: O fato a ser memorizado (ex: 'Douglas tem 30 anos').
        category: Tipo da memória — preference, fact, goal, reflection, context.
    """
    if category not in VALID_CATEGORIES:
        return f"Categoria inválida: {category}. Use: {', '.join(sorted(VALID_CATEGORIES))}"

    pool = get_pool()

    existing = await pool.fetchval(
        """SELECT id FROM memories
           WHERE user_id = $1::uuid AND memory_type = $2 AND content = $3 AND is_active = TRUE""",
        DEFAULT_USER_ID, category, fact,
    )
    if existing:
        return f"Memória já registrada: {fact}"

    await pool.execute(
        """INSERT INTO memories (user_id, memory_type, content)
           VALUES ($1::uuid, $2, $3)""",
        DEFAULT_USER_ID,
        category,
        fact,
    )
    return f"Memorizado: {fact}"


@tool
@safe_tool_call
async def recall_memories(category: str = "general", limit: int = 10) -> str:
    """Recupera memórias de longo prazo do usuário.

    Use no início de conversas para carregar contexto pessoal, ou quando
    precisar relembrar informações sobre o usuário.

    Args:
        category: Filtro por tipo (preference, fact, goal, reflection, context).
                  Use 'general' para retornar todas as categorias.
        limit: Número máximo de memórias a retornar.
    """
    pool = get_pool()

    if category == "general":
        rows = await pool.fetch(
            """SELECT content, memory_type, created_at
               FROM memories
               WHERE user_id = $1::uuid AND is_active = TRUE
               ORDER BY importance DESC, created_at DESC
               LIMIT $2""",
            DEFAULT_USER_ID,
            limit,
        )
    else:
        rows = await pool.fetch(
            """SELECT content, memory_type, created_at
               FROM memories
               WHERE user_id = $1::uuid AND memory_type = $2 AND is_active = TRUE
               ORDER BY importance DESC, created_at DESC
               LIMIT $3""",
            DEFAULT_USER_ID,
            category,
            limit,
        )

    if not rows:
        return "Nenhuma memória encontrada."

    return "\n".join(f"[{r['memory_type']}] {r['content']}" for r in rows)
