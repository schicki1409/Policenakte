from __future__ import annotations

import calendar
import hmac
import ipaddress
import json
import os
import re
import secrets
import smtplib
import tempfile
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path
from typing import Annotated, NamedTuple
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from passlib.context import CryptContext
from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    Boolean,
    UniqueConstraint,
    create_engine,
    func,
    or_,
    select,
    text,
)
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker
from starlette.middleware.sessions import SessionMiddleware
from starlette.concurrency import run_in_threadpool
from email_validator import validate_email, EmailNotValidError
import pypdfium2 as pdfium
import pytesseract
from PIL import Image, ImageOps

from translations import protect_dynamic, translate_dynamic, translate_html, translate_text, translation_context

DATABASE_URL = URL.create(
    "postgresql+psycopg",
    username=os.getenv("DB_USER", "versicherungen"),
    password=os.getenv("POSTGRES_PASSWORD", ""),
    host=os.getenv("DB_HOST", "localhost"),
    database=os.getenv("DB_NAME", "versicherungen"),
)
APP_VERSION = "0.3"
APP_RELEASE_STATUS = "Stable"
TUTORIAL_VERSION = 2
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "data/uploads"))
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_OCR_PAGES = 20
MAX_OCR_PIXELS = 40_000_000
PAYMENT_REMINDER_DAYS = 7
ALLOWED_DOCUMENTS = {
    ".pdf": (b"%PDF-", "application/pdf"),
    ".png": (b"\x89PNG\r\n\x1a\n", "image/png"),
    ".jpg": (b"\xff\xd8\xff", "image/jpeg"),
    ".jpeg": (b"\xff\xd8\xff", "image/jpeg"),
}
FREQUENCIES = {
    "monthly": "monatlich",
    "quarterly": "vierteljährlich",
    "semiannual": "halbjährlich",
    "annual": "jährlich",
    "once": "einmalig",
}
INSURANCE_CATEGORIES = (
    "Private Krankenversicherung",
    "Gesetzliche Krankenversicherung",
    "Zahnzusatzversicherung",
    "Pflegeversicherung",
    "Berufsunfähigkeitsversicherung",
    "Unfallversicherung",
    "Haftpflichtversicherung",
    "Kfz-Versicherung",
    "Fahrrad- & E-Bike-Versicherung",
    "Drohnenversicherung",
    "Lebensversicherung",
    "Rentenversicherung",
    "Betriebliche Altersvorsorge (bAV)",
    "Hausratversicherung",
    "Gebäudeversicherung",
    "Rechtsschutzversicherung",
    "Reiseversicherung",
    "Gewerbeversicherung",
    "Cyberversicherung",
    "Hundehaftpflichtversicherung",
    "Tierkrankenversicherung & Hundeversicherung",
    "Pferdehaftpflichtversicherung",
    "Pferde-OP-Versicherung",
    "Pferdekrankenversicherung",
    "Risikolebensversicherung",
    "Gemischte Lebensversicherung",
    "Pflegerentenversicherung",
    "Krankenversicherung",
    "Dread-Disease-Versicherung",
    "Grundfähigkeitsversicherung",
    "Pflegekostenversicherung",
    "Pflegetagegeldversicherung",
    "Kfz-Haftpflichtversicherung",
    "Privathaftpflichtversicherung",
    "Tierhalterhaftpflichtversicherung",
    "Betriebshaftpflichtversicherung",
    "Berufshaftpflichtversicherung",
    "Produkthaftpflichtversicherung",
    "Bauherrenhaftpflichtversicherung",
    "Öltankhaftpflichtversicherung",
    "Haus- und Grundbesitzerhaftpflichtversicherung",
    "Umwelthaftpflichtversicherung",
    "D&O-Versicherung",
    "EPLI (Employers Practice Liability Versicherung)",
    "Betriebsunterbrechungsversicherung",
    "Geschäftsinhaltsversicherung",
    "Rücklaufversicherung",
    "Bauleistungsversicherung",
    "Maschinenkasko- und Maschinenbruchversicherung",
    "Kreditversicherung",
    "Exportkreditversicherung",
    "Kautionsversicherung",
    "Warenkreditversicherung",
    "Vertrauensschadenversicherung",
    "Montageversicherung",
    "Elementarversicherung",
    "Wetterversicherung",
    "Hagelschadenversicherung",
    "Reiserücktrittsversicherung",
    "Reisemittelversäumnisversicherung",
    "Reisegepäckversicherung",
    "Reiseunfallversicherung",
    "Reisekrankenversicherung",
    "Reiserücktransportversicherung",
    "Reiseprivathaftpflichtversicherung",
    "Reiseassistenzversicherung",
    "Transportversicherung",
    "Private Arbeitslosenversicherung",
    "Tierversicherung",
    "Fahrerschutzversicherung",
    "Kidnap&Ransom",
    "Sonstige",
)
ANNUAL_MULTIPLIERS = {
    "monthly": 12,
    "quarterly": 4,
    "semiannual": 2,
    "annual": 1,
    "once": 0,
}
BILLING_INTERVAL_MONTHS = {"monthly": 1, "quarterly": 3, "semiannual": 6, "annual": 12}
NEW_PREMIUM_DOCUMENT_TYPE = "Neue Beitragsrechnung"
DOCUMENT_TYPES = (
    "Police / Versicherungsvertrag",
    "Nachtrag / Vertragsänderung",
    "Beitragsrechnung",
    NEW_PREMIUM_DOCUMENT_TYPE,
    "Zahlungsnachweis",
    "Schriftwechsel / Post",
    "Schaden / Leistung",
    "Kündigung",
    "Sonstiges",
)
MONTH_NAMES = (
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
)
WEEKDAY_NAMES = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
THEME_OPTIONS = ("light", "dark", "system")
TUTORIAL_STEPS = (
    {
        "version": 1,
        "title": "Policen anlegen",
        "text": "Erfasse Versicherer, Versicherungsart, Beitrag und Vertragsdaten. Die Versicherungsnummer hilft später bei der Duplikatprüfung.",
        "link": "/policies/new",
        "link_label": "Police hinzufügen",
    },
    {
        "version": 1,
        "title": "Dokumente hochladen und prüfen",
        "text": "Lade Verträge und Rechnungen hoch. Die lokale OCR schlägt Dokumentart und Zusammenfassung vor; größere PDFs werden manuell geprüft.",
        "link": "/policies",
        "link_label": "Zu den Policen",
    },
    {
        "version": 1,
        "title": "Fristen und Duplikate im Blick",
        "text": "Fällige Verträge werden nach dem Login abgefragt. Mögliche doppelte Policen werden in der Liste und auf der Detailseite markiert.",
        "link": "/policies",
        "link_label": "Policenliste öffnen",
    },
    {
        "version": 2,
        "title": "Sprache umschalten",
        "text": "Wähle in der Kopfzeile Deutsch oder Englisch. Die Einstellung wird pro Benutzerkonto gespeichert.",
        "link": "/",
        "link_label": "Dashboard",
    },
)
POLICY_CATEGORY_MARKERS = (
    ("Hundehaftpflichtversicherung", ("hundehaftpflicht",)),
    ("Tierkrankenversicherung & Hundeversicherung", ("tierkrankenversicherung", "hundekrankenversicherung")),
    ("Pferdehaftpflichtversicherung", ("pferdehaftpflicht",)),
    ("Pferde-OP-Versicherung", ("pferde-op", "pferdeoperationskosten")),
    ("Pferdekrankenversicherung", ("pferdekrankenversicherung",)),
    ("Gesetzliche Krankenversicherung", ("gesetzliche krankenversicherung", "krankenkasse")),
    ("Private Krankenversicherung", ("private krankenversicherung", "vollversicherung")),
    ("Zahnzusatzversicherung", ("zahnzusatzversicherung",)),
    ("Pflegeversicherung", ("pflegeversicherung",)),
    ("Berufsunfähigkeitsversicherung", ("berufsunfähigkeitsversicherung", "berufsunfaehigkeitsversicherung")),
    ("Unfallversicherung", ("unfallversicherung",)),
    ("Kfz-Versicherung", ("kfz-versicherung", "kraftfahrzeugversicherung", "kraftfahrtversicherung")),
    ("Fahrrad- & E-Bike-Versicherung", ("fahrradversicherung", "ebike-versicherung", "e-bike-versicherung")),
    ("Drohnenversicherung", ("drohnenversicherung",)),
    ("Lebensversicherung", ("lebensversicherung",)),
    ("Rentenversicherung", ("rentenversicherung",)),
    ("Betriebliche Altersvorsorge (bAV)", ("betriebliche altersvorsorge", "direktversicherung")),
    ("Hausratversicherung", ("hausratversicherung",)),
    ("Gebäudeversicherung", ("gebäudeversicherung", "gebaeudeversicherung", "wohngebäude")),
    ("Rechtsschutzversicherung", ("rechtsschutzversicherung",)),
    ("Reiseversicherung", ("reiseversicherung", "auslandskrankenversicherung")),
    ("Gewerbeversicherung", ("gewerbeversicherung",)),
    ("Cyberversicherung", ("cyberversicherung",)),
    ("Haftpflichtversicherung", ("privathaftpflicht", "haftpflichtversicherung")),
)
INSURER_DOMAIN_ALIASES = (
    ("huk24", "HUK24", "huk24.de"),
    ("huk coburg", "HUK-COBURG", "huk.de"),
    ("huk", "HUK-COBURG", "huk.de"),
    ("allianz", "Allianz", "allianz.de"),
    ("axa", "AXA", "axa.de"),
    ("ergo", "ERGO", "ergo.de"),
    ("r+v", "R+V", "ruv.de"),
    ("ruv", "R+V", "ruv.de"),
    ("debeka", "Debeka", "debeka.de"),
    ("devk", "DEVK", "devk.de"),
    ("gothaer", "Gothaer", "gothaer.de"),
    ("zurich", "Zurich", "zurich.de"),
    ("signal iduna", "Signal Iduna", "signal-iduna.de"),
    ("barmenia", "Barmenia", "barmenia.de"),
    ("hansemerkur", "HanseMerkur", "hansemerkur.de"),
    ("lvm", "LVM", "lvm.de"),
    ("vhv", "VHV", "vhv.de"),
    ("hdi", "HDI", "hdi.de"),
    ("cosmosdirekt", "CosmosDirekt", "cosmosdirekt.de"),
    ("arag", "ARAG", "arag.de"),
    ("adac", "ADAC", "adac.de"),
    ("nuernberger", "Nürnberger", "nuernberger.de"),
    ("württembergische", "Württembergische", "wuerttembergische.de"),
    ("dkv", "DKV", "dkv.com"),
    ("techniker krankenkasse", "Techniker Krankenkasse", "tk.de"),
    ("barmer", "BARMER", "barmer.de"),
    ("dak gesundheit", "DAK-Gesundheit", "dak.de"),
    ("provinzial", "Provinzial", "provinzial.de"),
    ("alte leipziger", "Alte Leipziger", "alte-leipziger.de"),
    ("versicherungskammer bayern", "Versicherungskammer Bayern", "vkb.de"),
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# SMTP Configuration
SMTP_HOST = os.getenv("SMTP_HOST", "localhost")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "noreply@versicherungen.local")
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
APP_BASE_URL = os.getenv("APP_BASE_URL", "http://localhost:8000")
USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{2,31}$")


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    username: Mapped[str | None] = mapped_column(String(32), unique=True, index=True, nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    theme: Mapped[str] = mapped_column(String(10), default="light", server_default="light")
    language: Mapped[str] = mapped_column(String(10), default="de", server_default="de")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user")  # "admin" or "user"
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("TRUE"),
    )
    auth_version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    tutorial_version: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    must_change_password: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("FALSE"),
    )
    verification_token: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reset_token: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reset_token_expires: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class FamilyMember(Base):
    __tablename__ = "family_members"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    relationship_label: Mapped[str] = mapped_column(String(80), default="")


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    provider: Mapped[str] = mapped_column(String(160))
    provider_domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    policy_number: Mapped[str] = mapped_column(String(120), default="")
    category: Mapped[str] = mapped_column(String(100), default="")
    premium_amount: Mapped[Decimal | None]
    premium_frequency: Mapped[str] = mapped_column(String(20), default="annual")
    start_date: Mapped[date | None]
    end_date: Mapped[date | None]
    cancellation_notice_days: Mapped[int] = mapped_column(default=90)
    notes: Mapped[str] = mapped_column(String(4000), default="")
    holder_id: Mapped[int | None] = mapped_column(ForeignKey("family_members.id", ondelete="SET NULL"))
    responsible_id: Mapped[int | None] = mapped_column(ForeignKey("family_members.id", ondelete="SET NULL"))
    reminders_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("FALSE"),
    )
    last_reminder_payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    contract_reviewed_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    document_name: Mapped[str | None] = mapped_column(String(255))
    document_original_name: Mapped[str | None] = mapped_column(String(255))

    owner: Mapped[User] = relationship(foreign_keys=[owner_id])
    holder: Mapped[FamilyMember | None] = relationship(foreign_keys=[holder_id])
    responsible: Mapped[FamilyMember | None] = relationship(foreign_keys=[responsible_id])
    shares: Mapped[list[PolicyShare]] = relationship(
        back_populates="policy",
        cascade="all, delete-orphan",
    )
    documents: Mapped[list[PolicyDocument]] = relationship(
        back_populates="policy",
        cascade="all, delete-orphan",
    )


class PolicyShare(Base):
    __tablename__ = "policy_shares"

    id: Mapped[int] = mapped_column(primary_key=True)
    policy_id: Mapped[int] = mapped_column(ForeignKey("policies.id", ondelete="CASCADE"))
    member_id: Mapped[int] = mapped_column(ForeignKey("family_members.id", ondelete="RESTRICT"))
    percentage: Mapped[Decimal] = mapped_column(Numeric(5, 2))

    policy: Mapped[Policy] = relationship(back_populates="shares")
    member: Mapped[FamilyMember] = relationship()


class PolicyDocument(Base):
    __tablename__ = "policy_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    policy_id: Mapped[int] = mapped_column(ForeignKey("policies.id", ondelete="CASCADE"))
    document_name: Mapped[str] = mapped_column(String(255))
    original_name: Mapped[str] = mapped_column(String(255))
    document_type: Mapped[str] = mapped_column(String(80))
    document_date: Mapped[date] = mapped_column(Date)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    ocr_confirmed: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("TRUE"),
    )
    ocr_performed: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("TRUE"),
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    policy: Mapped[Policy] = relationship(back_populates="documents")


