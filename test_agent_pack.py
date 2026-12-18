import unittest
from io import BytesIO
from zipfile import ZipFile
from agent_pack import pack

class PackTest(unittest.TestCase):
    def test_portable_rules(self):
        with ZipFile(BytesIO(pack())) as z:
            self.assertEqual(set(z.namelist()), {"AGENTS.md","CLAUDE.md","GEMINI.md","CHATGPT.md","README.md","skills/game-design-portfolio/SKILL.md"})
            for name in ("AGENTS.md","CLAUDE.md","GEMINI.md","CHATGPT.md"):
                text = z.read(name).decode("utf8")
                self.assertIn("Luna Low", text)
                self.assertIn("Astra Low", text)
                self.assertNotIn("C:/Users", text)

    def test_game_design_guidance(self):
        with ZipFile(BytesIO(pack())) as z:
            self.assertIn("DOCX", z.read("AGENTS.md").decode("utf8"))
            self.assertIn("계산", z.read("skills/game-design-portfolio/SKILL.md").decode("utf8"))
