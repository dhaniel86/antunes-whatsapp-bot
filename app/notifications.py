import smtplib
from email.message import EmailMessage
from typing import Any

from app.config import Config


def send_lead_alert_email(
    conversation: dict[str, Any],
    recent_messages: list[dict[str, Any]],
    reason: str = "",
) -> tuple[bool, str]:
    """
    Dispara alerta imediato por e-mail para vendas@amineracao.com.br
    sempre que uma solicitação de cotação ou atendimento humano chega.
    """
    if not Config.SMTP_USER or not Config.SMTP_PASS or not Config.ALERT_EMAIL:
        return False, "SMTP não configurado (alerta registrado apenas no painel)."

    phone = conversation.get("phone", "")
    nome = conversation.get("lead_nome") or conversation.get("contact_name") or "Cliente"
    empresa = conversation.get("lead_empresa") or "-"
    segmento = conversation.get("lead_segmento") or "-"
    qtd = conversation.get("lead_quantidade_ton") or "-"
    modalidade = conversation.get("lead_modalidade") or "-"
    cidade = conversation.get("lead_cidade") or "-"
    prazo = conversation.get("lead_prazo") or "-"
    obs = conversation.get("lead_observacoes") or "-"
    panel_link = (
        f"{Config.APP_BASE_URL}/conversation/{conversation['id']}"
        if Config.APP_BASE_URL
        else "(abra o painel no Render)"
    )

    subject = f"[WhatsApp Antunes] Nova solicitação de cotação — {nome} ({qtd})"

    convo_lines = []
    for m in recent_messages[-8:]:
        who = "Cliente" if m["direction"] == "in" else ("IA" if m["sender_type"] == "ai" else "Equipe")
        convo_lines.append(f"[{m['created_at']}] {who}: {m['body']}")
    convo_text = "\n".join(convo_lines)

    plain = (
        f"Nova solicitação recebida no WhatsApp {Config.COMPANY_PHONE_DISPLAY}\n"
        f"Motivo: {reason or 'Cotação de areia média'}\n\n"
        f"Nome: {nome}\n"
        f"Empresa: {empresa}\n"
        f"WhatsApp: +{phone} (https://wa.me/{phone})\n"
        f"Segmento: {segmento}\n"
        f"Quantidade (ton.): {qtd}\n"
        f"Modalidade: {modalidade}\n"
        f"Cidade/Destino: {cidade}\n"
        f"Prazo: {prazo}\n"
        f"Observações: {obs}\n\n"
        f"Responder no painel: {panel_link}\n\n"
        f"Últimas mensagens:\n{convo_text}\n"
    )

    html = f"""
    <div style="font-family: Arial, sans-serif; color: #1E2116; max-width: 620px; margin: 0 auto;">
      <div style="background: #5B6236; color: #ffffff; padding: 18px 22px; border-radius: 10px 10px 0 0;">
        <h2 style="margin: 0; font-size: 18px;">Antunes Mineração — Nova Solicitação WhatsApp</h2>
        <p style="margin: 4px 0 0; font-size: 13px; opacity: 0.9;">{reason or 'Solicitação pronta para cotação comercial'}</p>
      </div>
      <div style="border: 1px solid #E6E6DC; border-top: none; padding: 20px 22px; border-radius: 0 0 10px 10px;">
        <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
          <tr><td style="padding: 6px 0; color: #585D4E;"><strong>Nome:</strong></td><td>{nome}</td></tr>
          <tr><td style="padding: 6px 0; color: #585D4E;"><strong>Empresa:</strong></td><td>{empresa}</td></tr>
          <tr><td style="padding: 6px 0; color: #585D4E;"><strong>WhatsApp:</strong></td><td>+{phone}</td></tr>
          <tr><td style="padding: 6px 0; color: #585D4E;"><strong>Segmento:</strong></td><td>{segmento}</td></tr>
          <tr><td style="padding: 6px 0; color: #585D4E;"><strong>Quantidade (ton.):</strong></td><td><strong>{qtd}</strong></td></tr>
          <tr><td style="padding: 6px 0; color: #585D4E;"><strong>Modalidade:</strong></td><td>{modalidade}</td></tr>
          <tr><td style="padding: 6px 0; color: #585D4E;"><strong>Cidade / Destino:</strong></td><td>{cidade}</td></tr>
          <tr><td style="padding: 6px 0; color: #585D4E;"><strong>Prazo:</strong></td><td>{prazo}</td></tr>
          <tr><td style="padding: 6px 0; color: #585D4E;"><strong>Observações:</strong></td><td>{obs}</td></tr>
        </table>

        <div style="margin: 20px 0;">
          {f'<a href="{panel_link}" style="display:inline-block;background:#5B6236;color:#fff;padding:10px 16px;border-radius:6px;text-decoration:none;font-weight:bold;margin-right:8px;">Abrir no Painel</a>' if Config.APP_BASE_URL else ''}
          <a href="https://wa.me/{phone}" style="display:inline-block;border:1px solid #5B6236;color:#5B6236;padding:10px 16px;border-radius:6px;text-decoration:none;font-weight:bold;">Abrir conversa no WhatsApp</a>
        </div>

        <div style="background: #FAF9F5; border: 1px solid #E6E6DC; padding: 12px 14px; border-radius: 8px; font-size: 13px; white-space: pre-line;">
          <strong>Últimas mensagens:</strong><br>{convo_text}
        </div>
      </div>
    </div>
    """

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = Config.SMTP_USER
    msg["To"] = Config.ALERT_EMAIL
    msg.set_content(plain)
    msg.add_alternative(html, subtype="html")

    try:
        with smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=15) as server:
            server.starttls()
            server.login(Config.SMTP_USER, Config.SMTP_PASS)
            server.send_message(msg)
        return True, "E-mail de alerta enviado."
    except Exception as exc:
        return False, f"Erro ao enviar e-mail de alerta: {exc}"
