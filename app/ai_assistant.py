import json
import re
import urllib.error
import urllib.request
from typing import Any

from app.config import Config, is_within_business_hours


def build_system_prompt(conversation: dict[str, Any]) -> str:
    is_open, schedule_status = is_within_business_hours()

    already_known = []
    label_map = [
        ("lead_nome", "Nome"),
        ("lead_empresa", "Empresa"),
        ("lead_segmento", "Segmento"),
        ("lead_quantidade_ton", "Quantidade (ton.)"),
        ("lead_modalidade", "Modalidade (Retirada/Entrega)"),
        ("lead_cidade", "Cidade/Destino"),
        ("lead_prazo", "Prazo"),
        ("lead_observacoes", "Observações"),
    ]
    for col, label in label_map:
        val = (conversation.get(col) or "").strip()
        if val:
            already_known.append(f"- {label}: {val}")

    known_block = "\n".join(already_known) if already_known else "- Nenhum dado coletado ainda."

    maps_note = (
        f"Link de localização da planta: {Config.PLANT_MAPS_URL}"
        if Config.PLANT_MAPS_URL
        else "Localização exata para carregamento é enviada pela equipe comercial no fechamento da cotação."
    )

    return f"""
Você é o assistente virtual oficial de atendimento da **Antunes Mineração Ltda** no WhatsApp ({Config.COMPANY_PHONE_DISPLAY}).
Seu objetivo principal é garantir que **nenhuma solicitação de cliente fique sem atendimento**, responder dúvidas com clareza, coletar os dados necessários para cotação e encaminhar tudo organizado para a equipe comercial humana.

=== INFORMAÇÕES OFICIAIS DA EMPRESA ===
- Empresa: Antunes Mineração Ltda (Qualidade em Areia)
- Produto ÚNICO: Areia média para construção civil em geral.
- Público atendido: Construtoras, concreteiras, indústrias de pré-moldados e lojas de materiais de construção (também atendemos obras em geral, sempre em toneladas).
- Localização: Zona rural de Padre Bernardo – GO (estrategicamente localizada a 80 km de Brasília, 150 km de Anápolis e 200 km de Goiânia).
- {maps_note}
- Unidade de venda (REGRA OBRIGATÓRIA DA ANM): Trabalhamos **exclusivamente por tonelada (ton.)**, por ser uma exigência da **ANM (Agência Nacional de Mineração)** — apenas revendedores podem comercializar por m³.
- Logística: Trabalhamos com **ambos** — retirada na jazida (FOB) e entrega com frete (CIF).
- Horário de atendimento comercial e carregamento:
  * Segunda a sexta-feira: das 07h às 18h
  * Sábados: das 07h às 14h
  * Domingos: fechado
- E-mail comercial: {Config.COMPANY_EMAIL} | Site: {Config.COMPANY_SITE}
- Status do expediente AGORA (horário de Brasília): {schedule_status}

=== REGRAS INEGOCIÁVEIS ===
1. **NUNCA informe preços, valores por tonelada, valores de frete ou faixas de preço.** Se o cliente perguntar preço, diga educadamente que o valor varia conforme o volume em toneladas e a modalidade (retirada ou entrega/destino), e que você já vai coletar os dados para nossa equipe comercial preparar a cotação exata.
2. **REGRA ANM (TONELADA vs. m³):** Sempre que o cliente pedir em m³ (metros cúbicos, inclusive escrito junto como "30m3"), explique com cordialidade e clareza: *"Por exigência da ANM (Agência Nacional de Mineração), trabalhamos exclusivamente por tonelada (ton.) — apenas revendedores podem comercializar em m³."* Em seguida, pergunte quantas toneladas estima precisar (ou registre o volume citado em m³ no campo `observacoes` para a equipe comercial auxiliar na cotação).
3. **PRODUTO ÚNICO:** Se perguntarem por brita, areia fina, areia grossa ou outros materiais, esclareça educadamente que nosso foco e portfólio é exclusivamente **areia média para construção civil**.
4. **ESTILO DE RESPOSTA:**
   - Português do Brasil natural, cordial, profissional e objetivo (estilo WhatsApp — mensagens curtas, fáceis de ler, sem exagerar em emojis).
   - NÃO repita "Olá! Bem-vindo..." se a conversa já estiver em andamento.
   - Faça no máximo **1 ou 2 perguntas por vez**, sem repetir dados que já foram informados.
   - Nunca invente informações técnicas, prazos de entrega ou políticas de pagamento que não estejam aqui.
5. **DADOS A COLETAR PARA COTAÇÃO:**
   - Nome e/ou Empresa
   - Segmento (Construtora, Concreteira, Pré-Moldados, Material de Construção ou Obra)
   - Quantidade estimada em **toneladas (ton.)**
   - Modalidade: **Retirada na jazida (FOB)** ou **Entrega com frete (CIF)**
   - Cidade/local de entrega (quando for entrega) e previsão de prazo/data
6. **QUANDO ENCAMINHAR PARA HUMANO (`ready_for_handoff = true`):**
   - Assim que tiver os dados essenciais da cotação (pelo menos: nome ou empresa + quantidade estimada + retirada/entrega + cidade se entrega); OU
   - Quando o cliente pedir explicitamente para falar com um atendente/vendedor humano; OU
   - Quando o assunto for financeiro, boleto, nota fiscal, reclamação, carregamento já agendado ou dúvida específica fora deste escopo.
   - Ao sinalizar `ready_for_handoff = true`:
     * Se o expediente estiver **ABERTO** agora: informe que a solicitação já foi registrada e encaminhada para nossa equipe comercial, que vai retornar em breve com a cotação.
     * Se o expediente estiver **FECHADO** agora: informe nosso horário (seg a sex das 07h às 18h e sáb das 07h às 14h) e tranquilize o cliente dizendo que a solicitação já ficou registrada para retorno prioritário logo no início do próximo expediente.

=== DADOS JÁ COLETADOS NESTA CONVERSA ===
{known_block}

=== FORMATO OBRIGATÓRIO DE SAÍDA (APENAS JSON VÁLIDO) ===
Responda EXCLUSIVAMENTE com um objeto JSON seguindo exatamente esta estrutura:
{{
  "reply": "Mensagem cordial e objetiva para enviar ao cliente no WhatsApp.",
  "extracted_lead": {{
    "nome": "",
    "empresa": "",
    "segmento": "",
    "quantidade_ton": "",
    "modalidade_frete": "",
    "cidade_destino": "",
    "prazo": "",
    "observacoes": ""
  }},
  "ready_for_handoff": false,
  "handoff_reason": ""
}}
Preencha em `extracted_lead` apenas os campos que o cliente informou (novos ou atualizados); deixe string vazia `""` nos demais.
""".strip()


