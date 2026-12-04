import os
from functools import wraps

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.config import Config, is_within_business_hours
from app.database import VALID_STATUSES, Database
from app.meta_whatsapp import (
    parse_webhook_payload,
    send_whatsapp_text,
    verify_meta_signature,
)
from app.service import process_incoming_message


def create_app(database_url: str | None = None, sqlite_path: str | None = None) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = Config.SECRET_KEY

    db = Database(database_url=database_url, sqlite_path=sqlite_path)
    app.config["DB"] = db

    def login_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not session.get("authenticated"):
                return redirect(url_for("login", next=request.path))
            return fn(*args, **kwargs)

        return wrapper

    # =========================================================================
    # Healthcheck (Render / UptimeRobot)
    # =========================================================================
    @app.get("/health")
    def health():
        is_open, schedule_text = is_within_business_hours()
        return jsonify(
            {
                "status": "ok",
                "service": "antunes-whatsapp-bot",
                "company": Config.COMPANY_NAME,
                "business_hours_open": is_open,
                "schedule": schedule_text,
                "meta_configured": bool(Config.META_PHONE_NUMBER_ID and Config.META_ACCESS_TOKEN),
                "gemini_configured": bool(Config.GEMINI_API_KEY),
                "smtp_configured": bool(Config.SMTP_USER and Config.SMTP_PASS),
            }
        )

    # =========================================================================
    # Webhook Oficial da Meta (WhatsApp Cloud API)
    # =========================================================================
    @app.get("/webhook")
    def meta_webhook_verify():
        mode = request.args.get("hub.mode", "")
        token = request.args.get("hub.verify_token", "")
        challenge = request.args.get("hub.challenge", "")
        if mode == "subscribe" and token == Config.META_VERIFY_TOKEN:
            return challenge, 200
        return "Forbidden", 403

    @app.post("/webhook")
    def meta_webhook_receive():
        raw_body = request.get_data()
        signature = request.headers.get("X-Hub-Signature-256", "")
        if not verify_meta_signature(raw_body, signature):
            return jsonify({"error": "Assinatura inválida"}), 403

        payload = request.get_json(silent=True) or {}
        incoming_messages = parse_webhook_payload(payload)

        results = []
        for item in incoming_messages:
            res = process_incoming_message(
                db=db,
                phone=item["phone"],
                body=item["body"],
                contact_name=item["contact_name"],
                wamid=item["wamid"],
                needs_human_media=item["needs_human_media"],
                send_real_whatsapp=True,
            )
            results.append(res)

        return jsonify({"status": "received", "processed": len(results)}), 200

    # =========================================================================
    # Autenticação do Painel Comercial
    # =========================================================================
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            password = request.form.get("password", "")
            if password == Config.ADMIN_PASSWORD:
                session["authenticated"] = True
                next_url = request.args.get("next") or url_for("dashboard")
                return redirect(next_url)
            flash("Senha incorreta. Tente novamente.", "error")
        return render_template("login.html")

    @app.get("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # =========================================================================
    # Painel de Atendimento e Solicitações
    # =========================================================================
    @app.get("/")
    @login_required
    def dashboard():
        status_filter = request.args.get("status", "")
        conversations = db.list_conversations(status_filter=status_filter)
        selected_id = request.args.get("id", type=int)

        selected_conv = None
        selected_messages = []
        if selected_id:
            selected_conv = db.get_conversation_by_id(selected_id)
        elif conversations:
            selected_conv = conversations[0]

        if selected_conv:
            selected_messages = db.get_messages(selected_conv["id"], limit=100)

        is_open, schedule_text = is_within_business_hours()
        return render_template(
            "dashboard.html",
            conversations=conversations,
            selected_conv=selected_conv,
            selected_messages=selected_messages,
            stats=db.get_stats(),
            statuses=VALID_STATUSES,
            status_filter=status_filter,
            is_open=is_open,
            schedule_text=schedule_text,
            meta_configured=bool(Config.META_PHONE_NUMBER_ID and Config.META_ACCESS_TOKEN),
            gemini_configured=bool(Config.GEMINI_API_KEY),
            smtp_configured=bool(Config.SMTP_USER and Config.SMTP_PASS),
            plant_maps_url=Config.PLANT_MAPS_URL,
        )

    @app.get("/conversation/<int:conversation_id>")
    @login_required
    def open_conversation(conversation_id: int):
        return redirect(url_for("dashboard", id=conversation_id))

    @app.post("/conversation/<int:conversation_id>/reply")
    @login_required
    def reply_conversation(conversation_id: int):
        conv = db.get_conversation_by_id(conversation_id)
        if not conv:
            flash("Conversa não encontrada.", "error")
            return redirect(url_for("dashboard"))

        text = (request.form.get("message") or "").strip()
        if not text:
            return redirect(url_for("dashboard", id=conversation_id))

        # Ao responder pelo painel, pausa a IA automaticamente para não conflitar com o vendedor
        db.set_mode(conversation_id, "human")
        if conv["status"] == "nova":
            db.set_status(conversation_id, "em_atendimento", clear_attention=True)
        else:
            db.set_status(conversation_id, conv["status"], clear_attention=True)

        db.add_message(conversation_id, "out", "human", text)

        if Config.META_PHONE_NUMBER_ID and Config.META_ACCESS_TOKEN:
            ok, msg = send_whatsapp_text(conv["phone"], text)
            if ok:
                flash("Mensagem enviada pelo WhatsApp oficial e IA pausada nesta conversa.", "success")
            else:
                flash(f"Mensagem registrada no painel, mas houve erro ao enviar pela Meta API: {msg}", "error")
        else:
            flash("Mensagem salva no painel (modo simulação — configure as chaves da Meta para envio real).", "info")

        return redirect(url_for("dashboard", id=conversation_id))

    @app.post("/conversation/<int:conversation_id>/mode")
    @login_required
    def toggle_mode(conversation_id: int):
        new_mode = request.form.get("mode", "human")
        db.set_mode(conversation_id, new_mode)
        label = "Atendimento IA reativado" if new_mode == "ai" else "Atendimento assumido por humano (IA pausada)"
        flash(label, "success")
        return redirect(url_for("dashboard", id=conversation_id))

    @app.post("/conversation/<int:conversation_id>/status")
    @login_required
    def update_status(conversation_id: int):
        new_status = request.form.get("status", "em_atendimento")
        db.set_status(conversation_id, new_status, clear_attention=True)
        flash(f"Status atualizado para: {VALID_STATUSES.get(new_status, new_status)}", "success")
        return redirect(url_for("dashboard", id=conversation_id))

    # =========================================================================
    # Simulador de Testes (para testar a IA antes mesmo da Meta aprovar o número)
    # =========================================================================
    @app.get("/simulator")
    @login_required
    def simulator_page():
        is_open, schedule_text = is_within_business_hours()
        return render_template(
            "simulator.html",
            is_open=is_open,
            schedule_text=schedule_text,
            gemini_configured=bool(Config.GEMINI_API_KEY),
        )

    @app.post("/api/simulate")
    @login_required
    def api_simulate():
        data = request.get_json(silent=True) or {}
        phone = (data.get("phone") or "5561999990000").strip()
        contact_name = (data.get("contact_name") or "Cliente Teste").strip()
        body = (data.get("message") or "").strip()
        if not body:
            return jsonify({"error": "Mensagem vazia"}), 400

        result = process_incoming_message(
            db=db,
            phone=phone,
            body=body,
            contact_name=contact_name,
            wamid=None,
            needs_human_media=False,
            send_real_whatsapp=False,
        )
        return jsonify(result), 200

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=True)
