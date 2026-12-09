import unittest
from unittest.mock import patch
from shorts import humantext

class HumanTextTests(unittest.TestCase):
    def test_flag_default_off(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertFalse(humantext.enabled())

    def test_flag_opt_in(self):
        with patch.dict("os.environ", {"VKINO_HUMANTEXT_PILOT": "1"}):
            self.assertTrue(humantext.enabled())

    def test_plain_style_change(self):
        self.assertTrue(humantext.protected_equal("Данный фильм уже вышел.", "Фильм уже вышел."))

    def test_reject_fact_risk(self):
        for old, new in [
            ("Премьера 18 декабря.", "Премьера 19 декабря."),
            ("По слухам, Дум появится.", "Дум появится."),
            ("Тор не погиб.", "Тор погиб."),
            ("Он сказал: «Нет».", "Он сказал: «Да»."),
            ("Источник https://example.com/a", "Источник https://example.com/b"),
        ]:
            with self.subTest(old=old):
                self.assertFalse(humantext.protected_equal(old, new))
