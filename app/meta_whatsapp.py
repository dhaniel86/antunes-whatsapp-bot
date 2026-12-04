import hashlib
import hmac
import json
import urllib.error
import urllib.request
from typing import Any

from app.config import Config


def verify_meta_signature(raw_body: bytes, signature_header: str) -> bool:
    """Valida assinatura X-Hub-Signature-256 da Meta quando META_APP_SECRET estiver configurado."""
    if not Config.META_APP_SECRET:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(
        Config.META_APP_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    received = signature_header.split("=", 1)[1].strip()
    return hmac.compare_digest(expected, received)


def parse_webhook_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extrai mensagens recebidas do payload oficial do WhatsApp Cloud API."""
    extracted = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            contacts = {
                c.get("wa_id"): (c.get("profile") or {}).get("name", "")
                for c in (value.get("contacts") or [])
            }
            for msg in value.get("messages") or []:
                phone = msg.get("from", "")
                wamid = msg.get("id", "")
                msg_type = msg.get("type", "unknown")
                contact_name = contacts.get(phone, "")
                needs_human_media = False

                if msg_type == "text":
                    body = (msg.get("text") or {}).get("body", "").strip()
                elif msg_type == "interactive":
                    inter = msg.get("interactive") or {}
                    reply_obj = inter.get("button_reply") or inter.get("list_reply") or {}
                    body = reply_obj.get("title") or reply_obj.get("id") or "[Resposta interativa]"
                elif msg_type == "button":
                    body = (msg.get("button") or {}).get("text", "[Botão]")
                elif msg_type == "location":
                    loc = msg.get("location") or {}
                    lat = loc.get("latitude", "")
                    lng = loc.get("longitude", "")
                    body = f"[Localização enviada: {lat}, {lng}]"
                elif msg_type in ("audio", "voice"):
                    body = "[Áudio recebido — requer escuta pela equipe comercial]"
                    needs_human_media = True
                elif msg_type in ("image", "document", "video"):
                    caption = (msg.get(msg_type) or {}).get("caption", "")
                    body = f"[{msg_type.capitalize()} recebido]{': ' + caption if caption else ''}"
                    needs_human_media = True
                else:
                    body = f"[Mensagem do tipo {msg_type}]"
                    needs_human_media = True

                if phone and body:
                    extracted.append(
                        {
                            "phone": phone,
                            "wamid": wamid,
                            "contact_name": contact_name,
                            "type": msg_type,
                            "body": body,
                            "needs_human_media": needs_human_media,
                        }
                    )
    return extracted


def send_whatsapp_text(to_phone: str, text: str) -> tuple[bool, str]:
    """Envia mensagem de texto via WhatsApp Cloud API oficial da Meta."""
    if not Config.META_PHONE_NUMBER_ID or not Config.META_ACCESS_TOKEN:
        return False, "Credenciais da Meta (META_PHONE_NUMBER_ID / META_ACCESS_TOKEN) não configuradas."

    url = f"https://graph.facebook.com/{Config.META_API_VERSION}/{Config.META_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {Config.META_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_phone,
        "type": "text",
        "text": {"preview_url": True, "body": text},
    }
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            if 200 <= resp.status < 300:
                return True, "OK"
            return False, f"Erro Meta ({resp.status})"
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")[:300]
        return False, f"Erro Meta ({exc.code}): {body}"
    except Exception as exc:
        return False, f"Falha na conexão com Meta API: {exc}"


def mark_message_read(wamid: str):
    """Marca a mensagem recebida como lida (dois tiques azuis)."""
    if not wamid or not Config.META_PHONE_NUMBER_ID or not Config.META_ACCESS_TOKEN:
        return
    url = f"https://graph.facebook.com/{Config.META_API_VERSION}/{Config.META_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {Config.META_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "status": "read",
        "message_id": wamid,
    }
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10):
            pass
    except Exception:
        pass
