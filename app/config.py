import os
from datetime import datetime, timezone, timedelta

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None


def get_brasilia_now() -> datetime:
    """Retorna data e hora atuais no fuso horário de Brasília (America/Sao_Paulo)."""
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo("America/Sao_Paulo"))
        except Exception:
            pass
    # Fallback fixo UTC-3 (Brasília / Padre Bernardo - GO)
    return datetime.now(timezone(timedelta(hours=-3)))


def is_within_business_hours(now: datetime | None = None) -> tuple[bool, str]:
    """
    Horário de atendimento da Antunes Mineração Ltda:
    - Segunda a sexta-feira: 07h às 18h
    - Sábado: 07h às 14h
    - Domingo: fechado
    """
    dt = now or get_brasilia_now()
    weekday = dt.weekday()  # 0=Seg .. 5=Sáb, 6=Dom
    hour_float = dt.hour + dt.minute / 60.0

    dias = [
        "segunda-feira",
        "terça-feira",
        "quarta-feira",
        "quinta-feira",
        "sexta-feira",
        "sábado",
        "domingo",
    ]
    dia_nome = dias[weekday]
    horario_str = dt.strftime("%H:%M")

    if 0 <= weekday <= 4 and 7.0 <= hour_float < 18.0:
        return True, f"ABERTO ({dia_nome}, {horario_str} — expediente até 18h)"
    if weekday == 5 and 7.0 <= hour_float < 14.0:
        return True, f"ABERTO ({dia_nome}, {horario_str} — expediente até 14h)"

    return (
        False,
        f"FECHADO ({dia_nome}, {horario_str} — horário comercial: seg a sex das 07h às 18h e sáb das 07h às 14h)",
    )


class Config:
    # App / Segurança
    SECRET_KEY = os.getenv("SECRET_KEY", "altere-esta-chave-secreta-no-render")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "antunes2026")
    APP_BASE_URL = os.getenv("APP_BASE_URL", "").rstrip("/")

    # Banco de dados (PostgreSQL via DATABASE_URL no Render, ou SQLite local)
    DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
    SQLITE_PATH = os.getenv(
        "SQLITE_PATH",
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "antunes_bot.db"),
    )

    # API Oficial da Meta (WhatsApp Cloud API)
    META_API_VERSION = os.getenv("META_API_VERSION", "v22.0")
    META_PHONE_NUMBER_ID = os.getenv("META_PHONE_NUMBER_ID", "").strip()
    META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN", "").strip()
    META_VERIFY_TOKEN = os.getenv("META_VERIFY_TOKEN", "antunes-mineracao-verify-2026").strip()
    META_APP_SECRET = os.getenv("META_APP_SECRET", "").strip()

    # IA — Google Gemini API
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

    # Alertas por E-mail (Google Workspace SMTP ou outro SMTP)
    SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "").strip()
    SMTP_PASS = os.getenv("SMTP_PASS", "").strip()
    ALERT_EMAIL = os.getenv("ALERT_EMAIL", "vendas@amineracao.com.br").strip()

    # Alerta opcional via Template WhatsApp para vendedor
    SELLER_ALERT_PHONE = os.getenv("SELLER_ALERT_PHONE", "").strip()
    SELLER_ALERT_TEMPLATE = os.getenv("SELLER_ALERT_TEMPLATE", "").strip()

    # Dados institucionais
    COMPANY_NAME = "Antunes Mineração Ltda"
    COMPANY_PHONE_DISPLAY = "(61) 3719-0170"
    COMPANY_EMAIL = "vendas@amineracao.com.br"
    COMPANY_SITE = "https://amineracao.com.br"
    PLANT_MAPS_URL = os.getenv("PLANT_MAPS_URL", "").strip()
