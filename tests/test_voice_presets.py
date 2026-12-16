import unittest
from copy import deepcopy

from shorts import voice_presets as vp


BASE = {"tts_settings": {"voice_id": "same-voice", "model_id": vp.MODELS["v2"],
                         "language_code": "ru",
                         "voice_settings": {"speed": 1.12, "stability": 0.5}},
        "output_settings": {"audio_format": "mp3"}}


class VoicePresetsTest(unittest.TestCase):
    def test_roundtrip_preserves_exact_v2_and_voice(self):
        before = deepcopy(BASE)
        v4, presets = vp.change(BASE, {}, "pick", "v4")
        self.assertEqual(BASE, before)
        self.assertEqual(v4["tts_settings"]["voice_id"], "same-voice")
        self.assertEqual(vp.model(v4), "v4")
        self.assertEqual(vp.model(BASE), "v2")
        self.assertEqual(vp.values(v4), {"stability": 0.70, "style": 0, "speed": 1.13})
        v2, _ = vp.change(v4, presets, "pick", "v2")
        self.assertEqual(v2, before)

    def test_tuning_is_isolated_and_survives_switch(self):
        v4, p = vp.change(BASE, {}, "pick", "v4")
        tuned, p = vp.change(v4, p, "speed", "+")
        self.assertEqual(vp.values(tuned)["speed"], 1.14)
        v2, p = vp.change(tuned, p, "pick", "v2")
        self.assertEqual(v2, BASE)
        again, p = vp.change(v2, p, "pick", "v4")
        self.assertEqual(again, tuned)
        reset, _ = vp.change(again, p, "reset", "v4")
        self.assertEqual(vp.values(reset), vp.values(v4))

    def test_v2_reset_is_exact(self):
        tuned, p = vp.change(BASE, {}, "style", "+")
        reset, _ = vp.change(tuned, p, "reset", "v2")
        self.assertEqual(reset, BASE)

    def test_rejects_other_voice_and_invalid_buttons(self):
        foreign = deepcopy(BASE)
        foreign["tts_settings"]["voice_id"] = "other"
        v4, p = vp.change(foreign, {}, "pick", "v4")
        own, _ = vp.change(BASE, p, "pick", "v4")
        self.assertNotEqual(v4["tts_settings"]["voice_id"], own["tts_settings"]["voice_id"])
        self.assertNotEqual(vp.tag("other"), vp.tag("same-voice"))
        with self.assertRaises(ValueError):
            vp.change(BASE, {}, "speed", "5")

    def test_speed_stays_in_range(self):
        high = deepcopy(BASE)
        high["tts_settings"]["voice_settings"]["speed"] = 1.2
        tuned, _ = vp.change(high, {}, "speed", "+")
        self.assertEqual(vp.values(tuned)["speed"], 1.2)


if __name__ == "__main__":
    unittest.main()
