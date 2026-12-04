import os
import tempfile
import unittest
from datetime import datetime

from app.ai_assistant import _fallback_response, build_system_prompt
from app.config import is_within_business_hours
from app.database import Database
from app.meta_whatsapp import parse_webhook_payload, verify_meta_signature
from app.service import process_incoming_message


class TestAntunesWhatsAppBot(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test.db")
        self.db = Database(database_url="", sqlite_path=self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_business_hours_rules(self):
        # Segunda 07:00 -> ABERTO
        self.assertTrue(is_within_business_hours(datetime(2026, 12, 7, 7, 0))[0])
        # Sexta 17:59 -> ABERTO
        self.assertTrue(is_within_business_hours(datetime(2026, 12, 4, 17, 59))[0])
        # Sexta 18:00 -> FECHADO
        self.assertFalse(is_within_business_hours(datetime(2026, 12, 4, 18, 0))[0])
        # Sábado 13:30 -> ABERTO
        self.assertTrue(is_within_business_hours(datetime(2026, 12, 5, 13, 30))[0])
        # Sábado 14:00 -> FECHADO
        self.assertFalse(is_within_business_hours(datetime(2026, 12, 5, 14, 0))[0])
        # Domingo 10:00 -> FECHADO
        self.assertFalse(is_within_business_hours(datetime(2026, 12, 6, 10, 0))[0])

    def test_system_prompt_contains_critical_rules(self):
        prompt = build_system_prompt({})
        self.assertIn("ANM", prompt)
        self.assertIn("tonelada", prompt.lower())
        self.assertIn("NUNCA informe preços", prompt)
        self.assertIn("07h às 18h", prompt)
        self.assertIn("07h às 14h", prompt)
        self.assertIn("areia média", prompt.lower())

    def test_anm_rule_and_no_price_in_fallback(self):
        res = _fallback_response("Qual o valor de 30 m3 de areia média entregue em Brasília?", {})
        self.assertIn("ANM", res["reply"])
        self.assertIn("tonelada", res["reply"].lower())
        self.assertNotIn("R$", res["reply"])
        self.assertEqual(res["extracted_lead"].get("cidade_destino"), "Brasília")
        self.assertEqual(res["extracted_lead"].get("modalidade_frete"), "Entrega (Frete)")

    def test_deduplication_and_human_pause(self):
        # 1ª mensagem: cliente pede 80 ton com retirada -> ativa handoff
        r1 = process_incoming_message(
            db=self.db,
            phone="5561988887777",
            body="Preciso de 80 toneladas para retirada na jazida",
            contact_name="Marcos",
            wamid="wamid.123",
            send_real_whatsapp=False,
        )
        self.assertFalse(r1.get("skipped", False))
        self.assertTrue(r1["ready_for_handoff"])
        self.assertEqual(r1["conversation"]["lead_quantidade_ton"], "80 ton.")
        self.assertEqual(r1["conversation"]["needs_attention"], 1)

        # Retry duplicado da Meta com mesmo wamid -> ignorado
        r_dup = process_incoming_message(
            db=self.db,
            phone="5561988887777",
            body="Preciso de 80 toneladas para retirada na jazida",
            contact_name="Marcos",
            wamid="wamid.123",
            send_real_whatsapp=False,
        )
        self.assertTrue(r_dup.get("skipped"))

        # Humano assume a conversa -> IA pausa e não responde próxima mensagem
        self.db.set_mode(r1["conversation_id"], "human")
        r2 = process_incoming_message(
            db=self.db,
            phone="5561988887777",
            body="Ok, aguardo o retorno do vendedor",
            contact_name="Marcos",
            wamid="wamid.124",
            send_real_whatsapp=False,
        )
        self.assertIsNone(r2["reply"])
        self.assertEqual(r2["mode"], "human")

    def test_meta_webhook_payload_parsing(self):
        sample = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "contacts": [{"wa_id": "5561991112222", "profile": {"name": "Ana"}}],
                                "messages": [
                                    {
                                        "from": "5561991112222",
                                        "id": "wamid.abc",
                                        "type": "text",
                                        "text": {"body": "Bom dia, vocês entregam em Anápolis?"},
                                    }
                                ],
                            }
                        }
                    ]
                }
            ]
        }
        parsed = parse_webhook_payload(sample)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["phone"], "5561991112222")
        self.assertEqual(parsed[0]["contact_name"], "Ana")
        self.assertIn("Anápolis", parsed[0]["body"])
        self.assertTrue(verify_meta_signature(b"{}", ""))


if __name__ == "__main__":
    unittest.main()
