from typing import Any

from app.ai_assistant import generate_ai_reply
from app.config import is_within_business_hours
from app.database import Database
from app.meta_whatsapp import mark_message_read, send_whatsapp_text
from app.notifications import send_lead_alert_email


def process_incoming_message(
    db: Database,
    phone: str,
    body: str,
    contact_name: str = "",
    wamid: str | None = None,
    needs_human_media: bool = False,
    send_real_whatsapp: bool = True,
) -> dict[str, Any]:
    """
    Pipeline unificado para mensagens reais (Webhook Meta) e testes (Simulador).
    Garante: deduplicação, coleta de dados, respeito à pausa humana e alertas anti-perda.
    """
    if wamid and db.message_exists(wamid):
        return {"skipped": True, "reason": "duplicate_wamid"}

    if send_real_whatsapp and wamid:
        mark_message_read(wamid)

    conv = db.get_or_create_conversation(phone=phone, contact_name=contact_name)
    saved = db.add_message(
        conversation_id=conv["id"],
        direction="in",
        sender_type="customer",
        body=body,
        wamid=wamid,
    )
    if not saved:
        return {"skipped": True, "reason": "duplicate_wamid"}

    # Se um humano já assumiu a conversa, a IA não interrompe — apenas sinaliza atenção!
    if conv["mode"] == "human":
        db.mark_handoff(conv["id"], "Nova mensagem do cliente em atendimento humano", pause_ai=True)
        return {
            "conversation_id": conv["id"],
            "reply": None,
            "mode": "human",
            "ready_for_handoff": False,
        }

    # Se o cliente mandou áudio/imagem/documento, confirma recebimento e aciona humano
    if needs_human_media:
        is_open, _ = is_within_business_hours()
        schedule_note = (
            "Nossa equipe comercial já foi avisada para analisar e te responder em breve."
            if is_open
            else "Nosso atendimento comercial funciona de segunda a sexta das 07h às 18h e aos sábados das 07h às 14h. Já deixei registrado para nossa equipe analisar assim que abrirmos."
        )
        reply_text = (
            f"Recebi seu arquivo/áudio! {schedule_note}\n\n"
            "Se puder adiantar por texto seu *nome/empresa*, a quantidade em *toneladas (ton.)* "
            "e se será *retirada na jazida ou entrega*, já agilizo sua cotação."
        )
        db.add_message(conv["id"], "out", "ai", reply_text)
        if send_real_whatsapp:
            send_whatsapp_text(conv["phone"], reply_text)
        db.mark_handoff(conv["id"], "Cliente enviou mídia/áudio")
        updated_conv = db.get_conversation_by_id(conv["id"])
        if not updated_conv.get("alert_sent_at"):
            ok, _ = send_lead_alert_email(updated_conv, db.get_messages(conv["id"]), "Cliente enviou mídia/áudio")
            if ok:
                db.mark_alert_sent(conv["id"])
        return {
            "conversation_id": conv["id"],
            "reply": reply_text,
            "mode": "ai",
            "ready_for_handoff": True,
        }

    # Fluxo principal com IA (Gemini + fallback confiável)
    history = db.get_messages(conv["id"], limit=20)
    ai_result = generate_ai_reply(conv, history, body)

    updated_conv = db.update_lead_fields(conv["id"], ai_result.get("extracted_lead") or {})
    reply_text = ai_result["reply"]

    db.add_message(conv["id"], "out", "ai", reply_text)
    whatsapp_ok, whatsapp_msg = (True, "Simulado")
    if send_real_whatsapp:
        whatsapp_ok, whatsapp_msg = send_whatsapp_text(updated_conv["phone"], reply_text)

    alert_status = ""
    if ai_result.get("ready_for_handoff"):
        reason = ai_result.get("handoff_reason") or "Solicitação pronta para cotação comercial"
        db.mark_handoff(conv["id"], reason, pause_ai=False)
        updated_conv = db.get_conversation_by_id(conv["id"])
        if not updated_conv.get("alert_sent_at"):
            ok, alert_msg = send_lead_alert_email(
                updated_conv,
                db.get_messages(conv["id"]),
                reason,
            )
            alert_status = alert_msg
            if ok:
                db.mark_alert_sent(conv["id"])

    return {
        "conversation_id": conv["id"],
        "reply": reply_text,
        "extracted_lead": ai_result.get("extracted_lead") or {},
        "ready_for_handoff": bool(ai_result.get("ready_for_handoff")),
        "handoff_reason": ai_result.get("handoff_reason", ""),
        "whatsapp_sent": whatsapp_ok,
        "whatsapp_status": whatsapp_msg,
        "alert_status": alert_status,
        "conversation": db.get_conversation_by_id(conv["id"]),
    }