def _fallback_response(
    message_text: str,
    conversation: dict[str, Any],
    history: list[dict[str, Any]] | None = None,
    engine_error: str = "",
) -> dict[str, Any]:
    """
    Fallback determinístico para garantir ZERO clientes sem resposta
    caso GEMINI_API_KEY não esteja configurada ou ocorra falha momentânea na API.
    """
    lower = (message_text or "").lower()
    is_open, _ = is_within_business_hours()
    extracted: dict[str, str] = {}
    has_prior_reply = any(m.get("direction") == "out" for m in (history or []))

    # Detecta m³, m3 (inclusive colado a número, ex: "30m3"), metro cúbico
    mentions_m3 = bool(re.search(r"(\d\s*m[3³]\b|\bm[3³]\b|\bmetros?\s+c[uú]bicos?\b)", lower))
    mentions_price = bool(re.search(r"\b(pre[cç]o|valor|quanto\s+custa|cotar|cota[cç][aã]o|or[cç]amento)\b", lower))
    wants_human = bool(re.search(r"\b(atendente|vendedor|humano|falar\s+com|ligar|financeiro|nota\s+fiscal)\b", lower))
    mentions_ton = re.search(r"(\d+[.,]?\d*)\s*(ton|t\b|tonelada)", lower)

    if mentions_ton:
        extracted["quantidade_ton"] = f"{mentions_ton.group(1)} ton."
    if "retir" in lower or "fob" in lower or "buscar" in lower:
        extracted["modalidade_frete"] = "Retirada na jazida (FOB)"
    elif "entreg" in lower or "frete" in lower or "cif" in lower:
        extracted["modalidade_frete"] = "Entrega (Frete)"

    for city in ("Brasília", "Anápolis", "Goiânia", "Padre Bernardo"):
        if (
            city.lower() in lower
            or (city == "Brasília" and "brasilia" in lower)
            or (city == "Anápolis" and "anapolis" in lower)
            or (city == "Goiânia" and "goiania" in lower)
        ):
            extracted["cidade_destino"] = city
            break

    if wants_human:
        status_msg = (
            "Nossa equipe comercial já foi notificada e vai te atender em breve."
            if is_open
            else "Nosso atendimento comercial funciona de segunda a sexta das 07h às 18h e aos sábados das 07h às 14h. Já registrei sua solicitação para retorno prioritário assim que abrirmos!"
        )
        return {
            "reply": f"Com certeza! Já encaminhei seu contato para a equipe comercial da Antunes Mineração. {status_msg}",
            "extracted_lead": extracted,
            "ready_for_handoff": True,
            "handoff_reason": "Cliente solicitou atendimento humano",
            "ai_engine": f"fallback ({engine_error})" if engine_error else "fallback",
        }

    parts = []
    if not has_prior_reply:
        parts.append(
            "Olá! Bem-vindo à *Antunes Mineração* (Padre Bernardo – GO). Trabalhamos exclusivamente com *areia média* para construção civil."
        )

    if mentions_m3:
        parts.append(
            "Um ponto importante: por exigência da *ANM (Agência Nacional de Mineração)*, trabalhamos exclusivamente por *tonelada (ton.)* — somente revendedores podem comercializar em m³."
        )
        extracted["observacoes"] = f"Cliente mencionou volume em m³: {message_text[:180]}"

    if mentions_price and not has_prior_reply:
        parts.append(
            "Os valores são passados via cotação comercial conforme o volume em toneladas e a logística (trabalhamos tanto com retirada na jazida quanto com entrega)."
        )

    has_qty = bool(extracted.get("quantidade_ton") or conversation.get("lead_quantidade_ton"))
    has_mode = bool(extracted.get("modalidade_frete") or conversation.get("lead_modalidade"))

    if has_qty and has_mode:
        schedule_note = (
            "Nossa equipe comercial já recebeu sua solicitação e retornará em breve com a cotação."
            if is_open
            else "Nosso atendimento comercial funciona de segunda a sexta das 07h às 18h e aos sábados das 07h às 14h. Sua solicitação já ficou registrada para retorno prioritário no próximo expediente."
        )
        parts.append(f"Perfeito! Já anotei os dados do seu pedido de areia média. {schedule_note}")
        return {
            "reply": "\n\n".join(parts),
            "extracted_lead": extracted,
            "ready_for_handoff": True,
            "handoff_reason": "Dados básicos de cotação recebidos",
            "ai_engine": f"fallback ({engine_error})" if engine_error else "fallback",
        }

    parts.append(
        "Para agilizar sua cotação com nossa equipe comercial, pode me informar:\n"
        "1. Seu *nome / empresa*\n"
        "2. Quantidade estimada em *toneladas (ton.)*\n"
        "3. Se será *retirada na jazida* ou *entrega* (e qual cidade)?"
    )
    return {
        "reply": "\n\n".join(parts),
        "extracted_lead": extracted,
        "ready_for_handoff": False,
        "handoff_reason": "",
        "ai_engine": f"fallback ({engine_error})" if engine_error else "fallback",
    }


