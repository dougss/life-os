"""Teaching agent tools — study sessions, vocabulary SM-2, topics, progress."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from decimal import Decimal

from langchain_core.tools import tool

from src.shared.database import get_pool
from src.shared.tools import safe_tool_call

logger = logging.getLogger(__name__)

DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"

VALID_SESSION_TYPES = ("lesson", "review", "practice", "conversation", "test")


def _dec(v: Decimal | None) -> float | None:
    """Convert Decimal to float for display, preserving None."""
    return float(v) if v is not None else None


def _compute_sm2(
    quality: int, ef: float, interval: int, reps: int,
) -> tuple[float, int, int]:
    """Compute new SM-2 values based on quality rating.

    Returns:
        Tuple of (new_ef, new_interval, new_reps).
    """
    if quality >= 3:
        new_ef = max(1.30, ef + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
        new_reps = reps + 1
        if new_reps == 1:
            new_interval = 1
        elif new_reps == 2:
            new_interval = 6
        else:
            new_interval = round(interval * new_ef)
    else:
        new_ef = max(1.30, ef - 0.20)
        new_reps = 0
        new_interval = 1
    return new_ef, new_interval, new_reps


def _calculate_streak(dates: list[date]) -> int:
    """Calculate consecutive study days streak from a descending list of dates."""
    if not dates:
        return 0
    today = date.today()
    expected = today
    if dates[0] != today:
        expected = today - timedelta(days=1)
        if not dates or dates[0] != expected:
            return 0
    streak = 0
    for d in dates:
        if d == expected:
            streak += 1
            expected -= timedelta(days=1)
        elif d < expected:
            break
    return streak


# =============================================================================
# Study Sessions
# =============================================================================

@tool
@safe_tool_call
async def start_study_session(
    subject_id: str,
    session_type: str,
    topic_id: str | None = None,
) -> str:
    """Start a study session and return the session_id needed for subsequent tool
    calls. Call at the beginning of any teaching or review interaction.

    Args:
        subject_id: UUID of the subject being studied.
        session_type: lesson, review, practice, conversation or test.
        topic_id: UUID of the topic focus for this session, if any.
    """
    if session_type not in VALID_SESSION_TYPES:
        return f"Tipo de sessão inválido: '{session_type}'. Use: {', '.join(VALID_SESSION_TYPES)}"

    pool = get_pool()

    subject_row = await pool.fetchrow(
        "SELECT name FROM subjects WHERE id = $1 AND user_id = $2 AND is_active = TRUE",
        subject_id,
        DEFAULT_USER_ID,
    )
    subject_name = subject_row["name"] if subject_row else "Desconhecida"

    row = await pool.fetchrow(
        """
        INSERT INTO study_sessions
            (user_id, subject_id, topic_id, session_type, duration_minutes, started_at)
        VALUES ($1, $2, $3, $4, 0, NOW())
        RETURNING id, started_at
        """,
        DEFAULT_USER_ID,
        subject_id,
        topic_id,
        session_type,
    )

    due_row = await pool.fetchrow(
        "SELECT COUNT(*) AS cnt FROM vocabulary WHERE subject_id = $1 AND next_review_at <= NOW()",
        subject_id,
    )
    cards_due = due_row["cnt"] if due_row else 0

    return (
        f"Sessão iniciada (ID: {row['id']})\n"
        f"  Disciplina: {subject_name}\n"
        f"  Tipo: {session_type}\n"
        f"  Início: {row['started_at']}\n"
        f"  Cards pendentes de revisão: {cards_due}"
    )


@tool
@safe_tool_call
async def end_study_session(
    session_id: str,
    notes: str | None = None,
) -> str:
    """End a study session and save final metrics. Call at the end of any session.
    Present a summary to the user after closing.

    Args:
        session_id: UUID of the session to end.
        notes: Optional observations about the session: difficulties, highlights, context.
    """
    pool = get_pool()

    row = await pool.fetchrow(
        """
        UPDATE study_sessions
        SET completed_at = NOW(),
            duration_minutes = ROUND(EXTRACT(EPOCH FROM NOW() - started_at) / 60)::INTEGER,
            notes = COALESCE($2, notes)
        WHERE id = $1 AND user_id = $3
        RETURNING id, session_type, duration_minutes, cards_reviewed, cards_correct
        """,
        session_id,
        notes,
        DEFAULT_USER_ID,
    )

    if not row:
        return f"Sessão não encontrada: '{session_id}'."

    duration = row["duration_minutes"]
    reviewed = row["cards_reviewed"]
    correct = row["cards_correct"]
    accuracy = (correct / reviewed * 100) if reviewed > 0 else 0

    return (
        f"Sessão encerrada (ID: {row['id']})\n"
        f"  Tipo: {row['session_type']}\n"
        f"  Duração: {duration} minutos\n"
        f"  Cards revisados: {reviewed}\n"
        f"  Acertos: {correct}\n"
        f"  Precisão: {accuracy:.0f}%"
    )


# =============================================================================
# Vocabulary & SM-2
# =============================================================================

@tool
@safe_tool_call
async def get_vocabulary_for_review(
    subject_id: str | None = None,
    limit: int = 20,
) -> str:
    """Fetch vocabulary cards with next_review_at <= now — ready for SM-2 review.
    Call at the beginning of any session to check for pending reviews.
    Returns cards ordered by delay (most overdue first).

    Args:
        subject_id: Filter by subject. NULL = all subjects.
        limit: Maximum cards to return in the session. Defaults to 20.
    """
    pool = get_pool()

    conditions = ["next_review_at <= NOW()"]
    params: list = []

    if subject_id:
        conditions.append(f"subject_id = ${len(params) + 1}")
        params.append(subject_id)

    count_row = await pool.fetchrow(
        f"SELECT COUNT(*) AS cnt FROM vocabulary WHERE {' AND '.join(conditions)}",
        *params,
    )
    total_due = count_row["cnt"] if count_row else 0

    if total_due == 0:
        return "Nenhum card pendente de revisão. Todos em dia!"

    params.append(limit)
    rows = await pool.fetch(
        f"""
        SELECT id, word, translation, pronunciation, example_sentence,
               context_notes, difficulty_level, ease_factor, repetitions,
               EXTRACT(DAY FROM NOW() - next_review_at) AS days_overdue
        FROM vocabulary
        WHERE {' AND '.join(conditions)}
        ORDER BY next_review_at ASC
        LIMIT ${len(params)}
        """,
        *params,
    )

    lines = [f"Cards para revisão: {total_due} pendentes (mostrando {len(rows)})\n"]
    for r in rows:
        overdue = int(_dec(r["days_overdue"]) or 0)
        ef = _dec(r["ease_factor"])
        line = f"- {r['word']}"
        if r["translation"]:
            line += f" → {r['translation']}"
        line += f" (ID: {r['id']}, dificuldade: {r['difficulty_level']}, EF: {ef:.2f}, reps: {r['repetitions']}, atraso: {overdue}d)"
        lines.append(line)

    return "\n".join(lines)


@tool
@safe_tool_call
async def submit_review_response(
    session_id: str,
    vocabulary_id: str,
    user_answer: str,
    quality_rating: int,
    response_time_seconds: float | None = None,
) -> str:
    """Record a vocabulary review response and update SM-2 scheduling. Call immediately
    after evaluating the user's response to each card. The quality_rating is determined
    by the agent based on response quality — not by the user.

    Args:
        session_id: UUID of the active study session.
        vocabulary_id: UUID of the reviewed vocabulary card.
        user_answer: User's answer exactly as typed.
        quality_rating: SM-2 rating 0-5 determined by the agent.
        response_time_seconds: Response time in seconds. Optional.
    """
    if not (0 <= quality_rating <= 5):
        return f"quality_rating inválido: {quality_rating}. Deve estar entre 0 e 5."

    pool = get_pool()

    vocab = await pool.fetchrow(
        "SELECT word, translation, ease_factor, interval_days, repetitions FROM vocabulary WHERE id = $1",
        vocabulary_id,
    )
    if not vocab:
        return f"Vocabulário não encontrado: '{vocabulary_id}'."

    ef = float(vocab["ease_factor"])
    interval = vocab["interval_days"]
    reps = vocab["repetitions"]

    new_ef, new_interval, new_reps = _compute_sm2(quality_rating, ef, interval, reps)
    is_correct = quality_rating >= 3

    # INSERT review_response
    await pool.execute(
        """
        INSERT INTO review_responses
            (session_id, vocabulary_id, question, user_answer, correct_answer,
             is_correct, quality_rating, response_time_seconds)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
        """,
        session_id,
        vocabulary_id,
        vocab["word"],
        user_answer,
        vocab["translation"] or vocab["word"],
        is_correct,
        quality_rating,
        response_time_seconds,
    )

    # UPDATE vocabulary SM-2 fields
    await pool.execute(
        """
        UPDATE vocabulary
        SET ease_factor = $1,
            interval_days = $2,
            repetitions = $3,
            next_review_at = NOW() + ($2 * INTERVAL '1 day'),
            last_reviewed_at = NOW()
        WHERE id = $4
        """,
        new_ef,
        new_interval,
        new_reps,
        vocabulary_id,
    )

    # UPDATE study_session counters
    if is_correct:
        await pool.execute(
            """
            UPDATE study_sessions
            SET cards_reviewed = cards_reviewed + 1, cards_correct = cards_correct + 1
            WHERE id = $1
            """,
            session_id,
        )
    else:
        await pool.execute(
            "UPDATE study_sessions SET cards_reviewed = cards_reviewed + 1 WHERE id = $1",
            session_id,
        )

    result = "Correto" if is_correct else "Incorreto"
    return (
        f"Resposta registrada: {vocab['word']}\n"
        f"  Resultado: {result} (rating: {quality_rating}/5)\n"
        f"  SM-2: EF {ef:.2f} → {new_ef:.2f} | intervalo {interval}d → {new_interval}d | reps {reps} → {new_reps}\n"
        f"  Próxima revisão em {new_interval} dia{'s' if new_interval != 1 else ''}"
    )


@tool
@safe_tool_call
async def add_vocabulary(
    subject_id: str,
    word: str,
    translation: str | None = None,
    pronunciation: str | None = None,
    example_sentence: str | None = None,
    context_notes: str | None = None,
    difficulty_level: int = 3,
) -> str:
    """Add a new vocabulary card to the user's deck. Confirm with the user before
    saving — ask for translation and example if not provided. Cards start with
    next_review_at = NOW() so they appear in the next review session.

    Args:
        subject_id: UUID of the subject this card belongs to.
        word: Word or expression. E.g. 'pull off', 'integrity', 'as a matter of fact'.
        translation: Portuguese translation.
        pronunciation: IPA phonetic transcription or phonetic guide in Portuguese.
        example_sentence: Example sentence in real context.
        context_notes: Usage notes: formal/informal, collocations, false cognates, nuances.
        difficulty_level: 1 (trivial) to 5 (very difficult). Defaults to 3.
    """
    if not word or not word.strip():
        return "Erro: word não pode ser vazio."

    pool = get_pool()

    row = await pool.fetchrow(
        """
        INSERT INTO vocabulary
            (subject_id, word, translation, pronunciation, example_sentence,
             context_notes, difficulty_level, ease_factor, interval_days,
             repetitions, next_review_at)
        VALUES ($1, $2, $3, $4, $5, $6, $7, 2.50, 0, 0, NOW())
        RETURNING id, word, next_review_at
        """,
        subject_id,
        word.strip(),
        translation,
        pronunciation,
        example_sentence,
        context_notes,
        difficulty_level,
    )

    lines = [
        f"Vocabulário adicionado (ID: {row['id']})",
        f"  Palavra: {row['word']}",
    ]
    if translation:
        lines.append(f"  Tradução: {translation}")
    if example_sentence:
        lines.append(f"  Exemplo: {example_sentence}")
    lines.append(f"  Dificuldade: {difficulty_level}")
    lines.append(f"  Próxima revisão: {row['next_review_at']}")

    return "\n".join(lines)


# =============================================================================
# Topics & Teaching
# =============================================================================

@tool
@safe_tool_call
async def teach_topic(
    topic_id: str,
    session_id: str,
    mastery_increment: float = 0.05,
) -> str:
    """Record a teaching event for a topic and update mastery_level. The explanation
    happens in the agent's message — this tool registers the event and updates progress.

    Args:
        topic_id: UUID of the topic being taught.
        session_id: UUID of the active study session.
        mastery_increment: Mastery increment (0.0-0.2). Estimated by the agent based on student performance.
    """
    if not (0.0 <= mastery_increment <= 0.2):
        return f"mastery_increment inválido: {mastery_increment}. Deve estar entre 0.0 e 0.2."

    pool = get_pool()

    current = await pool.fetchrow(
        "SELECT title, mastery_level, is_completed FROM learning_topics WHERE id = $1",
        topic_id,
    )
    if not current:
        return f"Tópico não encontrado: '{topic_id}'."

    old_mastery = _dec(current["mastery_level"])

    row = await pool.fetchrow(
        """
        UPDATE learning_topics
        SET mastery_level = LEAST(1.0, mastery_level + $1)
        WHERE id = $2
        RETURNING mastery_level, is_completed
        """,
        mastery_increment,
        topic_id,
    )

    new_mastery = _dec(row["mastery_level"])

    # Link session to topic if not already linked
    await pool.execute(
        "UPDATE study_sessions SET topic_id = COALESCE(topic_id, $1) WHERE id = $2",
        topic_id,
        session_id,
    )

    return (
        f"Tópico ensinado: {current['title']}\n"
        f"  Mastery: {old_mastery:.2f} → {new_mastery:.2f}\n"
        f"  Concluído: {'Sim' if row['is_completed'] else 'Não'}\n"
        f"  Threshold de conclusão: 0.85"
    )


@tool
@safe_tool_call
async def create_practice_exercise(
    session_id: str,
    topic_id: str,
    question: str,
    correct_answer: str,
    user_answer: str,
    is_correct: bool,
    quality_rating: int,
) -> str:
    """Record a practice exercise response for a topic. The exercise is created by
    the agent in the message — this tool records the result after the user responds.
    Use to close every teaching session with practice.

    Args:
        session_id: UUID of the active session.
        topic_id: UUID of the topic being practiced.
        question: Exercise prompt presented to the user.
        correct_answer: Expected correct answer for evaluation.
        user_answer: User's actual response.
        is_correct: Whether the response was considered correct (accepts variations).
        quality_rating: SM-2 rating 0-5 for topic mastery update.
    """
    if not (0 <= quality_rating <= 5):
        return f"quality_rating inválido: {quality_rating}. Deve estar entre 0 e 5."

    pool = get_pool()

    await pool.execute(
        """
        INSERT INTO review_responses
            (session_id, topic_id, question, user_answer, correct_answer,
             is_correct, quality_rating)
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        """,
        session_id,
        topic_id,
        question,
        user_answer,
        correct_answer,
        is_correct,
        quality_rating,
    )

    result = "Correto" if is_correct else "Incorreto"
    return (
        f"Exercício registrado\n"
        f"  Resultado: {result} (rating: {quality_rating}/5)\n"
        f"  Pergunta: {question}\n"
        f"  Resposta: {user_answer}"
    )


# =============================================================================
# Progress & Dashboard
# =============================================================================

@tool
@safe_tool_call
async def get_learning_progress(
    subject_id: str,
    days: int = 30,
) -> str:
    """Return the user's learning progress: topic mastery, vocabulary stats,
    session history and accuracy. Use when the user asks about progress or
    to plan what to study.

    Args:
        subject_id: UUID of the subject.
        days: Analysis window for session history in days. Defaults to 30.
    """
    pool = get_pool()

    subject = await pool.fetchrow(
        "SELECT name, current_level, target_level FROM subjects WHERE id = $1 AND user_id = $2",
        subject_id,
        DEFAULT_USER_ID,
    )
    if not subject:
        return f"Disciplina não encontrada: '{subject_id}'."

    topics = await pool.fetch(
        """
        SELECT title, mastery_level, is_completed
        FROM learning_topics
        WHERE subject_id = $1
        ORDER BY mastery_level DESC
        """,
        subject_id,
    )

    vocab_stats = await pool.fetchrow(
        """
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (WHERE repetitions >= 5) AS mastered,
            COUNT(*) FILTER (WHERE repetitions > 0 AND repetitions < 5) AS learning,
            COUNT(*) FILTER (WHERE repetitions = 0) AS new_never_reviewed,
            COUNT(*) FILTER (WHERE next_review_at <= NOW()) AS due_today
        FROM vocabulary
        WHERE subject_id = $1
        """,
        subject_id,
    )

    session_stats = await pool.fetchrow(
        """
        SELECT
            COUNT(*) AS count,
            COALESCE(SUM(duration_minutes), 0) AS total_minutes,
            CASE WHEN SUM(cards_reviewed) > 0
                 THEN ROUND(SUM(cards_correct)::DECIMAL / SUM(cards_reviewed) * 100)
                 ELSE 0
            END AS avg_accuracy
        FROM study_sessions
        WHERE user_id = $1 AND subject_id = $2
          AND started_at >= NOW() - ($3 || ' days')::interval
          AND completed_at IS NOT NULL
        """,
        DEFAULT_USER_ID,
        subject_id,
        str(days),
    )

    date_rows = await pool.fetch(
        """
        SELECT DISTINCT DATE(started_at) AS session_date
        FROM study_sessions
        WHERE user_id = $1 AND subject_id = $2 AND completed_at IS NOT NULL
        ORDER BY session_date DESC
        """,
        DEFAULT_USER_ID,
        subject_id,
    )
    streak = _calculate_streak([r["session_date"] for r in date_rows])

    lines = [
        f"Progresso: {subject['name']}\n",
        f"Nível: {subject['current_level']} → {subject['target_level'] or 'N/A'}",
    ]

    lines.append(f"\nVocabulário:")
    lines.append(f"  Total: {vocab_stats['total']}")
    lines.append(f"  Dominados (5+ revisões): {vocab_stats['mastered']}")
    lines.append(f"  Em aprendizado: {vocab_stats['learning']}")
    lines.append(f"  Novos (nunca revisados): {vocab_stats['new_never_reviewed']}")
    lines.append(f"  Pendentes hoje: {vocab_stats['due_today']}")

    if topics:
        lines.append(f"\nTópicos:")
        for t in topics:
            mastery = _dec(t["mastery_level"])
            status = "concluído" if t["is_completed"] else f"{mastery:.0%}"
            lines.append(f"  • {t['title']}: {status}")

    lines.append(f"\nSessões (últimos {days} dias):")
    lines.append(f"  Total: {session_stats['count']}")
    lines.append(f"  Minutos totais: {session_stats['total_minutes']}")
    lines.append(f"  Precisão média: {_dec(session_stats['avg_accuracy']) or 0:.0f}%")
    lines.append(f"  Streak: {streak} dia{'s' if streak != 1 else ''}")

    return "\n".join(lines)


@tool
@safe_tool_call
async def get_subject_dashboard(subject_id: str) -> str:
    """Return a complete subject overview: current level, due cards, study streak,
    in-progress topics and suggested next steps. Use for session planning or when
    the user asks for an overview.

    Args:
        subject_id: UUID of the subject.
    """
    pool = get_pool()

    subject = await pool.fetchrow(
        "SELECT name, current_level, target_level FROM subjects WHERE id = $1 AND user_id = $2",
        subject_id,
        DEFAULT_USER_ID,
    )
    if not subject:
        return f"Disciplina não encontrada: '{subject_id}'."

    due_row = await pool.fetchrow(
        """
        SELECT COUNT(*) AS due,
               COUNT(*) FILTER (WHERE EXTRACT(DAY FROM NOW() - next_review_at) >= 3) AS very_overdue
        FROM vocabulary
        WHERE subject_id = $1 AND next_review_at <= NOW()
        """,
        subject_id,
    )

    mastered_row = await pool.fetchrow(
        "SELECT COUNT(*) AS cnt FROM vocabulary WHERE subject_id = $1 AND repetitions >= 5",
        subject_id,
    )

    topics = await pool.fetch(
        """
        SELECT title, mastery_level
        FROM learning_topics
        WHERE subject_id = $1 AND is_completed = FALSE
        ORDER BY mastery_level ASC
        LIMIT 5
        """,
        subject_id,
    )

    date_rows = await pool.fetch(
        """
        SELECT DISTINCT DATE(started_at) AS session_date
        FROM study_sessions
        WHERE user_id = $1 AND subject_id = $2 AND completed_at IS NOT NULL
        ORDER BY session_date DESC
        """,
        DEFAULT_USER_ID,
        subject_id,
    )
    streak = _calculate_streak([r["session_date"] for r in date_rows])

    week_stats = await pool.fetchrow(
        """
        SELECT COUNT(*) AS sessions,
               CASE WHEN SUM(cards_reviewed) > 0
                    THEN ROUND(SUM(cards_correct)::DECIMAL / SUM(cards_reviewed) * 100)
                    ELSE 0
               END AS avg_accuracy
        FROM study_sessions
        WHERE user_id = $1 AND subject_id = $2
          AND started_at >= DATE_TRUNC('week', CURRENT_DATE)
          AND completed_at IS NOT NULL
        """,
        DEFAULT_USER_ID,
        subject_id,
    )

    cards_due = due_row["due"]
    very_overdue = due_row["very_overdue"]
    mastered = mastered_row["cnt"]

    lines = [
        f"Dashboard: {subject['name']}\n",
        f"Nível: {subject['current_level']} → {subject['target_level'] or 'N/A'}",
        f"Streak: {streak} dia{'s' if streak != 1 else ''}",
        f"Cards pendentes hoje: {cards_due}",
        f"Cards dominados (total): {mastered}",
    ]

    if topics:
        lines.append("\nTópicos ativos:")
        for t in topics:
            mastery = _dec(t["mastery_level"])
            lines.append(f"  • {t['title']}: {mastery:.0%}")

    lines.append(f"\nEsta semana:")
    lines.append(f"  Sessões: {week_stats['sessions']}")
    lines.append(f"  Precisão média: {_dec(week_stats['avg_accuracy']) or 0:.0f}%")

    suggestions: list[str] = []
    if cards_due > 0:
        if very_overdue > 0:
            suggestions.append(
                f"Revisar {cards_due} cards vencidos (prioridade alta — {very_overdue} com 3+ dias de atraso)"
            )
        else:
            suggestions.append(f"Revisar {cards_due} cards vencidos")

    if topics:
        lowest = topics[0]
        mastery = _dec(lowest["mastery_level"])
        next_checkpoint = 0.3 if mastery < 0.3 else 0.6 if mastery < 0.6 else 0.85
        suggestions.append(
            f"Continuar '{lowest['title']}' — mastery em {mastery:.0%}, próximo checkpoint em {next_checkpoint:.0%}"
        )

    if suggestions:
        lines.append("\nSugestões:")
        for s in suggestions:
            lines.append(f"  • {s}")

    return "\n".join(lines)
