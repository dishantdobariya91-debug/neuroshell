"""SQLAlchemy ORM — all tables including auth flows, billing, usage."""
from __future__ import annotations
import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from neuroshell.storage.db import Base

def _now(): return datetime.now(timezone.utc)
def _uuid(): return str(uuid.uuid4())

class UserModel(Base):
    __tablename__ = "users"
    id:              Mapped[str]      = mapped_column(String(36), primary_key=True, default=_uuid)
    email:           Mapped[str]      = mapped_column(String(255), unique=True, nullable=False, index=True)
    display_name:    Mapped[str]      = mapped_column(String(255), default="")
    hashed_password: Mapped[str]      = mapped_column(String(255), default="")
    auth_provider:   Mapped[str]      = mapped_column(String(32),  default="local")
    is_active:       Mapped[bool]     = mapped_column(Boolean,     default=True)
    is_admin:        Mapped[bool]     = mapped_column(Boolean,     default=False)
    email_verified:  Mapped[bool]     = mapped_column(Boolean,     default=False)
    created_at:      Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at:      Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    executions:      Mapped[list["ExecutionModel"]]    = relationship("ExecutionModel", back_populates="user", lazy="dynamic")
    reminders:       Mapped[list["ReminderModel"]]     = relationship("ReminderModel",  back_populates="user", lazy="dynamic")
    ms_tokens:       Mapped[list["MSTokenModel"]]      = relationship("MSTokenModel",   back_populates="user", lazy="dynamic")
    refresh_tokens:  Mapped[list["RefreshTokenModel"]] = relationship("RefreshTokenModel", back_populates="user", lazy="dynamic")
    reset_tokens:    Mapped[list["PasswordResetTokenModel"]] = relationship("PasswordResetTokenModel", back_populates="user", lazy="dynamic")
    email_tokens:    Mapped[list["EmailVerificationTokenModel"]] = relationship("EmailVerificationTokenModel", back_populates="user", lazy="dynamic")
    subscription:    Mapped["SubscriptionModel | None"] = relationship("SubscriptionModel", back_populates="user", uselist=False, lazy="select")

class ExecutionModel(Base):
    __tablename__ = "executions"
    id:           Mapped[str]      = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id:      Mapped[str]      = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    action:       Mapped[str]      = mapped_column(String(128))
    category:     Mapped[str]      = mapped_column(String(64))
    capability:   Mapped[str]      = mapped_column(String(64))
    method:       Mapped[str]      = mapped_column(String(64))
    risk_level:   Mapped[str]      = mapped_column(String(16))
    exec_class:   Mapped[str]      = mapped_column(String(16))
    status:       Mapped[str]      = mapped_column(String(16))
    duration_s:   Mapped[float]    = mapped_column(Float, default=0.0)
    platform:     Mapped[str]      = mapped_column(String(16))
    raw_input:    Mapped[str]      = mapped_column(Text, default="")
    error:        Mapped[str]      = mapped_column(Text, default="")
    ip_address:   Mapped[str]      = mapped_column(String(45), default="")
    timestamp:    Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    user: Mapped["UserModel"] = relationship("UserModel", back_populates="executions")

class ReminderModel(Base):
    __tablename__ = "reminders"
    id:         Mapped[str]      = mapped_column(String(36), primary_key=True, default=_uuid)
    task_id:    Mapped[str]      = mapped_column(String(36))
    user_id:    Mapped[str]      = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    message:    Mapped[str]      = mapped_column(Text)
    when_iso:   Mapped[str]      = mapped_column(String(64))
    fired:      Mapped[bool]     = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    user: Mapped["UserModel"] = relationship("UserModel", back_populates="reminders")

class PluginStateModel(Base):
    __tablename__ = "plugin_states"
    id:           Mapped[str]      = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id:      Mapped[str]      = mapped_column(String(36), index=True)
    plugin_name:  Mapped[str]      = mapped_column(String(64))
    enabled:      Mapped[bool]     = mapped_column(Boolean, default=True)
    config_json:  Mapped[str]      = mapped_column(Text, default="{}")
    updated_at:   Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