class PolicyAccess(Base):
    __tablename__ = "policy_access"
    __table_args__ = (
        UniqueConstraint("policy_id", "user_id", name="uq_policy_access_user"),
        CheckConstraint("percentage >= 0 AND percentage <= 100", name="ck_policy_access_percentage"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    policy_id: Mapped[int] = mapped_column(ForeignKey("policies.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    percentage: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    read_only: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("FALSE"),
    )
    user: Mapped[User] = relationship()


class PolicyChange(Base):
    __tablename__ = "policy_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    policy_id: Mapped[int] = mapped_column(Integer, index=True)
    policy_name: Mapped[str] = mapped_column(String(160))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(80))
    changes: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class PaymentReminder(Base):
    __tablename__ = "payment_reminders"
    __table_args__ = (
        UniqueConstraint(
            "policy_id",
            "payment_date",
            name="uq_payment_reminder_policy_date",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    policy_id: Mapped[int] = mapped_column(
        ForeignKey("policies.id", ondelete="CASCADE"),
        index=True,
    )
    payment_date: Mapped[date] = mapped_column(Date)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(255))
    target_user_id: Mapped[int] = mapped_column(Integer, index=True)
    target_username: Mapped[str] = mapped_column(String(32))
    target_name: Mapped[str] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(80))
    details: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class DocumentMonthGroup(NamedTuple):
    label: str
    documents: list[PolicyDocument]


class DocumentYearGroup(NamedTuple):
    label: str
    months: list[DocumentMonthGroup]


class OcrNotAvailableError(ValueError):
    pass


@dataclass(frozen=True)
class DocumentAnalysis:
    suggested_type: str
    summary: str
    policy_fields: dict[str, str] = field(default_factory=dict)
    document_date: str | None = None
    ocr_performed: bool = True


@dataclass(frozen=True)
class PolicyParticipantCost:
    user_id: int
    display_name: str
    email: str | None
    percentage: Decimal
    annual_amount: Decimal


@dataclass(frozen=True)
class PersonCostTotal:
    user_id: int
    display_name: str
    email: str | None
    annual_amount: Decimal
    policy_count: int


@dataclass(frozen=True)
class CostGroup:
    label: str
    annual_amount: Decimal
    policy_count: int


@dataclass
class _PersonCostAccumulator:
    display_name: str
    email: str | None
    annual_amount: Decimal = Decimal("0")
    policy_ids: set[int] = field(default_factory=set)


def get_db():
    with SessionLocal() as db:
        yield db


# ============ AUTH HELPER FUNCTIONS ============

def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def validate_user_email(email: str) -> str:
    """Validate and normalize email address."""
    try:
        valid = validate_email(email, check_deliverability=False)
        return valid.normalized
    except EmailNotValidError as e:
        raise HTTPException(status_code=400, detail=f"Ungültige E-Mail-Adresse: {str(e)}")


def validate_username(username: str) -> str:
    normalized = username.strip().casefold()
    if not USERNAME_PATTERN.fullmatch(normalized):
        raise HTTPException(
            status_code=400,
            detail="Der Benutzername muss 3 bis 32 Zeichen lang sein und darf Buchstaben, Ziffern, Punkt, Bindestrich und Unterstrich enthalten.",
        )
    return normalized


def user_display_name(user: User) -> str:
    return user.full_name or user.username or user.email or f"Benutzer {user.id}"


def find_user_for_login(db: Session, identifier: str) -> User | None:
    identifier = identifier.strip()
    if "@" in identifier:
        try:
            email = validate_user_email(identifier)
        except HTTPException:
            return None
        return db.scalar(select(User).where(User.email == email))

    try:
        username = validate_username(identifier)
    except HTTPException:
        return None
    return db.scalar(select(User).where(User.username == username))


def find_verified_user_by_identifier(db: Session, identifier: str) -> User | None:
    identifier = identifier.strip()
    if "@" in identifier:
        email = validate_user_email(identifier)
        identity = User.email == email
    else:
        username = validate_username(identifier)
        identity = User.username == username
    return db.scalar(
        select(User).where(identity, User.is_verified.is_(True), User.is_active.is_(True))
    )


def send_email(to_email: str, subject: str, body: str) -> bool:
    """Send an email via SMTP and report whether it was accepted."""
    msg = MIMEMultipart()
    msg["From"] = SMTP_FROM
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    try:
        if SMTP_USE_TLS:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
            server.starttls()
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
        if SMTP_USER and SMTP_PASSWORD:
            server.login(SMTP_USER, SMTP_PASSWORD)
        server.send_message(msg)
    except Exception as e:
        # Log error but don't fail the request
        print(f"Failed to send email to {to_email}: {e}")
        return False
    try:
        server.quit()
    except Exception:
        pass
    return True


def send_verification_email(user: User) -> None:
    """Send email verification link to user."""
    if user.email is None:
        raise RuntimeError("Für die E-Mail-Verifizierung ist eine E-Mail-Adresse erforderlich.")
    verify_url = f"{APP_BASE_URL}/verify-email?token={user.verification_token}"
    subject = "E-Mail-Adresse bestätigen - Policenakte"
    body = f"""Hallo,

vielen Dank für deine Registrierung bei Policenakte!

Bitte bestätige deine E-Mail-Adresse durch Klick auf folgenden Link:
{verify_url}

Dieser Link ist gültig für 24 Stunden.

Falls du dich nicht registriert hast, kannst du diese E-Mail ignorieren.

Viele Grüße
Das Policenakte-Team
"""
    send_email(user.email, subject, body)


def send_password_reset_email(user: User) -> None:
    """Send password reset link to user."""
    if user.email is None:
        raise RuntimeError("Für den E-Mail-Passwort-Reset ist eine E-Mail-Adresse erforderlich.")
    reset_url = f"{APP_BASE_URL}/reset-password?token={user.reset_token}"
    subject = "Passwort zurücksetzen - Policenakte"
    body = f"""Hallo,

du hast eine Passwort-Zurücksetzung angefordert.

Bitte klicke auf folgenden Link, um ein neues Passwort zu setzen:
{reset_url}

Dieser Link ist gültig für 1 Stunde.

Falls du keine Passwort-Zurücksetzung angefordert hast, kannst du diese E-Mail ignorieren.

Viele Grüße
Das Policenakte-Team
"""
    send_email(user.email, subject, body)


def send_payment_reminder(user: User, policy: Policy, payment_date: date) -> bool:
    if user.email is None:
        return False
    subject = f"Erinnerung an Abbuchung: {policy.name}"
    body = f"""Hallo {user_display_name(user)},

die nächste voraussichtliche Abbuchung für „{policy.name}“ ({policy.provider}) ist am {payment_date.strftime('%d.%m.%Y')}.

Beitrag: {euro(policy.premium_amount)}
Rhythmus: {FREQUENCIES.get(policy.premium_frequency, policy.premium_frequency)}

Police öffnen: {APP_BASE_URL}/policies/{policy.id}

Bitte prüfe den tatsächlichen Abbuchungstermin anhand deines Vertrags.

Viele Grüße
Das Policenakte-Team
"""
    return send_email(user.email, subject, body)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Dependency to get the currently logged-in user."""
    user_id = request.session.get("user_id")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Nicht angemeldet")
    
    user = db.get(User, user_id)
    if user is None:
        request.session.clear()
        raise HTTPException(status_code=401, detail="Benutzer nicht gefunden")
    if request.session.get("auth_version") != user.auth_version:
        request.session.clear()
        raise HTTPException(
            status_code=303,
            detail="Bitte melde dich erneut an.",
            headers={"Location": "/login"},
        )
    
    if not user.is_active:
        request.session.clear()
        raise HTTPException(status_code=403, detail="Dieses Benutzerkonto ist deaktiviert.")

    if not user.is_verified:
        raise HTTPException(status_code=403, detail="E-Mail-Adresse noch nicht bestätigt")

    if user.role == "admin" and request.url.path not in {
        "/admin",
        "/settings",
        "/settings/password",
        "/language",
    } and not request.url.path.startswith("/admin/"):
        raise HTTPException(
            status_code=403,
            detail="Administratorkonten haben keinen Zugriff auf die Versicherungsfunktionen.",
        )

    request.session["language"] = user.language if user.language in {"de", "en"} else "de"
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Dependency to require admin role."""
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator-Rechte erforderlich")
    return current_user


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Get current user if logged in, otherwise None."""
    user_id = request.session.get("user_id")
    if user_id is None:
        return None
    
    user = db.get(User, user_id)
    if (
        user is None
        or not user.is_verified
        or not user.is_active
        or request.session.get("auth_version") != user.auth_version
    ):
        request.session.clear()
        return None

    request.session["language"] = user.language if user.language in {"de", "en"} else "de"
    return user


def annual_cost(policy: Policy) -> Decimal:
    if policy.premium_amount is None:
        return Decimal("0")
    multiplier = ANNUAL_MULTIPLIERS.get(policy.premium_frequency, 0)
    return policy.premium_amount * multiplier


def cancellation_date(policy: Policy) -> date | None:
    if policy.end_date is None:
        return None
    return policy.end_date - timedelta(days=policy.cancellation_notice_days)


def add_months(anchor: date, months: int) -> date:
    month_index = anchor.year * 12 + anchor.month - 1 + months
    year, month_index = divmod(month_index, 12)
    month = month_index + 1
    return date(year, month, min(anchor.day, calendar.monthrange(year, month)[1]))


def scheduled_payment_dates(policy: Policy, month_start: date) -> list[date]:
    if policy.start_date is None or policy.premium_amount is None:
        return []
    month_end = add_months(month_start, 1)
    if policy.premium_frequency == "once":
        return [policy.start_date] if month_start <= policy.start_date < month_end else []
    interval = BILLING_INTERVAL_MONTHS.get(policy.premium_frequency)
    if interval is None:
        return []
    months_since_start = (month_start.year - policy.start_date.year) * 12 + month_start.month - policy.start_date.month
    period_index = max(0, months_since_start // interval)
    due_date = add_months(policy.start_date, period_index * interval)
    while due_date < month_start:
        period_index += 1
        due_date = add_months(policy.start_date, period_index * interval)
    dates = []
    while due_date < month_end and (policy.end_date is None or due_date <= policy.end_date):
        dates.append(due_date)
        period_index += 1
        due_date = add_months(policy.start_date, period_index * interval)
    return dates


def next_payment_dates(policy: Policy, from_date: date, count: int) -> list[date]:
    if policy.start_date is None or policy.premium_amount is None or count <= 0:
        return []
    if policy.premium_frequency == "once":
        if policy.start_date >= from_date and (policy.end_date is None or policy.start_date <= policy.end_date):
            return [policy.start_date]
        return []
    interval = BILLING_INTERVAL_MONTHS.get(policy.premium_frequency)
    if interval is None:
        return []
    months_since_start = (from_date.year - policy.start_date.year) * 12 + from_date.month - policy.start_date.month
    period_index = max(0, months_since_start // interval)
    due_date = add_months(policy.start_date, period_index * interval)
    while due_date < from_date:
        period_index += 1
        due_date = add_months(policy.start_date, period_index * interval)
    dates = []
    while len(dates) < count and (policy.end_date is None or due_date <= policy.end_date):
        dates.append(due_date)
        period_index += 1
        due_date = add_months(policy.start_date, period_index * interval)
    return dates


def send_due_payment_reminders(db: Session, today: date | None = None) -> int:
    today = today or date.today()
    sent_count = 0
    policy_ids = list(
        db.scalars(
            select(Policy.id)
            .where(Policy.reminders_enabled.is_(True))
            .order_by(Policy.id)
        )
    )
    for policy_id in policy_ids:
        policy = db.scalar(
            select(Policy).where(Policy.id == policy_id).with_for_update()
        )
        if policy is None or not policy.reminders_enabled:
            db.rollback()
            continue
        owner = db.get(User, policy.owner_id)
        if owner is None or not owner.is_active or not owner.is_verified or not owner.email:
            db.rollback()
            continue
        upcoming_dates = next_payment_dates(policy, today, 1)
        if not upcoming_dates:
            db.rollback()
            continue
        payment_date = upcoming_dates[0]
        if (
            payment_date > today + timedelta(days=PAYMENT_REMINDER_DAYS)
            or policy.last_reminder_payment_date == payment_date
        ):
            db.rollback()
            continue
        existing_reminder = db.scalar(
            select(PaymentReminder).where(
                PaymentReminder.policy_id == policy.id,
                PaymentReminder.payment_date == payment_date,
            )
        )
        if existing_reminder is not None:
            db.rollback()
            continue
        try:
            email_sent = send_payment_reminder(owner, policy, payment_date)
        except Exception as error:
            db.rollback()
            print(f"Failed to prepare payment reminder for policy {policy.id}: {error}")
            continue
        if not email_sent:
            db.rollback()
            continue
        db.add(
            PaymentReminder(
                policy_id=policy.id,
                payment_date=payment_date,
            )
        )
        policy.last_reminder_payment_date = payment_date
        db.commit()
        sent_count += 1
    return sent_count


def document_mime_type(filename: str) -> str:
    file_type = ALLOWED_DOCUMENTS.get(Path(filename).suffix.lower())
    if file_type is None:
        raise HTTPException(status_code=404, detail="Dokumenttyp wird nicht unterstützt.")
    return file_type[1]


def document_path(filename: str) -> Path:
    path = UPLOAD_DIR / filename
    if path.parent != UPLOAD_DIR or not path.is_file():
        raise HTTPException(status_code=404, detail="Dokumentdatei nicht gefunden.")
    return path


def export_slug(value: str, fallback: str, max_length: int) -> str:
    normalized = unicodedata.normalize("NFKD", value.replace("ß", "ss"))
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", ascii_value).strip("._-")
    return slug[:max_length].strip("._-") or fallback


def export_document_filename(document: PolicyDocument) -> str:
    suffix = Path(document.document_name).suffix.lower()
    if suffix not in ALLOWED_DOCUMENTS:
        suffix = Path(document.original_name).suffix.lower()
    if suffix not in ALLOWED_DOCUMENTS:
        suffix = ""
    return (
        f"{document.document_date.isoformat()}_"
        f"{export_slug(document.document_type, 'Dokument', 60)}_"
        f"{export_slug(Path(document.original_name).stem, 'Dokument', 100)}{suffix}"
    )


def unique_export_filename(document: PolicyDocument, used_name_keys: set[str]) -> str:
    filename = export_document_filename(document)
    if filename.casefold() not in used_name_keys:
        return filename
    path = Path(filename)
    base = f"{path.stem}_{document.id}"
    candidate = f"{base}{path.suffix}"
    counter = 2
    while candidate.casefold() in used_name_keys:
        candidate = f"{base}_{counter}{path.suffix}"
        counter += 1
    return candidate


def policy_export_payload(
    policy: Policy,
    documents: list[PolicyDocument],
    accesses: list[PolicyAccess],
    family_shares: list[PolicyShare],
    changes: list[PolicyChange],
    document_names: dict[int, str],
    legacy_name: str | None,
) -> dict[str, object]:
    return {
        "policy": {
            "id": policy.id,
            "owner_id": policy.owner_id,
            "name": policy.name,
            "provider": policy.provider,
            "provider_domain": policy.provider_domain,
            "policy_number": policy.policy_number,
            "category": policy.category,
            "premium_amount": policy.premium_amount,
            "premium_frequency": policy.premium_frequency,
            "start_date": policy.start_date,
            "end_date": policy.end_date,
            "cancellation_notice_days": policy.cancellation_notice_days,
            "notes": policy.notes,
            "holder_id": policy.holder_id,
            "responsible_id": policy.responsible_id,
            "reminders_enabled": policy.reminders_enabled,
            "last_reminder_payment_date": policy.last_reminder_payment_date,
            "contract_reviewed_end_date": policy.contract_reviewed_end_date,
        },
        "documents": [
            {
                "id": document.id,
                "date": document.document_date,
                "type": document.document_type,
                "original_name": document.original_name,
                "summary": document.summary,
                "confirmed": document.ocr_confirmed,
                "ocr_performed": document.ocr_performed,
                "uploaded_at": document.uploaded_at,
                "file": f"documents/{document_names[document.id]}",
            }
            for document in documents
        ],
        "accesses": [
            {
                "user_id": access.user_id,
                "percentage": access.percentage,
                "read_only": access.read_only,
            }
            for access in accesses
        ],
        "family_shares": [
            {"member_id": share.member_id, "percentage": share.percentage}
            for share in family_shares
        ],
        "history": [
            {
                "action": change.action,
                "actor_name": change.actor_name,
                "changes": change.changes,
                "created_at": change.created_at,
            }
            for change in changes
        ],
        "legacy_document": (
            {
                "original_name": policy.document_original_name,
                "file": f"legacy/{legacy_name}",
            }
            if legacy_name is not None
            else None
        ),
    }


class TemporaryFileResponse(FileResponse):
    async def __call__(self, scope, receive, send):
        scope = dict(scope)
        extensions = dict(scope.get("extensions", {}))
        extensions.pop("http.response.pathsend", None)
        scope["extensions"] = extensions
        try:
            await super().__call__(scope, receive, send)
        finally:
            Path(self.path).unlink(missing_ok=True)


def validate_category(category: str) -> str:
    normalized = category.strip()
    if len(normalized) > 100:
        raise HTTPException(status_code=400, detail="Die Versicherungsart darf höchstens 100 Zeichen lang sein.")
    return normalized


def resolve_category(category: str, custom_category: str = "") -> str:
    if category != "__custom__":
        return validate_category(category)
    normalized = custom_category.strip()
    if not normalized:
        raise HTTPException(status_code=400, detail="Bitte eine eigene Versicherungsart eingeben.")
    return validate_category(normalized)


def validate_provider_domain(value: str) -> str | None:
    domain = value.strip()
    if not domain:
        return None
    if len(domain) > 255:
        raise HTTPException(status_code=400, detail="Die Versicherer-Domain darf höchstens 255 Zeichen lang sein.")

    candidate = domain if "://" in domain else f"https://{domain}"
    try:
        parsed = urlsplit(candidate)
        hostname = parsed.hostname
        if (
            parsed.scheme not in {"http", "https"}
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port is not None
            or ":" in parsed.netloc
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or hostname is None
        ):
            raise ValueError
        normalized = hostname.encode("idna").decode("ascii").lower().rstrip(".")
        labels = normalized.split(".")
        if (
            len(normalized) > 253
            or "." not in normalized
            or any(
                not label
                or len(label) > 63
                or label.startswith("-")
                or label.endswith("-")
                or not all(char.isalnum() or char == "-" for char in label)
                for label in labels
            )
        ):
            raise ValueError
        try:
            ipaddress.ip_address(normalized)
        except ValueError:
            pass
        else:
            raise ValueError
    except (ValueError, UnicodeError):
        raise HTTPException(
            status_code=400,
            detail="Bitte eine gültige öffentliche Versicherer-Domain ohne Pfad eingeben.",
        )

    if normalized.endswith((".localhost", ".local", ".internal", ".test", ".invalid", ".example")):
        raise HTTPException(status_code=400, detail="Bitte eine gültige öffentliche Versicherer-Domain eingeben.")
    return normalized


def euro(value: Decimal | int | None) -> str:
    amount = Decimal(value or 0)
    formatted = f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{formatted} €"


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def validate_csrf(request: Request, submitted: str) -> None:
    expected = request.session.get("csrf_token", "")
    if not expected or not hmac.compare_digest(expected, submitted):
        raise HTTPException(status_code=403, detail="Ungültiges Formular-Token. Bitte Seite neu laden.")


def should_redirect_to_login(request: Request) -> bool:
    path = request.url.path
    public_paths = {
        "/",
        "/login",
        "/register",
        "/verify-email",
        "/forgot-password",
        "/reset-password",
        "/language",
    }
    is_static = path == "/static" or path.startswith("/static/")
    is_browser_navigation = request.method in {"GET", "HEAD"} and "text/html" in request.headers.get("accept", "")
    return (
        is_browser_navigation
        and not is_static
        and path not in public_paths
        and request.session.get("user_id") is None
    )


def templates_context(request: Request, **values):
    return {"request": request, "csrf_token": csrf_token(request), **values}


def remove_document(filename: str | None) -> None:
    if filename:
        path = UPLOAD_DIR / filename
        if path.parent == UPLOAD_DIR:
            path.unlink(missing_ok=True)


async def store_document(upload: UploadFile | None) -> tuple[str | None, str | None]:
    if upload is None or not upload.filename:
        return None, None
    extension = Path(upload.filename).suffix.lower()
    file_type = ALLOWED_DOCUMENTS.get(extension)
    if file_type is None:
        raise HTTPException(status_code=400, detail="Erlaubt sind PDF-, PNG- und JPEG-Dateien.")
    content = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Dokumente dürfen höchstens 15 MB groß sein.")
    signature, _ = file_type
    if not content.startswith(signature):
        raise HTTPException(status_code=400, detail="Dateiinhalt passt nicht zum Dateityp.")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{extension}"
    (UPLOAD_DIR / stored_name).write_bytes(content)
    original_name = Path(upload.filename).name[:255]
    return stored_name, original_name


def image_to_text(image: Image.Image) -> str:
    if image.width * image.height > MAX_OCR_PIXELS:
        raise ValueError("Die Bildauflösung ist für die lokale OCR zu hoch.")
    grayscale = ImageOps.grayscale(image)
    try:
        return pytesseract.image_to_string(
            grayscale,
            lang="deu+eng",
            config="--psm 6",
            timeout=10,
        ).strip()
    finally:
        grayscale.close()


def document_needs_manual_review(path: Path) -> bool:
    if path.suffix.lower() != ".pdf":
        return False
    try:
        with pdfium.PdfDocument(path) as pdf:
            return len(pdf) > MAX_OCR_PAGES
    except (pdfium.PdfiumError, OSError, ValueError):
        return False


def extract_document_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        page_texts = []
        with pdfium.PdfDocument(path) as pdf:
            if len(pdf) > MAX_OCR_PAGES:
                raise OcrNotAvailableError(f"Für die lokale Auswertung sind höchstens {MAX_OCR_PAGES} PDF-Seiten erlaubt.")
            for index in range(len(pdf)):
                page = pdf[index]
                try:
                    text_page = page.get_textpage()
                    try:
                        page_text = text_page.get_text_range()
                    finally:
                        text_page.close()
                    if len(re.sub(r"[^A-Za-zÄÖÜäöüß]", "", page_text)) >= 20:
                        page_texts.append(page_text)
                        continue

                    width, height = page.get_size()
                    if width * height * 2.25 > MAX_OCR_PIXELS:
                        raise ValueError("Eine PDF-Seite ist für die lokale OCR zu groß.")
                    bitmap = page.render(scale=1.5)
                    try:
                        image = bitmap.to_pil()
                        try:
                            page_texts.append(image_to_text(image))
                        finally:
                            image.close()
                    finally:
                        bitmap.close()
                finally:
                    page.close()
        return "\n".join(page_texts)

    with Image.open(path) as source_image:
        image = ImageOps.exif_transpose(source_image)
        try:
            return image_to_text(image)
        finally:
            if image is not source_image:
                image.close()


def normalize_ocr_text(value: str) -> str:
    normalized = value.casefold().translate(str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"}))
    return normalized.replace("ae", "a").replace("oe", "o").replace("ue", "u")


def suggest_document_type(text_content: str) -> str:
    text_lower = normalize_ocr_text(text_content)
    markers = (
        (
            "Kündigung",
            (
                "kündigungsbestätigung",
                "kündigungsschreiben",
                "hiermit kündige",
                "hiermit kündigen",
                "wir kündigen",
                "kündigung ihres vertrages",
                "kündigung ihres vertrags",
                "kündigung des vertrages",
                "bestätigung ihrer kündigung",
            ),
        ),
        ("Schaden / Leistung", ("schadenmeldung", "schadennummer", "leistungsabrechnung", "erstattung")),
        ("Nachtrag / Vertragsänderung", ("nachtrag", "vertragsänderung", "änderungsmitteilung")),
        ("Zahlungsnachweis", ("zahlungsnachweis", "zahlungsbestätigung", "überweisungsbestätigung")),
        (
            NEW_PREMIUM_DOCUMENT_TYPE,
            ("neue beitragsrechnung", "beitragserhöhung", "beitrag fürs folgejahr", "beitrag für das folgejahr"),
        ),
        ("Beitragsrechnung", ("beitragsrechnung", "zahlungsaufforderung")),
        ("Police / Versicherungsvertrag", ("versicherungsschein", "versicherungspolice", "versicherungsvertrag")),
        ("Schriftwechsel / Post", ("sehr geehrte", "mit freundlichen grüßen", "betreff:")),
    )
    for document_type, phrases in markers:
        if any(normalize_ocr_text(phrase) in text_lower for phrase in phrases):
            return document_type
    return "Sonstiges"


def summarize_ocr_text(text_content: str) -> str:
    if not text_content.strip():
        return "Kein lesbarer Text erkannt. Bitte Dokumentart und Datum manuell auswählen."

    lines = [re.sub(r"\s+", " ", line).strip(" •\t-") for line in text_content.splitlines()]
    candidates = []
    seen = set()
    for line in lines:
        if len(line) >= 25 and line.casefold() not in seen:
            candidates.append(line)
            seen.add(line.casefold())
        if len(candidates) == 3:
            break
    if not candidates:
        candidates = [re.sub(r"\s+", " ", text_content).strip()]

    summary = " · ".join(candidates)
    if len(summary) > 600:
        summary = summary[:597].rsplit(" ", 1)[0] + "..."
    return summary


def parse_ocr_date(value: str) -> str | None:
    match = re.search(
        r"\b(?:(\d{1,2})[./](\d{1,2})[./](\d{2,4})|(\d{4})-(\d{2})-(\d{2}))\b",
        value,
    )
    if match is None:
        return None
    if match.group(1):
        day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if year < 100:
            year += 2000
    else:
        year, month, day = int(match.group(4)), int(match.group(5)), int(match.group(6))
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def date_after_label(text_content: str, labels: tuple[str, ...]) -> str | None:
    lines = text_content.splitlines()
    for index, line in enumerate(lines):
        normalized_line = normalize_ocr_text(line)
        if any(normalize_ocr_text(label) in normalized_line for label in labels):
            for candidate in (line, lines[index + 1] if index + 1 < len(lines) else ""):
                parsed_date = parse_ocr_date(candidate)
                if parsed_date is not None:
                    return parsed_date
    return None


def find_insurer_domain(value: str) -> tuple[str, str] | None:
    normalized_value = re.sub(r"[^a-z0-9]+", " ", normalize_ocr_text(value)).strip()
    padded_value = f" {normalized_value} "
    for alias, provider, domain in sorted(
        INSURER_DOMAIN_ALIASES,
        key=lambda item: len(item[0]),
        reverse=True,
    ):
        normalized_alias = re.sub(r"[^a-z0-9]+", " ", normalize_ocr_text(alias)).strip()
        if f" {normalized_alias} " in padded_value:
            return provider, domain
    return None


def extract_policy_fields(text_content: str) -> dict[str, str]:
    fields = {}
    text_lower = normalize_ocr_text(text_content)

    for category, markers in POLICY_CATEGORY_MARKERS:
        if any(normalize_ocr_text(marker) in text_lower for marker in markers):
            fields["category"] = category
            fields["name"] = category
            break

    product_match = re.search(
        r"(?:versicherungsart|produkt(?:name)?|tarif(?:name|bezeichnung)?)\s*[:\-]\s*([^\n\r]{2,120})",
        text_content,
        re.IGNORECASE,
    )
    if product_match:
        fields["name"] = product_match.group(1).strip(" .,-")[:160]

    provider_match = re.search(
        r"(?:versicherer|versicherungsgesellschaft|anbieter)\s*[:\-]\s*([^\n\r]{2,80})",
        text_content,
        re.IGNORECASE,
    )
    known_insurer = find_insurer_domain(
        provider_match.group(1) if provider_match else text_content
    )
    if known_insurer is not None:
        fields["provider"], fields["provider_domain"] = known_insurer
    elif provider_match:
        fields["provider"] = provider_match.group(1).strip(" .,-")

    policy_number_match = re.search(
        r"(?:versicherungs(?:schein)?(?:-|\s)?nummer|versicherungs[-\s]?nr\.?|"
        r"policen[-\s]?nr\.?|policennummer|vertragsnummer|vertrags[-\s]?nr\.?)"
        r"\s*(?:[:#]\s*)?([A-Z0-9][A-Z0-9./-]{3,29})\b",
        text_content,
        re.IGNORECASE,
    )
    if policy_number_match:
        fields["policy_number"] = policy_number_match.group(1).strip(".,/")

    amount_pattern = re.compile(r"(?<!\d)(\d{1,3}(?:[.\s]\d{3})*|\d+)[,.](\d{2})(?!\d)")
    contribution_markers = ("beitrag", "prämie", "praemie", "zahlbetrag", "gesamtbetrag")
    for line in text_content.splitlines():
        line_lower = normalize_ocr_text(line)
        if not any(normalize_ocr_text(marker) in line_lower for marker in contribution_markers):
            continue
        amount_match = amount_pattern.search(line)
        if amount_match:
            amount = amount_match.group(0).replace(" ", "")
            if "," in amount:
                amount = amount.replace(".", "").replace(",", ".")
            fields["premium_amount"] = amount
        frequency_markers = (
            ("monthly", ("monatlich",)),
            ("quarterly", ("vierteljährlich", "vierteljaehrlich", "quartalsweise")),
            ("semiannual", ("halbjährlich", "halbjaehrlich",)),
            ("annual", ("jährlich", "jaehrlich",)),
            ("once", ("einmalig",)),
        )
        for frequency, markers in frequency_markers:
            if any(normalize_ocr_text(marker) in line_lower for marker in markers):
                fields["premium_frequency"] = frequency
                break
        if "premium_amount" in fields:
            break

    for field_name, labels in (
        ("start_date", ("versicherungsbeginn", "vertragsbeginn", "beginn des versicherungsschutzes")),
        ("end_date", ("versicherungsende", "vertragsende", "versicherungsablauf", "ablauf des versicherungsschutzes")),
    ):
        parsed_date = date_after_label(text_content, labels)
        if parsed_date is not None:
            fields[field_name] = parsed_date

    notice_match = re.search(
        r"k(?:u|ue)ndigungsfrist\b[^\d]{0,40}(\d{1,4})\s*(tage?|wochen?|monate?)",
        normalize_ocr_text(text_content),
        re.IGNORECASE,
    )
    if notice_match:
        notice_days = int(notice_match.group(1))
        unit = notice_match.group(2).casefold()
        if unit.startswith("woche"):
            notice_days *= 7
        elif unit.startswith("monat"):
            notice_days *= 30
        fields["cancellation_notice_days"] = str(notice_days)

    return fields


def analyze_uploaded_document(path: Path) -> DocumentAnalysis:
    text_content = extract_document_text(path)
    return DocumentAnalysis(
        suggested_type=suggest_document_type(text_content),
        summary=summarize_ocr_text(text_content),
        policy_fields=extract_policy_fields(text_content),
        document_date=date_after_label(
            text_content,
            ("rechnungsdatum", "ausstellungsdatum", "dokumentdatum", "erstellt am"),
        ),
    )


async def analyze_stored_document(stored_name: str) -> DocumentAnalysis:
    try:
        return await run_in_threadpool(analyze_uploaded_document, UPLOAD_DIR / stored_name)
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError, RuntimeError) as error:
        remove_document(stored_name)
        raise HTTPException(
            status_code=503,
            detail="Die lokale OCR konnte das Dokument nicht verarbeiten. Bitte versuche es erneut.",
        ) from error
    except OcrNotAvailableError:
        return DocumentAnalysis(suggested_type="Sonstiges", summary="", ocr_performed=False)
    except (pdfium.PdfiumError, OSError, ValueError, Image.DecompressionBombError) as error:
        remove_document(stored_name)
        raise HTTPException(
            status_code=400,
            detail=f"Das Dokument konnte nicht ausgewertet werden: {error}",
        ) from error


def get_policy_access(db: Session, policy_id: int, user_id: int) -> PolicyAccess | None:
    return db.scalar(
        select(PolicyAccess).where(
            PolicyAccess.policy_id == policy_id,
            PolicyAccess.user_id == user_id,
        )
    )


def can_edit_policy(
    db: Session,
    policy: Policy,
    user_id: int,
    *,
    for_update: bool = False,
) -> bool:
    if policy.owner_id == user_id:
        return True
    statement = select(PolicyAccess).where(
        PolicyAccess.policy_id == policy.id,
        PolicyAccess.user_id == user_id,
    )
    if for_update:
        statement = statement.with_for_update()
    access = db.scalar(statement)
    return access is not None and not access.read_only


def get_policy(db: Session, policy_id: int, owner_id: int, *, write: bool = False) -> Policy:
    statement = select(Policy).where(
        Policy.id == policy_id,
        or_(
            Policy.owner_id == owner_id,
            Policy.id.in_(
                select(PolicyAccess.policy_id).where(PolicyAccess.user_id == owner_id)
            ),
        ),
    )
    if write:
        statement = statement.with_for_update()
    policy = db.scalar(statement)
    if policy is None:
        raise HTTPException(status_code=404, detail="Police nicht gefunden.")
    if write and not can_edit_policy(db, policy, owner_id, for_update=True):
        raise HTTPException(status_code=403, detail="Du hast für diese Police nur Leserechte.")
    return policy


def get_owned_policy(db: Session, policy_id: int, owner_id: int) -> Policy:
    policy = db.scalar(
        select(Policy)
        .where(Policy.id == policy_id, Policy.owner_id == owner_id)
        .with_for_update()
    )
    if policy is None:
        raise HTTPException(status_code=404, detail="Police nicht gefunden.")
    return policy


def due_contract_policies(db: Session, user_id: int, today: date | None = None) -> list[Policy]:
    today = today or date.today()
    return list(
        db.scalars(
            select(Policy)
            .where(
                Policy.owner_id == user_id,
                Policy.end_date.is_not(None),
                Policy.end_date <= today,
                or_(
                    Policy.contract_reviewed_end_date.is_(None),
                    Policy.contract_reviewed_end_date != Policy.end_date,
                ),
            )
            .order_by(Policy.end_date, Policy.id)
        )
    )


def tutorial_path(user: User) -> str | None:
    if user.role == "admin" or user.must_change_password:
        return None
    return "/tutorial" if user.tutorial_version < TUTORIAL_VERSION else None


def contract_review_path(db: Session, user: User) -> str | None:
    if user.role == "admin" or user.must_change_password:
        return None
    return "/contract-review" if due_contract_policies(db, user.id) else None


def validate_share_percentage(percentage: Decimal) -> Decimal:
    if (
        not percentage.is_finite()
        or percentage < 0
        or percentage > 100
        or percentage != percentage.quantize(Decimal("0.01"))
    ):
        raise HTTPException(
            status_code=400,
            detail="Der Kostenanteil muss zwischen 0 und 100 liegen und höchstens zwei Nachkommastellen haben.",
        )
    return percentage


def total_shared_percentage(
    db: Session,
    policy_id: int,
    *,
    excluding_user_id: int | None = None,
) -> Decimal:
    statement = select(PolicyAccess.percentage).where(PolicyAccess.policy_id == policy_id)
    if excluding_user_id is not None:
        statement = statement.where(PolicyAccess.user_id != excluding_user_id)
    return sum(db.scalars(statement).all(), Decimal("0"))


@dataclass(frozen=True)
class PolicyCostShare:
    percentage: Decimal
    premium_amount: Decimal | None
    annual_amount: Decimal


def accessible_policies(db: Session, user_id: int) -> list[Policy]:
    return list(
        db.scalars(
            select(Policy)
            .where(
                or_(
                    Policy.owner_id == user_id,
                    Policy.id.in_(
                        select(PolicyAccess.policy_id).where(PolicyAccess.user_id == user_id)
                    ),
                )
            )
            .order_by(Policy.name)
        )
    )


class DuplicatePolicyPair(NamedTuple):
    first: Policy
    second: Policy
    reason: str


def normalize_duplicate_value(value: str | None) -> str:
    normalized = unicodedata.normalize(
        "NFKD",
        (value or "").replace("ß", "ss"),
    ).encode("ascii", "ignore").decode().casefold()
    return re.sub(r"[^a-z0-9]+", "", normalized)


CATEGORY_ALIASES = {
    "hausrat": "hausrat",
    "hausratversicherung": "hausrat",
    "kfz": "kfz",
    "kfzversicherung": "kfz",
    "kraftfahrzeug": "kfz",
    "kraftfahrzeugversicherung": "kfz",
    "haftpflicht": "haftpflicht",
    "haftpflichtversicherung": "haftpflicht",
    "privathaftpflicht": "haftpflicht",
    "privathaftpflichtversicherung": "haftpflicht",
    "privatehaftpflichtversicherung": "haftpflicht",
}


def normalize_category(value: str | None) -> str:
    normalized = normalize_duplicate_value(value)
    return CATEGORY_ALIASES.get(normalized, normalized)


def duplicate_policy_reason(first: Policy, second: Policy) -> str | None:
    reasons = []
    first_provider = normalize_duplicate_value(first.provider)
    second_provider = normalize_duplicate_value(second.provider)
    if first_provider and first_provider == second_provider:
        first_number = normalize_duplicate_value(first.policy_number)
        second_number = normalize_duplicate_value(second.policy_number)
        if first_number and second_number:
            if first_number == second_number:
                reasons.append("Gleiche Versicherungsnummer")
        else:
            first_name = normalize_duplicate_value(first.name)
            if (
                first_name
                and first_name == normalize_duplicate_value(second.name)
                and first.start_date is not None
                and first.start_date == second.start_date
            ):
                reasons.append("Gleicher Name und Vertragsbeginn")

    first_category = normalize_category(first.category)
    if first_category and first_category == normalize_category(second.category):
        reasons.append("Gleiche Versicherungsart")
    return "; ".join(reasons) if reasons else None


def find_duplicate_policy_pairs(policies: list[Policy]) -> list[DuplicatePolicyPair]:
    pairs = []
    for index, first in enumerate(policies):
        for second in policies[index + 1:]:
            reason = duplicate_policy_reason(first, second)
            if reason is not None:
                pairs.append(DuplicatePolicyPair(first, second, reason))
    return pairs


def user_policy_cost_shares(
    db: Session,
    policies: list[Policy],
    user_id: int,
) -> dict[int, PolicyCostShare]:
    if not policies:
        return {}

    policy_ids = [policy.id for policy in policies]
    access_rows = db.execute(
        select(PolicyAccess.policy_id, PolicyAccess.user_id, PolicyAccess.percentage).where(
            PolicyAccess.policy_id.in_(policy_ids)
        )
    ).all()
    accesses_by_policy: dict[int, list[tuple[int, Decimal]]] = {}
    for policy_id, access_user_id, percentage in access_rows:
        accesses_by_policy.setdefault(policy_id, []).append((access_user_id, percentage))

    costs: dict[int, PolicyCostShare] = {}
    for policy in policies:
        accesses = accesses_by_policy.get(policy.id, [])
        total_percentage = sum((percentage for _, percentage in accesses), Decimal("0"))
        if total_percentage > Decimal("100"):
            raise RuntimeError(f"Policy {policy.id} has cost shares exceeding 100%.")

        user_percentage = (
            Decimal("100") - total_percentage
            if policy.owner_id == user_id
            else next(
                (percentage for access_user_id, percentage in accesses if access_user_id == user_id),
                Decimal("0"),
            )
        )
        premium_amount = policy.premium_amount
        annual_amount = annual_cost(policy)
        if policy.owner_id == user_id:
            if premium_amount is not None:
                premium_amount -= sum(
                    (
                        (policy.premium_amount * percentage / Decimal("100")).quantize(
                            Decimal("0.01"),
                            rounding=ROUND_HALF_UP,
                        )
                        for _, percentage in accesses
                    ),
                    Decimal("0"),
                )
            annual_amount -= sum(
                (
                    (annual_cost(policy) * percentage / Decimal("100")).quantize(
                        Decimal("0.01"),
                        rounding=ROUND_HALF_UP,
                    )
                    for _, percentage in accesses
                ),
                Decimal("0"),
            )
        else:
            if premium_amount is not None:
                premium_amount = (premium_amount * user_percentage / Decimal("100")).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP,
                )
            annual_amount = (annual_amount * user_percentage / Decimal("100")).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP,
            )

        costs[policy.id] = PolicyCostShare(
            percentage=user_percentage,
            premium_amount=premium_amount,
            annual_amount=annual_amount,
        )
    return costs


POLICY_AUDIT_FIELDS = (
    ("Bezeichnung", "name"),
    ("Versicherer", "provider"),
    ("Versicherer-Domain", "provider_domain"),
    ("Versicherungsnummer", "policy_number"),
    ("Versicherungsart", "category"),
    ("Beitrag", "premium_amount"),
    ("Beitragsrhythmus", "premium_frequency"),
    ("Vertragsbeginn", "start_date"),
    ("Vertragsende", "end_date"),
    ("Kündigungsfrist", "cancellation_notice_days"),
    ("Notizen", "notes"),
)


def audit_value(value: object) -> str:
    if value is None or value == "":
        return "–"
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, (date, datetime)):
        return value.strftime("%d.%m.%Y")
    return str(value)


def policy_change_details(
    previous: Policy | None,
    proposed: Policy,
) -> dict[str, dict[str, str]]:
    changes = {}
    for label, field_name in POLICY_AUDIT_FIELDS:
        old_value = getattr(previous, field_name) if previous is not None else None
        new_value = getattr(proposed, field_name)
        if old_value == new_value:
            continue
        if field_name == "notes":
            changes[label] = {
                "alt": "Inhalt geändert" if old_value else "–",
                "neu": "Inhalt geändert" if new_value else "–",
            }
        else:
            changes[label] = {"alt": audit_value(old_value), "neu": audit_value(new_value)}
    return changes


def log_policy_change(
    db: Session,
    policy: Policy,
    actor: User,
    action: str,
    changes: dict[str, object] | None = None,
) -> None:
    db.add(
        PolicyChange(
            policy_id=policy.id,
            policy_name=policy.name,
            owner_id=policy.owner_id,
            actor_id=actor.id,
            actor_name=user_display_name(actor),
            action=action,
            changes=changes or {},
        )
    )


def log_admin_action(
    db: Session,
    actor: User,
    target: User,
    action: str,
    details: dict[str, str] | None = None,
) -> None:
    db.add(
        AdminAuditLog(
            actor_id=actor.id,
            actor_name=user_display_name(actor),
            target_user_id=target.id,
            target_username=target.username or "",
            target_name=user_display_name(target),
            action=action,
            details=details or {},
        )
    )


def policy_participant_costs(
    db: Session,
    policies: list[Policy],
) -> tuple[dict[int, list[PolicyParticipantCost]], list[PersonCostTotal]]:
    if not policies:
        return {}, []

    policy_ids = [policy.id for policy in policies]
    access_rows = db.execute(
        select(PolicyAccess.policy_id, PolicyAccess.user_id, PolicyAccess.percentage).where(
            PolicyAccess.policy_id.in_(policy_ids)
        )
    ).all()
    accesses_by_policy: dict[int, list[tuple[int, Decimal]]] = {}
    user_ids = {policy.owner_id for policy in policies}
    for policy_id, user_id, percentage in access_rows:
        accesses_by_policy.setdefault(policy_id, []).append((user_id, percentage))
        user_ids.add(user_id)

    users = {
        user.id: user
        for user in db.scalars(select(User).where(User.id.in_(user_ids)))
    }
    participants_by_policy: dict[int, list[PolicyParticipantCost]] = {}
    totals: dict[int, _PersonCostAccumulator] = {}
    for policy in policies:
        accesses = accesses_by_policy.get(policy.id, [])
        shared_percentage = sum((percentage for _, percentage in accesses), Decimal("0"))
        if shared_percentage > Decimal("100"):
            raise RuntimeError(f"Policy {policy.id} has cost shares exceeding 100%.")
        annual_amount = annual_cost(policy)
        shared_costs = [
            (
                user_id,
                percentage,
                (annual_amount * percentage / Decimal("100")).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP,
                ),
            )
            for user_id, percentage in accesses
        ]
        owner_amount = annual_amount - sum(
            (amount for _, _, amount in shared_costs),
            Decimal("0"),
        )
        people = [
            (policy.owner_id, Decimal("100") - shared_percentage, owner_amount),
            *shared_costs,
        ]
        policy_participants = []
        for user_id, percentage, person_amount in people:
            user = users[user_id]
            display_name = user_display_name(user)
            policy_participants.append(
                PolicyParticipantCost(
                    user_id=user.id,
                    display_name=display_name,
                    email=user.email,
                    percentage=percentage,
                    annual_amount=person_amount,
                )
            )
            total = totals.setdefault(
                user.id,
                _PersonCostAccumulator(display_name=display_name, email=user.email),
            )
            total.annual_amount += person_amount
            total.policy_ids.add(policy.id)
        participants_by_policy[policy.id] = policy_participants

    person_totals = [
        PersonCostTotal(
            user_id=user_id,
            display_name=values.display_name,
            email=values.email,
            annual_amount=values.annual_amount,
            policy_count=len(values.policy_ids),
        )
        for user_id, values in totals.items()
    ]
    person_totals.sort(key=lambda person: (-person.annual_amount, person.display_name.casefold()))
    return participants_by_policy, person_totals


def annual_cost_groups(
    policies: list[Policy],
    cost_shares: dict[int, PolicyCostShare],
    field_name: str,
    empty_label: str,
) -> list[CostGroup]:
    totals: dict[str, tuple[Decimal, set[int]]] = {}
    for policy in policies:
        label = getattr(policy, field_name) or empty_label
        amount, policy_ids = totals.get(label, (Decimal("0"), set()))
        totals[label] = (
            amount + cost_shares[policy.id].annual_amount,
            policy_ids | {policy.id},
        )
    groups = [
        CostGroup(label, amount, len(policy_ids))
        for label, (amount, policy_ids) in totals.items()
    ]
    groups.sort(key=lambda group: (-group.annual_amount, group.label.casefold()))
    return groups


def group_documents_by_document_date(
    documents: list[PolicyDocument],
) -> list[DocumentYearGroup]:
    groups: dict[int, dict[int, list[PolicyDocument]]] = {}
    for document in documents:
        groups.setdefault(document.document_date.year, {}).setdefault(
            document.document_date.month,
            [],
        ).append(document)
    return [
        DocumentYearGroup(
            str(year),
            [
                DocumentMonthGroup(MONTH_NAMES[month - 1], groups[year][month])
                for month in sorted(groups[year], reverse=True)
            ],
        )
        for year in sorted(groups, reverse=True)
    ]


app = FastAPI(title="Policenakte", version=APP_VERSION)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")
templates.env.finalize = protect_dynamic
templates.env.globals.update(
    app_version=APP_VERSION,
    app_release_status=APP_RELEASE_STATUS,
)
templates.env.filters["eur"] = euro
templates.env.filters["i18n"] = translate_dynamic
templates.env.filters["annual_cost"] = annual_cost
templates.env.filters["date_de"] = lambda value: value.strftime("%d.%m.%Y") if value else "–"
templates.env.filters["cancel_by"] = cancellation_date


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    if should_redirect_to_login(request):
        response = RedirectResponse("/login", status_code=303)
    elif request.session.get("must_change_password") and request.url.path not in {
        "/settings",
        "/settings/password",
        "/logout",
        "/language",
    } and not request.url.path.startswith("/static/"):
        response = RedirectResponse("/settings?password_required=1", status_code=303)
    elif request.session.get("user_role") == "admin" and request.url.path not in {
        "/admin",
        "/settings",
        "/settings/password",
        "/logout",
        "/language",
    } and not request.url.path.startswith(("/admin/", "/static/")):
        response = RedirectResponse("/admin", status_code=303)
    else:
        with translation_context(request.session.get("language") == "en"):
            response = await call_next(request)
    if (
        request.session.get("language") == "en"
        and "text/html" in response.headers.get("content-type", "")
        and hasattr(response, "body")
    ):
        response.body = translate_html(response.body.decode("utf-8")).encode("utf-8")
        response.headers["content-length"] = str(len(response.body))
    elif (
        request.session.get("language") == "en"
        and "application/json" in response.headers.get("content-type", "")
        and hasattr(response, "body")
    ):
        try:
            payload = json.loads(response.body)
            if isinstance(payload, dict) and isinstance(payload.get("detail"), str):
                payload["detail"] = translate_text(payload["detail"])
                response.body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                response.headers["content-length"] = str(len(response.body))
        except (TypeError, ValueError, UnicodeDecodeError):
            pass
    is_preview_file = request.url.path.endswith("/file")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN" if is_preview_file else "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    frame_ancestors = "'self'" if is_preview_file else "'none'"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'self'; style-src 'self'; img-src 'self' data: https:; "
        f"frame-src 'self'; form-action 'self'; frame-ancestors {frame_ancestors}"
    )
    return response


app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("APP_SECRET_KEY") or secrets.token_urlsafe(32),
    same_site="lax",
    https_only=False,
)


@app.on_event("startup")
def initialize_storage():
    if not os.getenv("APP_SECRET_KEY"):
        raise RuntimeError("APP_SECRET_KEY muss gesetzt sein.")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE policies ADD COLUMN IF NOT EXISTS provider_domain VARCHAR(255)"))
        connection.execute(
            text(
                "ALTER TABLE policies ADD COLUMN IF NOT EXISTS "
                "owner_id INTEGER REFERENCES users(id) ON DELETE CASCADE"
            )
        )
        connection.execute(
            text("CREATE INDEX IF NOT EXISTS ix_policies_owner_id ON policies (owner_id)")
        )
        connection.execute(
            text(
                "UPDATE policies SET owner_id = (SELECT id FROM users ORDER BY id LIMIT 1) "
                "WHERE owner_id IS NULL AND EXISTS (SELECT 1 FROM users)"
            )
        )
        connection.execute(
            text(
                "DO $$ BEGIN "
                "IF EXISTS (SELECT 1 FROM policies WHERE owner_id IS NULL) THEN "
                "RAISE EXCEPTION 'Cannot assign existing policies: no user account exists'; "
                "END IF; "
                "END $$"
            )
        )
        connection.execute(text("ALTER TABLE policies ALTER COLUMN owner_id SET NOT NULL"))
        connection.execute(
            text("ALTER TABLE users ADD COLUMN IF NOT EXISTS full_name VARCHAR(120)")
        )
        connection.execute(
            text("ALTER TABLE users ADD COLUMN IF NOT EXISTS username VARCHAR(32)")
        )
        connection.execute(
            text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username)")
        )
        connection.execute(text("ALTER TABLE users ALTER COLUMN email DROP NOT NULL"))
        connection.execute(
            text(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS "
                "must_change_password BOOLEAN NOT NULL DEFAULT FALSE"
            )
        )
        connection.execute(
            text(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS "
                "is_active BOOLEAN NOT NULL DEFAULT TRUE"
            )
        )
        connection.execute(
            text("ALTER TABLE users ADD COLUMN IF NOT EXISTS auth_version INTEGER NOT NULL DEFAULT 1")
        )
        connection.execute(
            text("ALTER TABLE users ADD COLUMN IF NOT EXISTS tutorial_version INTEGER NOT NULL DEFAULT 0")
        )
        connection.execute(
            text(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS "
                "theme VARCHAR(10) NOT NULL DEFAULT 'light'"
            )
        )
        connection.execute(
            text(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS "
                "language VARCHAR(10) NOT NULL DEFAULT 'de'"
            )
        )
        connection.execute(
            text("ALTER TABLE policy_documents ADD COLUMN IF NOT EXISTS summary TEXT")
        )
        connection.execute(
            text(
                "ALTER TABLE policy_documents ADD COLUMN IF NOT EXISTS "
                "ocr_confirmed BOOLEAN NOT NULL DEFAULT TRUE"
            )
        )
        connection.execute(
            text(
                "ALTER TABLE policy_documents ADD COLUMN IF NOT EXISTS "
                "ocr_performed BOOLEAN NOT NULL DEFAULT TRUE"
            )
        )
        connection.execute(
            text(
                "ALTER TABLE policies ADD COLUMN IF NOT EXISTS "
                "reminders_enabled BOOLEAN NOT NULL DEFAULT FALSE"
            )
        )
        connection.execute(
            text("ALTER TABLE policies ADD COLUMN IF NOT EXISTS last_reminder_payment_date DATE")
        )
        connection.execute(
            text("ALTER TABLE policies ADD COLUMN IF NOT EXISTS contract_reviewed_end_date DATE")
        )
        connection.execute(
            text(
                "ALTER TABLE policy_access ADD COLUMN IF NOT EXISTS "
                "read_only BOOLEAN NOT NULL DEFAULT FALSE"
            )
        )


# ============ AUTH ROUTES ============

@app.get("/register")
def register_page(request: Request):
    """Show registration form."""
    return templates.TemplateResponse(
        request,
        "register.html",
        templates_context(request),
    )


@app.post("/register")
def register(
    request: Request,
    full_name: str = Form(..., min_length=1, max_length=120),
    email: str = Form(...),
    password: str = Form(...),
    password_confirm: str = Form(...),
    csrf: str = Form(...),
    db: Session = Depends(get_db),
):
    """Handle user registration."""
    validate_csrf(request, csrf)

    full_name = full_name.strip()
    if not full_name:
        raise HTTPException(status_code=400, detail="Bitte deinen Klarnamen eingeben.")
    
    # Validate email
    email = validate_user_email(email)
    
    # Check password length
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Passwort muss mindestens 8 Zeichen lang sein.")
    
    # Check passwords match
    if password != password_confirm:
        raise HTTPException(status_code=400, detail="Passwörter stimmen nicht überein.")
    
    # Check if user already exists
    existing_user = db.scalar(select(User).where(User.email == email))
    if existing_user:
        raise HTTPException(status_code=400, detail="Diese E-Mail-Adresse ist bereits registriert.")
    
    # Create user
    verification_token = generate_token()
    user = User(
        email=email,
        full_name=full_name,
        theme="light",
        password_hash=hash_password(password),
        role="user",  # Default role
        tutorial_version=0,
        is_verified=False,
        verification_token=verification_token,
    )
    db.add(user)
    db.commit()
    
    # Send verification email
    send_verification_email(user)
    
    return templates.TemplateResponse(
        request,
        "registration_success.html",
        templates_context(request, email=email),
    )


@app.get("/verify-email")
def verify_email(request: Request, token: str, db: Session = Depends(get_db)):
    """Verify user email with token."""
    user = db.scalar(select(User).where(User.verification_token == token))
    if user is None:
        raise HTTPException(status_code=400, detail="Ungültiger oder abgelaufener Bestätigungslink.")
    
    user.is_verified = True
    user.verification_token = None
    db.commit()
    
    return templates.TemplateResponse(
        request,
        "email_verified.html",
        templates_context(request, email=user.email),
    )


@app.post("/language")
def set_language(
    request: Request,
    csrf: str = Form(...),
    language: str = Form(...),
    next_path: str = Form("/", alias="next"),
    current_user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
):
    """Store the UI language for the current session and user."""
    validate_csrf(request, csrf)
    if language not in {"de", "en"}:
        raise HTTPException(status_code=400, detail="Ungültige Sprache.")
    if current_user is not None:
        current_user.language = language
        db.commit()
    request.session["language"] = language
    if not next_path.startswith("/") or next_path.startswith("//"):
        next_path = "/"
    return RedirectResponse(next_path, status_code=303)


@app.get("/login")
def login_page(request: Request):
    """Show login form."""
    return templates.TemplateResponse(
        request,
        "login.html",
        templates_context(request),
    )


@app.post("/login")
def login(
    request: Request,
    identifier: str = Form(..., alias="email"),
    password: str = Form(...),
    csrf: str = Form(...),
    db: Session = Depends(get_db),
):
    """Handle user login."""
    validate_csrf(request, csrf)
    
    user = find_user_for_login(db, identifier)
    
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Anmeldename oder Passwort ist falsch.")
    
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Dieses Benutzerkonto ist deaktiviert.")

    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Bitte bestätige zuerst dein Konto.")
    
    # Set session
    request.session["user_id"] = user.id
    request.session["user_email"] = user.email
    request.session["user_name"] = user_display_name(user)
    request.session["user_theme"] = user.theme
    request.session["language"] = user.language if user.language in {"de", "en"} else "de"
    request.session["user_role"] = user.role
    request.session["auth_version"] = user.auth_version
    request.session["must_change_password"] = user.must_change_password
    
    if user.must_change_password:
        return RedirectResponse("/settings?password_required=1", status_code=303)
    if user.role == "admin":
        return RedirectResponse("/admin", status_code=303)
    tutorial = tutorial_path(user)
    if tutorial:
        return RedirectResponse(tutorial, status_code=303)
    review_path = contract_review_path(db, user)
    if review_path:
        return RedirectResponse(review_path, status_code=303)
    return RedirectResponse("/", status_code=303)


@app.get("/tutorial")
def tutorial_page(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.tutorial_version >= TUTORIAL_VERSION:
        return RedirectResponse(contract_review_path(db, current_user) or "/", status_code=303)
    tutorial_steps = [
        step
        for step in TUTORIAL_STEPS
        if step["version"] > current_user.tutorial_version
    ]
    return templates.TemplateResponse(
        request,
        "tutorial.html",
        templates_context(
            request,
            tutorial_steps=tutorial_steps,
            first_tutorial=current_user.tutorial_version == 0,
        ),
    )


@app.post("/tutorial/complete")
def complete_tutorial(
    request: Request,
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    current_user.tutorial_version = max(current_user.tutorial_version, TUTORIAL_VERSION)
    db.commit()
    return RedirectResponse(contract_review_path(db, current_user) or "/", status_code=303)


@app.get("/contract-review")
def contract_review_page(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policies = due_contract_policies(db, current_user.id)
    if not policies:
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(
        request,
        "contract_review.html",
        templates_context(request, policies=policies),
    )


@app.post("/contract-review/{policy_id}")
def review_contract(
    policy_id: int,
    request: Request,
    decision: str = Form(...),
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    if decision not in {"continue", "extend"}:
        raise HTTPException(status_code=400, detail="Bitte eine gültige Vertragsentscheidung wählen.")
    policy = get_owned_policy(db, policy_id, current_user.id)
    today = date.today()
    if policy.end_date is None or policy.end_date > today:
        raise HTTPException(status_code=400, detail="Für diese Police ist keine Vertragsprüfung fällig.")

    old_end_date = policy.end_date
    if decision == "extend":
        policy.end_date = add_months(old_end_date, 12)
        action = "Vertrag um ein Jahr verlängert"
        changes = {
            "Vertragsende": {
                "alt": audit_value(old_end_date),
                "neu": audit_value(policy.end_date),
            }
        }
    else:
        action = "Vertrag als bestehend bestätigt"
        changes = {
            "Vertragsprüfung": {
                "alt": "Ausstehend",
                "neu": "Besteht weiter",
            }
        }
    policy.contract_reviewed_end_date = old_end_date
    log_policy_change(db, policy, current_user, action, changes)
    db.commit()
    remaining_policies = [
        due_policy
        for due_policy in due_contract_policies(db, current_user.id)
        if due_policy.id != policy.id
    ]
    return RedirectResponse(
        "/contract-review" if remaining_policies else "/",
        status_code=303,
    )


@app.post("/logout")
def logout(request: Request, csrf: str = Form(...)):
    """Handle user logout."""
    validate_csrf(request, csrf)
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@app.get("/settings")
def user_settings_page(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    return templates.TemplateResponse(
        request,
        "settings.html",
        templates_context(
            request,
            current_user=current_user,
            saved=request.query_params.get("saved") == "1",
            password_required=request.query_params.get("password_required") == "1",
            password_changed=request.query_params.get("password_changed") == "1",
        ),
    )


@app.post("/settings")
def save_user_settings(
    request: Request,
    full_name: str = Form(..., min_length=1, max_length=120),
    theme: str = Form(...),
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    full_name = full_name.strip()
    if not full_name:
        raise HTTPException(status_code=400, detail="Bitte deinen Klarnamen eingeben.")
    if theme not in THEME_OPTIONS:
        raise HTTPException(status_code=400, detail="Bitte ein gültiges Farbschema auswählen.")

    current_user.full_name = full_name
    current_user.theme = theme
    db.commit()
    request.session["user_name"] = full_name
    request.session["user_theme"] = theme
    return RedirectResponse("/settings?saved=1", status_code=303)


@app.post("/settings/password")
def change_password(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    password_confirm: str = Form(...),
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    if not verify_password(current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Das aktuelle Passwort ist falsch.")
    if len(new_password) < 8:
        raise HTTPException(status_code=400, detail="Passwort muss mindestens 8 Zeichen lang sein.")
    if new_password != password_confirm:
        raise HTTPException(status_code=400, detail="Passwörter stimmen nicht überein.")
    if verify_password(new_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Bitte ein neues Passwort wählen.")

    current_user.password_hash = hash_password(new_password)
    current_user.auth_version += 1
    current_user.must_change_password = False
    db.commit()
    request.session["auth_version"] = current_user.auth_version
    request.session["must_change_password"] = False
    tutorial = tutorial_path(current_user)
    if tutorial:
        return RedirectResponse(tutorial, status_code=303)
    review_path = contract_review_path(db, current_user)
    if review_path:
        return RedirectResponse(review_path, status_code=303)
    return RedirectResponse("/settings?password_changed=1", status_code=303)


@app.get("/forgot-password")
def forgot_password_page(request: Request):
    """Show forgot password form."""
    return templates.TemplateResponse(
        request,
        "forgot_password.html",
        templates_context(request),
    )


@app.post("/forgot-password")
def forgot_password(
    request: Request,
    email: str = Form(...),
    csrf: str = Form(...),
    db: Session = Depends(get_db),
):
    """Handle password reset request."""
    validate_csrf(request, csrf)
    
    email = validate_user_email(email)
    user = db.scalar(select(User).where(User.email == email))
    
    # Always show success message (don't reveal if email exists)
    if user and user.email:
        user.reset_token = generate_token()
        user.reset_token_expires = datetime.now(timezone.utc) + timedelta(hours=1)
        db.commit()
        send_password_reset_email(user)
    
    return templates.TemplateResponse(
        request,
        "password_reset_requested.html",
        templates_context(request),
    )


@app.get("/reset-password")
def reset_password_page(request: Request, token: str, db: Session = Depends(get_db)):
    """Show password reset form."""
    user = db.scalar(select(User).where(User.reset_token == token))
    if user is None:
        raise HTTPException(status_code=400, detail="Ungültiger oder abgelaufener Link.")
    
    if user.reset_token_expires and user.reset_token_expires < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Dieser Link ist abgelaufen.")
    
    return templates.TemplateResponse(
        request,
        "reset_password.html",
        templates_context(request, token=token),
    )


@app.post("/reset-password")
def reset_password(
    request: Request,
    token: str = Form(...),
    password: str = Form(...),
    password_confirm: str = Form(...),
    csrf: str = Form(...),
    db: Session = Depends(get_db),
):
    """Handle password reset."""
    validate_csrf(request, csrf)
    
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Passwort muss mindestens 8 Zeichen lang sein.")
    
    if password != password_confirm:
        raise HTTPException(status_code=400, detail="Passwörter stimmen nicht überein.")
    
    user = db.scalar(select(User).where(User.reset_token == token))
    if user is None:
        raise HTTPException(status_code=400, detail="Ungültiger oder abgelaufener Link.")
    
    if user.reset_token_expires and user.reset_token_expires < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Dieser Link ist abgelaufen.")
    
    user.password_hash = hash_password(password)
    user.auth_version += 1
    user.must_change_password = False
    user.reset_token = None
    user.reset_token_expires = None
    db.commit()
    
    return templates.TemplateResponse(
        request,
        "password_reset_success.html",
        templates_context(request),
    )


@app.get("/admin")
def admin_dashboard(
    request: Request,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    recent_actions = list(
        db.scalars(
            select(AdminAuditLog)
            .order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc())
            .limit(20)
        )
    )
    return templates.TemplateResponse(
        request,
        "admin_dashboard.html",
        templates_context(
            request,
            user_count=db.scalar(select(func.count(User.id))) or 0,
            active_user_count=db.scalar(
                select(func.count(User.id)).where(User.is_active.is_(True))
            )
            or 0,
            unverified_user_count=db.scalar(
                select(func.count(User.id)).where(User.is_verified.is_(False))
            )
            or 0,
            admin_count=db.scalar(
                select(func.count(User.id)).where(User.role == "admin")
            )
            or 0,
            policy_count=db.scalar(select(func.count(Policy.id))) or 0,
            document_count=db.scalar(select(func.count(PolicyDocument.id))) or 0,
            recent_actions=recent_actions,
        ),
    )


@app.get("/admin/users")
def admin_users_page(
    request: Request,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = list(db.scalars(select(User).order_by(User.created_at.desc(), User.id.desc())))
    return templates.TemplateResponse(
        request,
        "admin_users.html",
        templates_context(
            request,
            current_user=current_user,
            users=users,
            created=request.query_params.get("created") == "1",
            updated=request.query_params.get("updated") == "1",
        ),
    )


@app.post("/admin/users")
def create_local_user(
    request: Request,
    username: str = Form(...),
    full_name: str = Form(..., min_length=1, max_length=120),
    temporary_password: str = Form(...),
    role: str = Form("user"),
    csrf: str = Form(...),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    username = validate_username(username)
    full_name = full_name.strip()
    if not full_name:
        raise HTTPException(status_code=400, detail="Bitte einen Klarnamen eingeben.")
    if len(temporary_password) < 8:
        raise HTTPException(status_code=400, detail="Das Startpasswort muss mindestens 8 Zeichen lang sein.")
    if role not in {"user", "admin"}:
        raise HTTPException(status_code=400, detail="Ungültige Benutzerrolle.")
    if db.scalar(select(User.id).where(User.username == username)) is not None:
        raise HTTPException(status_code=409, detail="Dieser Benutzername ist bereits vergeben.")

    user = User(
        email=None,
        username=username,
        full_name=full_name,
        password_hash=hash_password(temporary_password),
        role=role,
        is_verified=True,
        is_active=True,
        must_change_password=True,
    )
    db.add(user)
    try:
        db.flush()
        log_admin_action(db, current_user, user, "Benutzerkonto angelegt")
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="Der Benutzername ist bereits vergeben.") from error
    return RedirectResponse("/admin/users?created=1", status_code=303)


@app.post("/admin/users/{user_id}/role")
def update_user_role(
    user_id: int,
    request: Request,
    role: str = Form(...),
    csrf: str = Form(...),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    if role not in {"user", "admin"}:
        raise HTTPException(status_code=400, detail="Ungültige Benutzerrolle.")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Benutzerkonto nicht gefunden.")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="Die eigene Administratorrolle kann hier nicht geändert werden.")
    if user.role == "admin" and user.is_active and role != "admin":
        active_admins = db.scalar(
            select(func.count(User.id)).where(
                User.role == "admin",
                User.is_active.is_(True),
            )
        ) or 0
        if active_admins <= 1:
            raise HTTPException(status_code=400, detail="Der letzte aktive Administrator kann nicht herabgestuft werden.")
    old_role = user.role
    user.role = role
    role_labels = {"admin": "Administrator", "user": "Benutzer"}
    log_admin_action(
        db,
        current_user,
        user,
        "Benutzerrolle geändert",
        {"Rolle": f"{role_labels.get(old_role, old_role)} → {role_labels[role]}"},
    )
    user.auth_version += 1
    db.commit()
    return RedirectResponse("/admin/users?updated=1", status_code=303)


@app.post("/admin/users/{user_id}/active")
def toggle_user_active(
    user_id: int,
    request: Request,
    csrf: str = Form(...),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Benutzerkonto nicht gefunden.")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="Das eigene Konto kann nicht deaktiviert werden.")
    if user.is_active and user.role == "admin":
        active_admins = db.scalar(
            select(func.count(User.id)).where(
                User.role == "admin",
                User.is_active.is_(True),
            )
        ) or 0
        if active_admins <= 1:
            raise HTTPException(status_code=400, detail="Der letzte aktive Administrator kann nicht deaktiviert werden.")
    old_status = "Aktiv" if user.is_active else "Deaktiviert"
    user.is_active = not user.is_active
    log_admin_action(
        db,
        current_user,
        user,
        "Benutzerkonto aktiviert" if user.is_active else "Benutzerkonto deaktiviert",
        {"Status": f"{old_status} → {'Aktiv' if user.is_active else 'Deaktiviert'}"},
    )
    user.auth_version += 1
    db.commit()
    return RedirectResponse("/admin/users?updated=1", status_code=303)


@app.post("/admin/users/{user_id}/password")
def reset_user_password(
    user_id: int,
    request: Request,
    temporary_password: str = Form(...),
    csrf: str = Form(...),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Benutzerkonto nicht gefunden.")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="Das eigene Passwort änderst du in den Profileinstellungen.")
    if len(temporary_password) < 8:
        raise HTTPException(status_code=400, detail="Das Startpasswort muss mindestens 8 Zeichen lang sein.")
    user.password_hash = hash_password(temporary_password)
    log_admin_action(db, current_user, user, "Temporäres Passwort gesetzt")
    user.auth_version += 1
    user.must_change_password = True
    user.reset_token = None
    user.reset_token_expires = None
    db.commit()
    return RedirectResponse("/admin/users?updated=1", status_code=303)


@app.get("/")
def dashboard(
    request: Request,
    current_user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
):
    if current_user is None:
        return templates.TemplateResponse(
            request,
            "home.html",
            templates_context(request),
        )
    if current_user.role == "admin":
        return RedirectResponse("/admin", status_code=303)
    policies = accessible_policies(db, current_user.id)
    cost_shares = user_policy_cost_shares(db, policies, current_user.id)
    today = date.today()
    reminders = [
        (policy, cancellation_date(policy))
        for policy in policies
        if cancellation_date(policy) is not None
        and cancellation_date(policy) <= today + timedelta(days=90)
        and policy.end_date >= today
    ]
    reminders.sort(key=lambda item: item[1])
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        templates_context(
            request,
            policies=policies,
            cost_shares=cost_shares,
            reminders=reminders,
            annual_total=sum(
                (share.annual_amount for share in cost_shares.values()),
                Decimal("0"),
            ),
        ),
    )


@app.get("/calendar")
def payment_calendar(
    request: Request,
    month: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    selected_month = date.today().replace(day=1)
    if month:
        try:
            selected_month = date.fromisoformat(f"{month}-01")
        except ValueError as error:
            raise HTTPException(status_code=400, detail="Ungültiger Monat. Bitte YYYY-MM verwenden.") from error
        if selected_month.day != 1 or len(month) != 7:
            raise HTTPException(status_code=400, detail="Ungültiger Monat. Bitte YYYY-MM verwenden.")

    policies = accessible_policies(db, current_user.id)
    cost_shares = user_policy_cost_shares(db, policies, current_user.id)
    events = []
    for policy in policies:
        for due_date in scheduled_payment_dates(policy, selected_month):
            events.append((due_date, policy))
    events.sort(key=lambda event: (event[0], event[1].name))
    events_by_day: dict[date, list[Policy]] = {}
    for due_date, policy in events:
        events_by_day.setdefault(due_date, []).append(policy)
    month_grid = calendar.Calendar(firstweekday=0).monthdatescalendar(selected_month.year, selected_month.month)
    missing_start_date = [
        policy
        for policy in policies
        if policy.premium_amount is not None
        and policy.start_date is None
        and policy.premium_frequency in (*BILLING_INTERVAL_MONTHS, "once")
    ]
    upcoming_payments = sorted(
        (
            (due_date, policy)
            for policy in policies
            for due_date in next_payment_dates(policy, date.today(), 5)
        ),
        key=lambda event: (event[0], event[1].name),
    )[:5]
    return templates.TemplateResponse(
        request,
        "calendar.html",
        templates_context(
            request,
            selected_month=selected_month,
            month_title=f"{MONTH_NAMES[selected_month.month - 1]} {selected_month.year}",
            month_grid=month_grid,
            weekday_names=WEEKDAY_NAMES,
            events_by_day=events_by_day,
            cost_shares=cost_shares,
            missing_start_date=missing_start_date,
            upcoming_payments=upcoming_payments,
            prev_month=add_months(selected_month, -1).strftime("%Y-%m"),
            next_month=add_months(selected_month, 1).strftime("%Y-%m"),
        ),
    )


@app.get("/family")
def family_overview(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policies = accessible_policies(db, current_user.id)
    participants_by_policy, person_totals = policy_participant_costs(db, policies)
    return templates.TemplateResponse(
        request,
        "family.html",
        templates_context(
            request,
            policies=policies,
            participants_by_policy=participants_by_policy,
            person_totals=person_totals,
            annual_total=sum((annual_cost(policy) for policy in policies), Decimal("0")),
        ),
    )


@app.get("/costs")
def cost_overview(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policies = accessible_policies(db, current_user.id)
    cost_shares = user_policy_cost_shares(db, policies, current_user.id)
    return templates.TemplateResponse(
        request,
        "costs.html",
        templates_context(
            request,
            policies=policies,
            cost_shares=cost_shares,
            category_groups=annual_cost_groups(
                policies,
                cost_shares,
                "category",
                "Nicht kategorisiert",
            ),
            provider_groups=annual_cost_groups(
                policies,
                cost_shares,
                "provider",
                "Nicht angegeben",
            ),
            annual_total=sum(
                (share.annual_amount for share in cost_shares.values()),
                Decimal("0"),
            ),
        ),
    )


@app.get("/history")
def change_history(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policies = accessible_policies(db, current_user.id)
    policy_ids = [policy.id for policy in policies]
    changes = list(
        db.scalars(
            select(PolicyChange)
            .where(
                or_(
                    PolicyChange.owner_id == current_user.id,
                    PolicyChange.actor_id == current_user.id,
                    PolicyChange.policy_id.in_(policy_ids),
                )
            )
            .order_by(PolicyChange.created_at.desc(), PolicyChange.id.desc())
            .limit(100)
        )
    )
    policy_names = {policy.id: policy.name for policy in policies}
    return templates.TemplateResponse(
        request,
        "history.html",
        templates_context(
            request,
            changes=changes,
            policy_names=policy_names,
        ),
    )


@app.get("/policies")
def policies_page(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policies = accessible_policies(db, current_user.id)
    cost_shares = user_policy_cost_shares(db, policies, current_user.id)
    duplicate_pairs = find_duplicate_policy_pairs(policies)
    duplicate_policy_ids = {
        policy_id
        for pair in duplicate_pairs
        for policy_id in (pair.first.id, pair.second.id)
    }
    return templates.TemplateResponse(
        request,
        "policies.html",
        templates_context(
            request,
            policies=policies,
            cost_shares=cost_shares,
            duplicate_pairs=duplicate_pairs,
            duplicate_policy_ids=duplicate_policy_ids,
        ),
    )


@app.get("/policies/new")
def new_policy_page(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    return templates.TemplateResponse(
        request,
        "policy_form.html",
        templates_context(
            request,
            policy=None,
            frequencies=FREQUENCIES,
            categories=INSURANCE_CATEGORIES,
            document_types=DOCUMENT_TYPES,
            today=date.today().isoformat(),
        ),
    )


@app.post("/policies/new/analyze")
async def analyze_new_policy_document(
    request: Request,
    csrf: str = Form(...),
    document: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    validate_csrf(request, csrf)
    stored_name, _ = await store_document(document)
    if stored_name is None:
        raise HTTPException(status_code=400, detail="Bitte ein Dokument auswählen.")
    analysis = await analyze_stored_document(stored_name)
    remove_document(stored_name)
    return JSONResponse(
        {
            "fields": analysis.policy_fields,
            "document_type": analysis.suggested_type,
            "summary": analysis.summary,
            "document_date": analysis.document_date or date.today().isoformat(),
            "has_text": analysis.ocr_performed and not analysis.summary.startswith("Kein lesbarer Text"),
            "ocr_performed": analysis.ocr_performed,
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/policies/new")
async def create_policy(
    request: Request,
    name: str = Form(...),
    provider: str = Form(...),
    provider_domain: str = Form(""),
    policy_number: str = Form(""),
    category: str = Form(""),
    custom_category: Annotated[str, Form()] = "",
    premium_amount: Decimal | None = Form(None),
    premium_frequency: str = Form("annual"),
    start_date: date | None = Form(None),
    end_date: date | None = Form(None),
    cancellation_notice_days: int = Form(90),
    notes: str = Form(""),
    document_type: str = Form("Sonstiges"),
    document_date: date | None = Form(None),
    document_summary: str = Form(""),
    csrf: str = Form(...),
    document: UploadFile | None = File(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    selected_category = resolve_category(category, custom_category)
    if premium_frequency not in FREQUENCIES or cancellation_notice_days < 0:
        raise HTTPException(status_code=400, detail="Bitte Beitragsrhythmus und Kündigungsfrist prüfen.")
    if premium_amount is not None and premium_amount < 0:
        raise HTTPException(status_code=400, detail="Der Beitrag darf nicht negativ sein.")
    if document_summary and len(document_summary) > 600:
        raise HTTPException(status_code=400, detail="Die Dokumentzusammenfassung darf höchstens 600 Zeichen lang sein.")
    if document is not None and document.filename and document_type not in DOCUMENT_TYPES:
        raise HTTPException(status_code=400, detail="Bitte eine gültige Dokumentart auswählen.")

    stored_name, original_name = await store_document(document)
    manual_review = (
        document_needs_manual_review(UPLOAD_DIR / stored_name)
        if stored_name is not None
        else False
    )
    policy = Policy(
        owner_id=current_user.id,
        name=name.strip(),
        provider=provider.strip(),
        provider_domain=validate_provider_domain(provider_domain),
        policy_number=policy_number.strip(),
        category=selected_category,
        premium_amount=premium_amount,
        premium_frequency=premium_frequency,
        start_date=start_date,
        end_date=end_date,
        cancellation_notice_days=cancellation_notice_days,
        notes=notes.strip(),
    )
    db.add(policy)
    try:
        db.flush()
        log_policy_change(
            db,
            policy,
            current_user,
            "Police angelegt",
            policy_change_details(None, policy),
        )
        if stored_name is not None and original_name is not None:
            db.add(
                PolicyDocument(
                    policy_id=policy.id,
                    document_name=stored_name,
                    original_name=original_name,
                    document_type=document_type,
                    document_date=document_date or date.today(),
                    summary=document_summary.strip() or None,
                    ocr_confirmed=not manual_review,
                    ocr_performed=not manual_review,
                )
            )
            log_policy_change(
                db,
                policy,
                current_user,
                "Dokument zur Prüfung hochgeladen" if manual_review else "Dokument abgelegt",
                {"Dokument": {"alt": "–", "neu": original_name}},
            )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        remove_document(stored_name)
        raise
    return RedirectResponse(
        f"/policies/{policy.id}" if manual_review else "/policies",
        status_code=303,
    )


@app.get("/policies/{policy_id}")
def policy_detail(
    policy_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policy = get_policy(db, policy_id, current_user.id)
    accesses = list(
        db.scalars(
            select(PolicyAccess)
            .where(PolicyAccess.policy_id == policy_id)
            .order_by(PolicyAccess.id)
        )
    )
    current_access = get_policy_access(db, policy.id, current_user.id)
    can_edit = policy.owner_id == current_user.id or (
        current_access is not None and not current_access.read_only
    )
    cost_share = user_policy_cost_shares(db, [policy], current_user.id)[policy.id]
    owner_percentage = Decimal("100") - sum(
        (access.percentage for access in accesses),
        Decimal("0"),
    )
    documents = list(
        db.scalars(
            select(PolicyDocument)
            .where(
                PolicyDocument.policy_id == policy_id,
                PolicyDocument.ocr_confirmed.is_(True),
            )
            .order_by(
                PolicyDocument.document_date.desc(),
                PolicyDocument.uploaded_at.desc(),
                PolicyDocument.id.desc(),
            )
        )
    )
    pending_documents = list(
        db.scalars(
            select(PolicyDocument)
            .where(
                PolicyDocument.policy_id == policy_id,
                PolicyDocument.ocr_confirmed.is_(False),
            )
            .order_by(PolicyDocument.uploaded_at.desc(), PolicyDocument.id.desc())
        )
    )
    duplicate_pairs = [
        pair
        for pair in find_duplicate_policy_pairs(accessible_policies(db, current_user.id))
        if policy.id in {pair.first.id, pair.second.id}
    ]
    return templates.TemplateResponse(
        request,
        "policy_detail.html",
        templates_context(
            request,
            policy=policy,
            accesses=accesses,
            duplicate_pairs=duplicate_pairs,
            current_access=current_access,
            can_edit=can_edit,
            is_owner=policy.owner_id == current_user.id,
            owner_percentage=owner_percentage,
            cost_share=cost_share,
            documents=documents,
            pending_documents=pending_documents,
            document_year_groups=group_documents_by_document_date(documents),
            document_types=DOCUMENT_TYPES,
            frequencies=FREQUENCIES,
            today=date.today().isoformat(),
        ),
    )


@app.post("/policies/{policy_id}/reminders")
def update_policy_reminders(
    policy_id: int,
    request: Request,
    enabled: Annotated[bool, Form()] = False,
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    policy = get_owned_policy(db, policy_id, current_user.id)
    owner = db.get(User, policy.owner_id)
    if enabled and (owner is None or not owner.email):
        raise HTTPException(status_code=400, detail="Für Erinnerungen wird eine E-Mail-Adresse benötigt.")
    old_enabled = policy.reminders_enabled
    policy.reminders_enabled = enabled
    log_policy_change(
        db,
        policy,
        current_user,
        "E-Mail-Erinnerungen geändert",
        {
            "E-Mail-Erinnerung": {
                "alt": "Aktiv" if old_enabled else "Inaktiv",
                "neu": "Aktiv" if enabled else "Inaktiv",
            }
        },
    )
    db.commit()
    return RedirectResponse(f"/policies/{policy.id}", status_code=303)


@app.get("/policies/{policy_id}/export")
def export_policy(
    policy_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policy = get_policy(db, policy_id, current_user.id)
    documents = list(
        db.scalars(
            select(PolicyDocument)
            .where(PolicyDocument.policy_id == policy.id)
            .order_by(PolicyDocument.document_date, PolicyDocument.id)
        )
    )
    accesses = list(
        db.scalars(
            select(PolicyAccess)
            .where(PolicyAccess.policy_id == policy.id)
            .order_by(PolicyAccess.id)
        )
    )
    family_shares = list(
        db.scalars(
            select(PolicyShare)
            .where(PolicyShare.policy_id == policy.id)
            .order_by(PolicyShare.id)
        )
    )
    changes = list(
        db.scalars(
            select(PolicyChange)
            .where(PolicyChange.policy_id == policy.id)
            .order_by(PolicyChange.created_at, PolicyChange.id)
        )
    )

    document_names: dict[int, str] = {}
    used_name_keys: set[str] = set()
    for document in documents:
        filename = unique_export_filename(document, used_name_keys)
        document_names[document.id] = filename
        used_name_keys.add(filename.casefold())

    legacy_name = None
    if policy.document_name:
        legacy_suffix = Path(policy.document_name).suffix.lower()
        if legacy_suffix not in ALLOWED_DOCUMENTS:
            legacy_suffix = ""
        legacy_name = (
            f"{export_slug(Path(policy.document_original_name or policy.document_name).stem, 'Dokument', 100)}"
            f"{legacy_suffix}"
        )

    payload = policy_export_payload(
        policy,
        documents,
        accesses,
        family_shares,
        changes,
        document_names,
        legacy_name,
    )
    with tempfile.NamedTemporaryFile(prefix="policy-export-", suffix=".zip", delete=False) as temp_file:
        temp_path = Path(temp_file.name)
    try:
        with zipfile.ZipFile(
            temp_path,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=1,
        ) as archive:
            archive.writestr(
                "policy.json",
                json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            )
            for document in documents:
                archive.write(
                    document_path(document.document_name),
                    f"documents/{document_names[document.id]}",
                    compress_type=zipfile.ZIP_STORED,
                )
            if legacy_name is not None:
                archive.write(
                    document_path(policy.document_name),
                    f"legacy/{legacy_name}",
                    compress_type=zipfile.ZIP_STORED,
                )
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    download_name = f"{export_slug(policy.name, f'police-{policy.id}', 80)}.zip"
    return TemporaryFileResponse(
        temp_path,
        media_type="application/zip",
        filename=download_name,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/policies/{policy_id}/history")
def policy_change_history(
    policy_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policy = get_policy(db, policy_id, current_user.id)
    changes = list(
        db.scalars(
            select(PolicyChange)
            .where(PolicyChange.policy_id == policy.id)
            .order_by(PolicyChange.created_at.desc(), PolicyChange.id.desc())
        )
    )
    return templates.TemplateResponse(
        request,
        "policy_history.html",
        templates_context(
            request,
            policy=policy,
            changes=changes,
            policy_names={policy.id: policy.name},
        ),
    )


@app.get("/policies/{policy_id}/edit")
def edit_policy_page(
    policy_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policy = get_policy(db, policy_id, current_user.id, write=True)
    return templates.TemplateResponse(
        request,
        "policy_form.html",
        templates_context(
            request,
            policy=policy,
            frequencies=FREQUENCIES,
            categories=INSURANCE_CATEGORIES,
        ),
    )


@app.post("/policies/{policy_id}/shares")
def add_policy_share(
    policy_id: int,
    request: Request,
    email: str = Form(...),
    percentage: Decimal = Form(...),
    read_only: Annotated[bool, Form()] = False,
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    policy = get_owned_policy(db, policy_id, current_user.id)
    percentage = validate_share_percentage(percentage)
    user = find_verified_user_by_identifier(db, email)
    if user is None:
        raise HTTPException(
            status_code=400,
            detail="Kein verifiziertes Benutzerkonto mit dieser E-Mail-Adresse oder diesem Benutzernamen gefunden.",
        )
    if user.id == policy.owner_id:
        raise HTTPException(status_code=400, detail="Das eigene Benutzerkonto kann nicht freigegeben werden.")
    if db.scalar(
        select(PolicyAccess.id).where(
            PolicyAccess.policy_id == policy.id,
            PolicyAccess.user_id == user.id,
        )
    ) is not None:
        raise HTTPException(status_code=409, detail="Dieses Konto hat bereits Zugriff auf die Police.")
    if total_shared_percentage(db, policy.id) + percentage > Decimal("100"):
        raise HTTPException(
            status_code=400,
            detail="Die Kostenanteile dürfen zusammen höchstens 100 % betragen.",
        )

    db.add(
        PolicyAccess(
            policy_id=policy.id,
            user_id=user.id,
            percentage=percentage,
            read_only=read_only,
        )
    )
    log_policy_change(
        db,
        policy,
        current_user,
        "Freigabe erteilt",
        {
            "Mitverwaltender": {"alt": "–", "neu": user_display_name(user)},
            "Kostenanteil": {"alt": "–", "neu": f"{percentage}%"},
            "Rechte": {"alt": "–", "neu": "Lesen" if read_only else "Bearbeiten"},
        },
    )
    db.commit()
    return RedirectResponse(f"/policies/{policy.id}", status_code=303)


@app.post("/policies/{policy_id}/shares/{user_id}")
def update_policy_share(
    policy_id: int,
    user_id: int,
    request: Request,
    percentage: Decimal = Form(...),
    read_only: Annotated[bool | None, Form()] = None,
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    policy = get_owned_policy(db, policy_id, current_user.id)
    percentage = validate_share_percentage(percentage)
    access = db.scalar(
        select(PolicyAccess).where(
            PolicyAccess.policy_id == policy.id,
            PolicyAccess.user_id == user_id,
        )
    )
    if access is None:
        raise HTTPException(status_code=404, detail="Freigabe nicht gefunden.")
    if read_only is None:
        read_only = access.read_only
    if total_shared_percentage(db, policy.id, excluding_user_id=user_id) + percentage > Decimal("100"):
        raise HTTPException(
            status_code=400,
            detail="Die Kostenanteile dürfen zusammen höchstens 100 % betragen.",
        )
    old_percentage = access.percentage
    old_read_only = access.read_only
    access.percentage = percentage
    access.read_only = read_only
    log_policy_change(
        db,
        policy,
        current_user,
        "Kostenanteil geändert",
        {
            "Mitverwaltender": {
                "alt": user_display_name(access.user),
                "neu": user_display_name(access.user),
            },
            "Kostenanteil": {
                "alt": f"{old_percentage}%",
                "neu": f"{percentage}%",
            },
            "Rechte": {
                "alt": "Lesen" if old_read_only else "Bearbeiten",
                "neu": "Lesen" if read_only else "Bearbeiten",
            },
        },
    )
    db.commit()
    return RedirectResponse(f"/policies/{policy.id}", status_code=303)


@app.post("/policies/{policy_id}/shares/{user_id}/delete")
def delete_policy_share(
    policy_id: int,
    user_id: int,
    request: Request,
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    policy = get_owned_policy(db, policy_id, current_user.id)
    access = db.scalar(
        select(PolicyAccess).where(
            PolicyAccess.policy_id == policy.id,
            PolicyAccess.user_id == user_id,
        )
    )
    if access is None:
        raise HTTPException(status_code=404, detail="Freigabe nicht gefunden.")
    log_policy_change(
        db,
        policy,
        current_user,
        "Freigabe entfernt",
        {
            "Mitverwaltender": {
                "alt": user_display_name(access.user),
                "neu": "–",
            },
            "Kostenanteil": {"alt": f"{access.percentage}%", "neu": "–"},
        },
    )
    db.delete(access)
    db.commit()
    return RedirectResponse(f"/policies/{policy.id}", status_code=303)


@app.post("/policies/{policy_id}/edit")
async def update_policy(
    policy_id: int,
    request: Request,
    name: str = Form(...),
    provider: str = Form(...),
    provider_domain: str = Form(""),
    policy_number: str = Form(""),
    category: str = Form(""),
    custom_category: Annotated[str, Form()] = "",
    premium_amount: Decimal | None = Form(None),
    premium_frequency: str = Form("annual"),
    start_date: date | None = Form(None),
    end_date: date | None = Form(None),
    cancellation_notice_days: int = Form(90),
    notes: str = Form(""),
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    policy = get_policy(db, policy_id, current_user.id, write=True)
    selected_category = resolve_category(category, custom_category)
    if premium_frequency not in FREQUENCIES or cancellation_notice_days < 0:
        raise HTTPException(status_code=400, detail="Bitte Beitragsrhythmus und Kündigungsfrist prüfen.")
    if premium_amount is not None and premium_amount < 0:
        raise HTTPException(status_code=400, detail="Der Beitrag darf nicht negativ sein.")
    proposed_policy = Policy(
        name=name.strip(),
        provider=provider.strip(),
        provider_domain=validate_provider_domain(provider_domain),
        policy_number=policy_number.strip(),
        category=selected_category,
        premium_amount=premium_amount,
        premium_frequency=premium_frequency,
        start_date=start_date,
        end_date=end_date,
        cancellation_notice_days=cancellation_notice_days,
        notes=notes.strip(),
    )
    changes = policy_change_details(policy, proposed_policy)
    if changes:
        log_policy_change(db, policy, current_user, "Policendaten geändert", changes)
    policy.name = proposed_policy.name
    policy.provider = proposed_policy.provider
    policy.provider_domain = proposed_policy.provider_domain
    policy.policy_number = proposed_policy.policy_number
    policy.category = proposed_policy.category
    policy.premium_amount = proposed_policy.premium_amount
    policy.premium_frequency = proposed_policy.premium_frequency
    policy.start_date = proposed_policy.start_date
    policy.end_date = proposed_policy.end_date
    policy.cancellation_notice_days = proposed_policy.cancellation_notice_days
    policy.notes = proposed_policy.notes
    db.commit()
    return RedirectResponse(f"/policies/{policy_id}", status_code=303)


@app.post("/policies/{policy_id}/delete")
def delete_policy(
    policy_id: int,
    request: Request,
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    policy = get_policy(db, policy_id, current_user.id)
    if policy.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Nur der Eigentümer darf die Police löschen.")
    log_policy_change(db, policy, current_user, "Police gelöscht")
    document_names = [document.document_name for document in policy.documents]
    if policy.document_name:
        document_names.append(policy.document_name)
    db.delete(policy)
    db.commit()
    for document_name in document_names:
        remove_document(document_name)
    return RedirectResponse("/policies", status_code=303)


@app.post("/policies/{policy_id}/documents")
async def add_policy_document(
    policy_id: int,
    request: Request,
    csrf: str = Form(...),
    document: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    policy = get_policy(db, policy_id, current_user.id, write=True)
    stored_name, original_name = await store_document(document)
    if stored_name is None or original_name is None:
        raise HTTPException(status_code=400, detail="Bitte ein Dokument auswählen.")
    analysis = await analyze_stored_document(stored_name)

    archive_record = PolicyDocument(
        policy_id=policy.id,
        document_name=stored_name,
        original_name=original_name,
        document_type=analysis.suggested_type,
        document_date=date.today(),
        summary=analysis.summary or None,
        ocr_confirmed=False,
        ocr_performed=analysis.ocr_performed,
    )
    db.add(archive_record)
    log_policy_change(
        db,
        policy,
        current_user,
        "Dokument zur Prüfung hochgeladen",
        {
            "Dokument": {"alt": "–", "neu": original_name},
            "Dokumentart-Vorschlag": {"alt": "–", "neu": analysis.suggested_type},
        },
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        remove_document(stored_name)
        raise
    return RedirectResponse(f"/policies/{policy_id}", status_code=303)


def apply_premium_adjustment(
    policy: Policy,
    document_type: str,
    new_premium_amount: Decimal | None,
    new_premium_frequency: str,
) -> dict[str, dict[str, str]]:
    if document_type != NEW_PREMIUM_DOCUMENT_TYPE:
        return {}
    if new_premium_amount is not None and new_premium_amount < 0:
        raise HTTPException(status_code=400, detail="Der neue Beitrag darf nicht negativ sein.")
    if new_premium_frequency and new_premium_frequency not in FREQUENCIES:
        raise HTTPException(status_code=400, detail="Bitte einen gültigen Beitragsrhythmus wählen.")

    changes = {}
    if new_premium_amount is not None and policy.premium_amount != new_premium_amount:
        old_amount = policy.premium_amount
        policy.premium_amount = new_premium_amount
        changes["Beitrag"] = {
            "alt": audit_value(old_amount),
            "neu": audit_value(policy.premium_amount),
        }
    if new_premium_frequency and policy.premium_frequency != new_premium_frequency:
        old_frequency = policy.premium_frequency
        policy.premium_frequency = new_premium_frequency
        changes["Beitragsrhythmus"] = {
            "alt": audit_value(old_frequency),
            "neu": audit_value(policy.premium_frequency),
        }
    return changes


@app.post("/policies/{policy_id}/documents/{document_id}/confirm")
def confirm_ocr_document(
    policy_id: int,
    document_id: int,
    request: Request,
    document_type: str = Form(...),
    document_date: date = Form(...),
    summary: str = Form(default="", max_length=600),
    new_premium_amount: Annotated[Decimal | None, Form()] = None,
    new_premium_frequency: Annotated[str, Form()] = "",
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    policy = get_policy(db, policy_id, current_user.id, write=True)
    document = db.scalar(
        select(PolicyDocument).where(
            PolicyDocument.id == document_id,
            PolicyDocument.policy_id == policy_id,
            PolicyDocument.ocr_confirmed.is_(False),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Ausstehende Dokumentprüfung nicht gefunden.")
    if document_type not in DOCUMENT_TYPES:
        raise HTTPException(status_code=400, detail="Bitte eine Dokumentart aus der Auswahlliste wählen.")
    if len(summary) > 600:
        raise HTTPException(status_code=400, detail="Die Zusammenfassung darf höchstens 600 Zeichen lang sein.")
    old_document_type = document.document_type
    old_document_date = document.document_date
    document.document_type = document_type
    document.document_date = document_date
    document.summary = summary.strip() or None
    document.ocr_confirmed = True
    changes = {
        "Dokument": {"alt": "Prüfung ausstehend", "neu": document.original_name},
        "Dokumentart": {"alt": old_document_type, "neu": document_type},
        "Dokumentdatum": {
            "alt": audit_value(old_document_date),
            "neu": audit_value(document_date),
        },
    }
    changes.update(
        apply_premium_adjustment(
            policy,
            document_type,
            new_premium_amount,
            new_premium_frequency,
        )
    )
    log_policy_change(db, policy, current_user, "Dokument abgelegt", changes)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    return RedirectResponse(f"/policies/{policy_id}", status_code=303)


def get_confirmed_policy_document(db: Session, policy_id: int, document_id: int) -> PolicyDocument:
    document = db.scalar(
        select(PolicyDocument).where(
            PolicyDocument.id == document_id,
            PolicyDocument.policy_id == policy_id,
            PolicyDocument.ocr_confirmed.is_(True),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Bestätigtes Dokument nicht gefunden.")
    return document


@app.get("/policies/{policy_id}/documents/{document_id}/edit")
def edit_policy_document_page(
    policy_id: int,
    document_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policy = get_policy(db, policy_id, current_user.id, write=True)
    document = get_confirmed_policy_document(db, policy_id, document_id)
    return templates.TemplateResponse(
        request,
        "document_edit.html",
        templates_context(
            request,
            policy=policy,
            document=document,
            document_types=DOCUMENT_TYPES,
            frequencies=FREQUENCIES,
        ),
    )


@app.post("/policies/{policy_id}/documents/{document_id}/edit")
def update_policy_document_details(
    policy_id: int,
    document_id: int,
    request: Request,
    document_type: str = Form(...),
    document_date: date = Form(...),
    summary: Annotated[str, Form(max_length=600)] = "",
    new_premium_amount: Annotated[Decimal | None, Form()] = None,
    new_premium_frequency: Annotated[str, Form()] = "",
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    policy = get_policy(db, policy_id, current_user.id, write=True)
    document = get_confirmed_policy_document(db, policy_id, document_id)
    if document_type not in DOCUMENT_TYPES:
        raise HTTPException(status_code=400, detail="Bitte eine Dokumentart aus der Auswahlliste wählen.")
    if len(summary) > 600:
        raise HTTPException(status_code=400, detail="Die Zusammenfassung darf höchstens 600 Zeichen lang sein.")

    normalized_summary = summary.strip() or None
    premium_changes = apply_premium_adjustment(
        policy,
        document_type,
        new_premium_amount,
        new_premium_frequency,
    )
    changes = {
        "Dokumentart": {"alt": document.document_type, "neu": document_type},
        "Dokumentdatum": {
            "alt": audit_value(document.document_date),
            "neu": audit_value(document_date),
        },
    }
    if document.summary != normalized_summary:
        changes["Zusammenfassung"] = {
            "alt": "Vorhanden" if document.summary else "–",
            "neu": "Aktualisiert" if normalized_summary else "Entfernt",
        }
    changes.update(premium_changes)
    document.document_type = document_type
    document.document_date = document_date
    document.summary = normalized_summary
    log_policy_change(db, policy, current_user, "Dokumentdetails geändert", changes)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    return RedirectResponse(f"/policies/{policy_id}", status_code=303)


@app.get("/policies/{policy_id}/documents/{document_id}")
def legacy_policy_document_link(
    policy_id: int,
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_policy(db, policy_id, current_user.id)
    return RedirectResponse(f"/policies/{policy_id}/documents/{document_id}/preview", status_code=303)


@app.get("/policies/{policy_id}/documents/{document_id}/preview")
def preview_policy_document(
    policy_id: int,
    document_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_policy(db, policy_id, current_user.id)
    document = db.scalar(
        select(PolicyDocument).where(
            PolicyDocument.id == document_id,
            PolicyDocument.policy_id == policy_id,
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden.")
    document_path(document.document_name)
    return templates.TemplateResponse(
        request,
        "document_preview.html",
        templates_context(
            request,
            policy_id=policy_id,
            title=document.document_type,
            original_name=document.original_name,
            document_date=document.document_date,
            summary=document.summary,
            ocr_performed=document.ocr_performed,
            file_url=f"/policies/{policy_id}/documents/{document_id}/file",
            mime_type=document_mime_type(document.document_name),
        ),
    )


@app.get("/policies/{policy_id}/documents/{document_id}/file")
def serve_policy_document_preview(
    policy_id: int,
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_policy(db, policy_id, current_user.id)
    document = db.scalar(
        select(PolicyDocument).where(
            PolicyDocument.id == document_id,
            PolicyDocument.policy_id == policy_id,
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden.")
    return FileResponse(
        document_path(document.document_name),
        media_type=document_mime_type(document.document_name),
        filename=document.original_name,
        content_disposition_type="inline",
    )


@app.post("/policies/{policy_id}/documents/{document_id}/delete")
def delete_policy_document(
    policy_id: int,
    document_id: int,
    request: Request,
    csrf: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_csrf(request, csrf)
    policy = get_policy(db, policy_id, current_user.id, write=True)
    document = db.scalar(
        select(PolicyDocument).where(
            PolicyDocument.id == document_id,
            PolicyDocument.policy_id == policy_id,
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden.")
    stored_name = document.document_name
    log_policy_change(
        db,
        policy,
        current_user,
        "Dokument gelöscht" if document.ocr_confirmed else "Dokumentprüfung verworfen",
        {
            "Dokument": {"alt": document.original_name, "neu": "–"},
            "Dokumentart": {"alt": document.document_type, "neu": "–"},
        },
    )
    db.delete(document)
    db.commit()
    remove_document(stored_name)
    return RedirectResponse(f"/policies/{policy_id}", status_code=303)


@app.get("/policies/{policy_id}/document")
def legacy_document_link(
    policy_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_policy(db, policy_id, current_user.id)
    return RedirectResponse(f"/policies/{policy_id}/document/preview", status_code=303)


@app.get("/policies/{policy_id}/document/preview")
def preview_legacy_document(
    policy_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policy = get_policy(db, policy_id, current_user.id)
    if not policy.document_name:
        raise HTTPException(status_code=404, detail="Für diese Police ist kein Dokument hinterlegt.")
    document_path(policy.document_name)
    return templates.TemplateResponse(
        request,
        "document_preview.html",
        templates_context(
            request,
            policy_id=policy_id,
            title="Bisheriger Anhang",
            original_name=policy.document_original_name or "Versicherungsdokument",
            document_date=None,
            file_url=f"/policies/{policy_id}/document/file",
            mime_type=document_mime_type(policy.document_name),
        ),
    )


@app.get("/policies/{policy_id}/document/file")
def serve_legacy_document_preview(
    policy_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policy = get_policy(db, policy_id, current_user.id)
    if not policy.document_name:
        raise HTTPException(status_code=404, detail="Für diese Police ist kein Dokument hinterlegt.")
    return FileResponse(
        document_path(policy.document_name),
        media_type=document_mime_type(policy.document_name),
        filename=policy.document_original_name or "Versicherungsdokument",
        content_disposition_type="inline",
    )


@app.get("/members")
def members_page(current_user: User = Depends(get_current_user)):
    return RedirectResponse("/", status_code=303)


if __name__ == "__main__":
    with SessionLocal() as db:
        sent_count = send_due_payment_reminders(db)
    print(f"{sent_count} Abbuchungserinnerung(en) versendet.")
