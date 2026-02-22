"""Unit tests for Teaching agent tools — mocked database + SM-2 algorithm."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

FAKE_SESSION_ID = str(uuid.uuid4())
FAKE_SUBJECT_ID = str(uuid.uuid4())
FAKE_VOCAB_ID = str(uuid.uuid4())
FAKE_TOPIC_ID = str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Helper — asyncpg-like Record row
# ---------------------------------------------------------------------------

def row(**kwargs):
    """Simulate an asyncpg Record (dict-like) for mock returns."""
    r = MagicMock()
    r.__getitem__ = lambda self, k: kwargs[k]
    r.get = lambda k, d=None: kwargs.get(k, d)
    return r


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_pool():
    pool = MagicMock()
    pool.fetchrow = AsyncMock()
    pool.fetch = AsyncMock()
    pool.execute = AsyncMock()
    pool.fetchval = AsyncMock()
    return pool


@pytest.fixture(autouse=True)
def patch_pool(mock_pool):
    with patch("src.agents.teaching.tools.get_pool", return_value=mock_pool):
        yield mock_pool


# ---------------------------------------------------------------------------
# SM-2 Algorithm — _compute_sm2 (pure function)
# ---------------------------------------------------------------------------

class TestComputeSm2:
    def test_quality_5_increments_reps_and_grows_interval(self):
        from src.agents.teaching.tools import _compute_sm2

        # reps=2, interval=6 → new_reps=3, new_interval=round(6*2.60)=16
        new_ef, new_interval, new_reps = _compute_sm2(quality=5, ef=2.50, interval=6, reps=2)

        assert new_reps == 3
        assert new_interval == 16
        assert new_ef == pytest.approx(2.60)

    def test_quality_1_resets_reps_and_decreases_ef(self):
        from src.agents.teaching.tools import _compute_sm2

        new_ef, new_interval, new_reps = _compute_sm2(quality=1, ef=2.50, interval=6, reps=3)

        assert new_reps == 0
        assert new_interval == 1
        assert new_ef == pytest.approx(2.30)

    def test_quality_3_boundary_case(self):
        from src.agents.teaching.tools import _compute_sm2

        # quality=3, reps=0 → new_reps=1, interval=1 (first successful rep)
        new_ef, new_interval, new_reps = _compute_sm2(quality=3, ef=2.50, interval=0, reps=0)

        assert new_reps == 1
        assert new_interval == 1  # first rep always 1 day
        assert new_ef == pytest.approx(2.36)

    def test_ef_never_below_minimum(self):
        from src.agents.teaching.tools import _compute_sm2

        # Repeated failures should clamp ef at 1.30
        new_ef, _, _ = _compute_sm2(quality=0, ef=1.35, interval=1, reps=0)

        assert new_ef >= 1.30

    def test_second_rep_interval_is_6(self):
        from src.agents.teaching.tools import _compute_sm2

        new_ef, new_interval, new_reps = _compute_sm2(quality=4, ef=2.50, interval=1, reps=1)

        assert new_reps == 2
        assert new_interval == 6


# ---------------------------------------------------------------------------
# start_study_session
# ---------------------------------------------------------------------------

class TestStartStudySession:
    async def test_returns_session_id_and_cards_due(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(name="Inglês"),
            row(id=FAKE_SESSION_ID, started_at=datetime(2026, 2, 22, 20, 0, tzinfo=timezone.utc)),
            row(cnt=12),
        ]

        from src.agents.teaching.tools import start_study_session

        result = await start_study_session.ainvoke({
            "subject_id": FAKE_SUBJECT_ID,
            "session_type": "review",
        })

        assert FAKE_SESSION_ID in result
        assert "Inglês" in result
        assert "review" in result
        assert "12" in result

    async def test_rejects_invalid_session_type(self, patch_pool):
        from src.agents.teaching.tools import start_study_session

        result = await start_study_session.ainvoke({
            "subject_id": FAKE_SUBJECT_ID,
            "session_type": "invalid_type",
        })

        assert "inválido" in result.lower()
        patch_pool.fetchrow.assert_not_called()


# ---------------------------------------------------------------------------
# end_study_session
# ---------------------------------------------------------------------------

class TestEndStudySession:
    async def test_calculates_duration_and_accuracy(self, patch_pool):
        patch_pool.fetchrow.return_value = row(
            id=FAKE_SESSION_ID,
            session_type="review",
            duration_minutes=18,
            cards_reviewed=12,
            cards_correct=9,
        )

        from src.agents.teaching.tools import end_study_session

        result = await end_study_session.ainvoke({"session_id": FAKE_SESSION_ID})

        assert FAKE_SESSION_ID in result
        assert "18" in result       # duration
        assert "12" in result       # reviewed
        assert "9" in result        # correct
        assert "75%" in result      # accuracy 9/12

    async def test_returns_error_when_not_found(self, patch_pool):
        patch_pool.fetchrow.return_value = None

        from src.agents.teaching.tools import end_study_session

        result = await end_study_session.ainvoke({"session_id": "nonexistent"})

        assert "não encontrada" in result.lower()


# ---------------------------------------------------------------------------
# get_vocabulary_for_review
# ---------------------------------------------------------------------------

class TestGetVocabularyForReview:
    async def test_returns_cards_with_overdue_info(self, patch_pool):
        patch_pool.fetchrow.return_value = row(cnt=3)
        patch_pool.fetch.return_value = [
            row(id="card-1", word="integrity", translation="integridade",
                pronunciation=None, example_sentence=None, context_notes=None,
                difficulty_level=3, ease_factor=Decimal("2.10"), repetitions=2,
                days_overdue=5.0),
            row(id="card-2", word="endeavor", translation="empenho",
                pronunciation=None, example_sentence=None, context_notes=None,
                difficulty_level=4, ease_factor=Decimal("2.50"), repetitions=0,
                days_overdue=2.0),
        ]

        from src.agents.teaching.tools import get_vocabulary_for_review

        result = await get_vocabulary_for_review.ainvoke({"subject_id": FAKE_SUBJECT_ID})

        assert "3 pendentes" in result
        assert "integrity" in result
        assert "integridade" in result
        assert "endeavor" in result
        assert "5d" in result

    async def test_returns_message_when_none_due(self, patch_pool):
        patch_pool.fetchrow.return_value = row(cnt=0)

        from src.agents.teaching.tools import get_vocabulary_for_review

        result = await get_vocabulary_for_review.ainvoke({})

        assert "Nenhum card" in result or "Todos em dia" in result


# ---------------------------------------------------------------------------
# submit_review_response — SM-2 integration
# ---------------------------------------------------------------------------

class TestSubmitReviewResponse:
    async def test_quality_5_correct_path(self, patch_pool):
        patch_pool.fetchrow.return_value = row(
            word="integrity", translation="integridade",
            ease_factor=Decimal("2.50"), interval_days=6, repetitions=2,
        )

        from src.agents.teaching.tools import submit_review_response

        result = await submit_review_response.ainvoke({
            "session_id": FAKE_SESSION_ID,
            "vocabulary_id": FAKE_VOCAB_ID,
            "user_answer": "integridade",
            "quality_rating": 5,
        })

        assert "Correto" in result
        assert "2.60" in result       # new ef
        assert "16d" in result        # new interval
        assert "reps 2 → 3" in result
        # Verify UPDATE vocabulary receives correct SM-2 values
        vocab_update = patch_pool.execute.call_args_list[1]
        assert vocab_update.args[1] == pytest.approx(2.60)  # new_ef
        assert vocab_update.args[2] == 16                     # new_interval
        assert vocab_update.args[3] == 3                      # new_reps
        # Session update includes cards_correct for correct answer
        session_update_sql = patch_pool.execute.call_args_list[2].args[0]
        assert "cards_correct" in session_update_sql

    async def test_quality_1_incorrect_path(self, patch_pool):
        patch_pool.fetchrow.return_value = row(
            word="endeavor", translation="empenho",
            ease_factor=Decimal("2.50"), interval_days=6, repetitions=3,
        )

        from src.agents.teaching.tools import submit_review_response

        result = await submit_review_response.ainvoke({
            "session_id": FAKE_SESSION_ID,
            "vocabulary_id": FAKE_VOCAB_ID,
            "user_answer": "esforço",
            "quality_rating": 1,
        })

        assert "Incorreto" in result
        assert "2.30" in result       # new ef (decreased)
        assert "1d" in result         # interval reset
        assert "reps 3 → 0" in result # reps reset
        # Session update only increments reviewed, NOT correct
        session_update_sql = patch_pool.execute.call_args_list[2].args[0]
        assert "cards_correct" not in session_update_sql

    async def test_rejects_invalid_quality_rating(self, patch_pool):
        from src.agents.teaching.tools import submit_review_response

        result = await submit_review_response.ainvoke({
            "session_id": FAKE_SESSION_ID,
            "vocabulary_id": FAKE_VOCAB_ID,
            "user_answer": "test",
            "quality_rating": 6,
        })

        assert "inválido" in result.lower()
        patch_pool.fetchrow.assert_not_called()

    async def test_returns_error_when_vocab_not_found(self, patch_pool):
        patch_pool.fetchrow.return_value = None

        from src.agents.teaching.tools import submit_review_response

        result = await submit_review_response.ainvoke({
            "session_id": FAKE_SESSION_ID,
            "vocabulary_id": "nonexistent",
            "user_answer": "test",
            "quality_rating": 3,
        })

        assert "não encontrado" in result.lower()


# ---------------------------------------------------------------------------
# add_vocabulary
# ---------------------------------------------------------------------------

class TestAddVocabulary:
    async def test_adds_with_sm2_defaults(self, patch_pool):
        patch_pool.fetchrow.return_value = row(
            id=FAKE_VOCAB_ID,
            word="integrity",
            next_review_at=datetime(2026, 2, 22, 20, 0, tzinfo=timezone.utc),
        )

        from src.agents.teaching.tools import add_vocabulary

        result = await add_vocabulary.ainvoke({
            "subject_id": FAKE_SUBJECT_ID,
            "word": "integrity",
            "translation": "integridade",
            "example_sentence": "She showed great integrity.",
        })

        assert FAKE_VOCAB_ID in result
        assert "integrity" in result
        assert "integridade" in result
        # Verify SM-2 defaults in INSERT SQL
        insert_sql = patch_pool.fetchrow.call_args.args[0]
        assert "2.50" in insert_sql    # ease_factor default
        assert "0, 0, NOW()" in insert_sql  # interval_days, repetitions, next_review_at

    async def test_rejects_empty_word(self, patch_pool):
        from src.agents.teaching.tools import add_vocabulary

        result = await add_vocabulary.ainvoke({
            "subject_id": FAKE_SUBJECT_ID,
            "word": "   ",
        })

        assert "vazio" in result.lower()
        patch_pool.fetchrow.assert_not_called()


# ---------------------------------------------------------------------------
# teach_topic
# ---------------------------------------------------------------------------

class TestTeachTopic:
    async def test_updates_mastery_level(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(title="Present Perfect", mastery_level=Decimal("0.60"), is_completed=False),
            row(mastery_level=Decimal("0.72"), is_completed=False),
        ]

        from src.agents.teaching.tools import teach_topic

        result = await teach_topic.ainvoke({
            "topic_id": FAKE_TOPIC_ID,
            "session_id": FAKE_SESSION_ID,
            "mastery_increment": 0.12,
        })

        assert "Present Perfect" in result
        assert "0.60" in result
        assert "0.72" in result
        assert "Não" in result  # not completed

    async def test_rejects_invalid_mastery_increment(self, patch_pool):
        from src.agents.teaching.tools import teach_topic

        result = await teach_topic.ainvoke({
            "topic_id": FAKE_TOPIC_ID,
            "session_id": FAKE_SESSION_ID,
            "mastery_increment": 0.3,
        })

        assert "inválido" in result.lower()
        patch_pool.fetchrow.assert_not_called()

    async def test_returns_error_when_topic_not_found(self, patch_pool):
        patch_pool.fetchrow.return_value = None

        from src.agents.teaching.tools import teach_topic

        result = await teach_topic.ainvoke({
            "topic_id": "nonexistent",
            "session_id": FAKE_SESSION_ID,
        })

        assert "não encontrado" in result.lower()


# ---------------------------------------------------------------------------
# create_practice_exercise
# ---------------------------------------------------------------------------

class TestCreatePracticeExercise:
    async def test_records_exercise(self, patch_pool):
        from src.agents.teaching.tools import create_practice_exercise

        result = await create_practice_exercise.ainvoke({
            "session_id": FAKE_SESSION_ID,
            "topic_id": FAKE_TOPIC_ID,
            "question": "Complete: I ___ (visit) London three times.",
            "correct_answer": "have visited",
            "user_answer": "have visited",
            "is_correct": True,
            "quality_rating": 4,
        })

        assert "Correto" in result
        assert "4/5" in result
        patch_pool.execute.assert_called_once()

    async def test_rejects_invalid_quality_rating(self, patch_pool):
        from src.agents.teaching.tools import create_practice_exercise

        result = await create_practice_exercise.ainvoke({
            "session_id": FAKE_SESSION_ID,
            "topic_id": FAKE_TOPIC_ID,
            "question": "Q",
            "correct_answer": "A",
            "user_answer": "B",
            "is_correct": False,
            "quality_rating": -1,
        })

        assert "inválido" in result.lower()
        patch_pool.execute.assert_not_called()
