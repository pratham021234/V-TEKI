"""Question and Answer persistence models for grounded Q&A."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import VALID_ANSWER_STATUSES, VALID_ROLES
from app.database.base import Base, utc_now

if TYPE_CHECKING:
    from app.models.citation import Citation
    from app.models.user import User

_ROLE_CHECK = f"user_role IN ({', '.join(repr(r) for r in VALID_ROLES)})"
_ANSWER_STATUS_CHECK = f"status IN ({', '.join(repr(s) for s in VALID_ANSWER_STATUSES)})"


class Question(Base):
    """User question submitted to the grounded Q&A workflow."""

    __tablename__ = "questions"
    __table_args__ = (
        CheckConstraint(_ROLE_CHECK, name="ck_questions_valid_user_role"),
        CheckConstraint("length(trim(question_text)) > 0", name="ck_questions_nonempty_text"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey("users.user_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    allowed_levels_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    user: Mapped[User | None] = relationship(back_populates="questions")
    answers: Mapped[list[Answer]] = relationship(
        back_populates="question",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Question question_id={self.question_id!r} role={self.user_role!r}>"


class Answer(Base):
    """Grounded answer produced strictly from authorized retrieved sections."""

    __tablename__ = "answers"
    __table_args__ = (CheckConstraint(_ANSWER_STATUS_CHECK, name="ck_answers_valid_status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    answer_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    question_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("questions.question_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_label: Mapped[str] = mapped_column(String(24), nullable=False, default="low")
    generator_name: Mapped[str] = mapped_column(String(64), nullable=False, default="deterministic")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    question: Mapped[Question] = relationship(back_populates="answers")
    citations: Mapped[list[Citation]] = relationship(
        back_populates="answer",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Answer answer_id={self.answer_id!r} status={self.status!r}>"