class MSTokenModel(Base):
    __tablename__ = "ms_tokens"
    id:                 Mapped[str]      = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id:            Mapped[str]      = mapped_column(String(36), ForeignKey("users.id"), unique=True, index=True)
    encrypted_payload:  Mapped[str]      = mapped_column(Text)
    updated_at:         Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    user: Mapped["UserModel"] = relationship("UserModel", back_populates="ms_tokens")

class RefreshTokenModel(Base):
    __tablename__ = "refresh_tokens"
    id:         Mapped[str]      = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id:    Mapped[str]      = mapped_column(String(36), ForeignKey("users.id"), index=True)
    token_hash: Mapped[str]      = mapped_column(String(64), unique=True, index=True)
    revoked:    Mapped[bool]     = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    user: Mapped["UserModel"] = relationship("UserModel", back_populates="refresh_tokens")

class PasswordResetTokenModel(Base):
    """DB-backed password reset tokens (replaces in-memory dict)."""
    __tablename__ = "password_reset_tokens"
    id:         Mapped[str]      = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id:    Mapped[str]      = mapped_column(String(36), ForeignKey("users.id"), index=True)
    token_hash: Mapped[str]      = mapped_column(String(64), unique=True, index=True)
    consumed:   Mapped[bool]     = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    user: Mapped["UserModel"] = relationship("UserModel", back_populates="reset_tokens")

class EmailVerificationTokenModel(Base):
    """DB-backed email verification tokens."""
    __tablename__ = "email_verification_tokens"
    id:         Mapped[str]      = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id:    Mapped[str]      = mapped_column(String(36), ForeignKey("users.id"), index=True)
    token_hash: Mapped[str]      = mapped_column(String(64), unique=True, index=True)
    consumed:   Mapped[bool]     = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    user: Mapped["UserModel"] = relationship("UserModel", back_populates="email_tokens")

class OAuthStateModel(Base):
    """Server-side OAuth CSRF state tokens."""
    __tablename__ = "oauth_states"
    id:         Mapped[str]      = mapped_column(String(36), primary_key=True, default=_uuid)
    state:      Mapped[str]      = mapped_column(String(64), unique=True, index=True)
    provider:   Mapped[str]      = mapped_column(String(32), default="microsoft")
    consumed:   Mapped[bool]     = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

class SubscriptionModel(Base):
    __tablename__ = "subscriptions"
    id:                    Mapped[str]           = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id:               Mapped[str]           = mapped_column(String(36), ForeignKey("users.id"), unique=True, index=True)
    plan:                  Mapped[str]           = mapped_column(String(32), default="free")
    status:                Mapped[str]           = mapped_column(String(16), default="active")
    credits:               Mapped[int]           = mapped_column(Integer, default=100)
    executions_this_month: Mapped[int]           = mapped_column(Integer, default=0)
    stripe_customer_id:    Mapped[str]           = mapped_column(String(64), default="")
    stripe_subscription_id:Mapped[str]           = mapped_column(String(64), default="")
    razorpay_customer_id:  Mapped[str]           = mapped_column(String(64), default="")
    razorpay_subscription_id: Mapped[str]        = mapped_column(String(64), default="")
    payment_gateway:       Mapped[str]           = mapped_column(String(16), default="stripe")
    current_period_end:    Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at:            Mapped[datetime]      = mapped_column(DateTime(timezone=True), default=_now)
    updated_at:            Mapped[datetime]      = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    user: Mapped["UserModel"] = relationship("UserModel", back_populates="subscription")

class UsageEventModel(Base):
    __tablename__ = "usage_events"
    id:           Mapped[str]      = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id:      Mapped[str]      = mapped_column(String(36), ForeignKey("users.id"), index=True)
    event_type:   Mapped[str]      = mapped_column(String(64))
    credits_used: Mapped[int]      = mapped_column(Integer, default=1)
    metadata_json:Mapped[str]      = mapped_column(Text, default="{}")
    created_at:   Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