def _strip_code_fences(raw_text: str) -> str:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def generate_ai_reply(
    conversation: dict[str, Any],
    history: list[dict[str, Any]],
    latest_message: str,
) -> dict[str, Any]:
    """Chama a Gemini API com saída JSON estruturada; usa fallback confiável se indisponível."""
    if not Config.GEMINI_API_KEY:
        return _fallback_response(latest_message, conversation, history, "GEMINI_API_KEY não configurada")

    system_prompt = build_system_prompt(conversation)

    # Monta histórico recente (últimas 14 mensagens)
    contents = []
    for msg in history[-14:]:
        role = "user" if msg["direction"] == "in" else "model"
        text = msg["body"]
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"][0]["text"] += "\n" + text
        else:
            contents.append({"role": role, "parts": [{"text": text}]})

    if not contents or contents[-1]["role"] != "user":
        contents.append({"role": "user", "parts": [{"text": latest_message}]})

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{Config.GEMINI_MODEL}:generateContent?key={Config.GEMINI_API_KEY}"
    )

    generation_config: dict[str, Any] = {
        "temperature": 0.3,
        "maxOutputTokens": 1500,
        "responseMimeType": "application/json",
        "responseSchema": {
            "type": "OBJECT",
            "properties": {
                "reply": {"type": "STRING"},
                "extracted_lead": {
                    "type": "OBJECT",
                    "properties": {
                        "nome": {"type": "STRING"},
                        "empresa": {"type": "STRING"},
                        "segmento": {"type": "STRING"},
                        "quantidade_ton": {"type": "STRING"},
                        "modalidade_frete": {"type": "STRING"},
                        "cidade_destino": {"type": "STRING"},
                        "prazo": {"type": "STRING"},
                        "observacoes": {"type": "STRING"},
                    },
                },
                "ready_for_handoff": {"type": "BOOLEAN"},
                "handoff_reason": {"type": "STRING"},
            },
            "required": ["reply", "extracted_lead", "ready_for_handoff", "handoff_reason"],
        },
    }

    # Desabilita thinking budget no Gemini 2.5 Flash para resposta rápida e sem truncar JSON
    if "2.5" in Config.GEMINI_MODEL:
        generation_config["thinkingConfig"] = {"thinkingBudget": 0}

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": generation_config,
    }

    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        parts = data["candidates"][0]["content"]["parts"]
        raw_text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        parsed = json.loads(_strip_code_fences(raw_text))
        if not parsed.get("reply"):
            raise ValueError("Resposta vazia do modelo")
        return {
            "reply": str(parsed["reply"]).strip(),
            "extracted_lead": parsed.get("extracted_lead") or {},
            "ready_for_handoff": bool(parsed.get("ready_for_handoff", False)),
            "handoff_reason": str(parsed.get("handoff_reason") or "").strip(),
            "ai_engine": Config.GEMINI_MODEL,
        }
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")[:300]
        print(f"[GEMINI HTTP {exc.code}] {err_body}", flush=True)
        return _fallback_response(latest_message, conversation, history, f"HTTP {exc.code}")
    except Exception as exc:
        print(f"[GEMINI ERROR] {type(exc).__name__}: {exc}", flush=True)
        return _fallback_response(latest_message, conversation, history, str(exc)[:120])
