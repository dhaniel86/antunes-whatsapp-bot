# Central de Atendimento WhatsApp — Antunes Mineração Ltda

Automação oficial de atendimento no WhatsApp **`(61) 3719-0170`** usando a **API Oficial da Meta (WhatsApp Cloud API)** + **IA Gemini** + **Painel Comercial Web**, hospedada no **Render**.

## Regras de Negócio Configuradas

- **Produto único:** Areia média para construção civil em geral (construtoras, concreteiras, pré-moldados e materiais de construção).
- **Unidade obrigatória (ANM):** Venda **exclusivamente em toneladas (ton.)**, por exigência da Agência Nacional de Mineração — somente revendedores comercializam por m³.
- **Logística:** Trabalhamos com **retirada na jazida (FOB)** em Padre Bernardo – GO (zona rural) e **entrega com frete (CIF)**.
- **Preços:** A IA **nunca informa valores** — coleta os dados completos e encaminha para cotação humana.
- **Horário comercial (Brasília):** Segunda a sexta das **07h às 18h** e sábados das **07h às 14h**. Fora desse horário, o robô continua atendendo 24h e registra a solicitação para retorno prioritário.
- **Zero solicitações perdidas:** Todas as conversas ficam salvas no painel web, com destaque vermelho para quem aguarda vendedor, pausa automática da IA quando um humano responde e alerta imediato por e-mail em `vendas@amineracao.com.br`.

---

## Passo a passo para colocar no ar

### 1. Criar o Web Service no Render
1. Suba esta pasta para um novo repositório privado no GitHub (ex.: `antunes-whatsapp-bot`).
2. No Render, clique em **New + → Web Service** e selecione `antunes-whatsapp-bot`.
3. Configure:
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn main:app --bind 0.0.0.0:$PORT --workers 2 --timeout 60`
4. Em **Environment Variables**, adicione inicialmente:
   - `SECRET_KEY` (uma frase aleatória longa)
   - `ADMIN_PASSWORD` (sua senha para acessar o painel)
   - `META_VERIFY_TOKEN` (ex.: `antunes-mineracao-verify-2026`)
   - `GEMINI_API_KEY` (gere em [aistudio.google.com/apikey](https://aistudio.google.com/apikey))
   - `DATABASE_URL` *(recomendado: crie um banco PostgreSQL gratuito no Render ou Neon para nunca perder histórico entre deploys)*
5. Depois do deploy, acesse o painel no endereço `.onrender.com` e teste imediatamente no **Simulador de Teste**!

### 2. Conectar a API Oficial da Meta com o número `(61) 3719-0170`
1. Acesse [developers.facebook.com](https://developers.facebook.com) → **Meus Aplicativos → Criar aplicativo** (tipo **Empresa / Business**) e adicione o produto **WhatsApp**.
2. Em **WhatsApp → Configuração da API**:
   - Adicione o número **`+55 61 3719-0170`** (se ele estiver no app do celular hoje, exclua a conta do app antes — o número fixo virtual recebe o código de verificação da Meta por **ligação telefônica**!).
   - Copie o **ID do número de telefone** → salve no Render como `META_PHONE_NUMBER_ID`.
   - Gere um **Token permanente de Usuário do Sistema** (em Configurações do Negócio → Usuários do sistema → permissão `whatsapp_business_messaging`) → salve no Render como `META_ACCESS_TOKEN`.
3. Em **WhatsApp → Configuração → Webhook → Editar**:
   - **URL de retorno de chamada:** `https://SEU-SERVICO.onrender.com/webhook`
   - **Token de verificação:** exatamente o mesmo valor de `META_VERIFY_TOKEN`
   - Clique em **Verificar e salvar** e, em **Campos do webhook**, assine o campo **`messages`**.

### 3. Ativar alertas imediatos por e-mail (`vendas@amineracao.com.br`)
1. Na conta Google Workspace de `vendas@amineracao.com.br`, ative a verificação em 2 etapas e crie uma **Senha de App** (Google Account → Segurança → Senhas de app).
2. Adicione no Render:
   - `SMTP_USER` = `vendas@amineracao.com.br`
   - `SMTP_PASS` = *(a Senha de App de 16 caracteres)*
   - `ALERT_EMAIL` = `vendas@amineracao.com.br`
   - `APP_BASE_URL` = `https://SEU-SERVICO.onrender.com`
