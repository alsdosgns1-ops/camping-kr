import unittest

from engine.sites import us_recalls_text as T


def item(**kw):
    base = {"do_not_drive": False, "park_outside": False, "defect": "Part may fail.",
            "consequence": "", "remedy": "Dealers will replace the part.", "component": "STEERING"}
    base.update(kw)
    return base


class SlugTest(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(T.slug("MERCEDES-BENZ"), "mercedes-benz")
        self.assertEqual(T.slug("C/V TRADESMAN"), "c-v-tradesman")
        self.assertEqual(T.slug("RAM 1500 (DT) "), "ram-1500-dt")
        self.assertEqual(T.slug("../x"), "x")

    def test_model_key_merges_spellings(self):
        self.assertEqual(T.model_key("F150"), T.model_key("F-150"))
        self.assertEqual(T.model_key("CX 5"), T.model_key("CX-5"))
        self.assertNotEqual(T.model_key("CX-5"), T.model_key("CX-50"))


class NameTest(unittest.TestCase):
    def test_make_name(self):
        for raw, want in [("BMW", "BMW"), ("GMC", "GMC"), ("MINI", "MINI"),
                          ("MERCEDES-BENZ", "Mercedes-Benz"), ("HARLEY-DAVIDSON", "Harley-Davidson"),
                          ("LAND ROVER", "Land Rover"), ("RAM", "Ram"), ("HONDA", "Honda")]:
            self.assertEqual(T.make_name(raw), want)

    def test_model_name(self):
        for raw, want in [("ACCORD HYBRID", "Accord Hybrid"), ("CX-5", "CX-5"), ("F-150", "F-150"),
                          ("MODEL 3", "Model 3"), ("RX350", "RX350"), ("GT", "GT"),
                          ("CT6 PLUG-IN HYBRID", "CT6 Plug-In Hybrid")]:
            self.assertEqual(T.model_name(raw), want)


class ComponentTest(unittest.TestCase):
    def test_component(self):
        for raw, want in [("AIR BAGS:FRONTAL", "Airbags"), ("SERVICE BRAKES, HYDRAULIC:ANTILOCK", "Brakes"),
                          ("BACK OVER PREVENTION:REARVIEW CAMERA", "Rearview camera"),
                          ("STEERING", "Steering"), ("FOO BAR:BAZ", "Foo bar")]:
            self.assertEqual(T.component(raw)[0], want)
            self.assertTrue(T.component(raw)[1])


class RiskTest(unittest.TestCase):
    def test_risk(self):
        self.assertEqual(T.risk(item(do_not_drive=True)), ("dnd", "Do not drive"))
        self.assertEqual(T.risk(item(park_outside=True)), ("park", "Park outside (fire risk)"))
        self.assertEqual(T.risk(item(consequence="This increases the risk of a crash."))[0], "safety")
        self.assertEqual(T.risk(item()), ("", ""))


class SummaryTest(unittest.TestCase):
    def test_first_sentence(self):
        self.assertEqual(T.first_sentence("A b. C d."), "A b.")
        long = "word " * 100
        s = T.first_sentence(long)
        self.assertLessEqual(len(s), 201)
        self.assertTrue(s.endswith("…"))

    def test_summary(self):
        s = T.summary(item(remedy="Dealers will replace it, free of charge. More."))
        self.assertTrue(s["free"])
        self.assertFalse(T.summary(item())["free"])
        self.assertTrue(T.summary(item(do_not_drive=True))["todo"].startswith("Do not drive"))
        for it in (item(), item(do_not_drive=True), item(park_outside=True)):
            self.assertIn("Check your VIN", T.summary(it)["todo"])
        self.assertEqual(T.summary(item())["wrong"], "Part may fail.")

    def test_abbreviations_do_not_split(self):
        d = ("Volkswagen Group of America, Inc. (Volkswagen) is recalling certain 2024 Atlas vehicles. "
             "The engine wiring harness may chafe, approx. 2 in. from the U.S. connector.")
        self.assertEqual(T.summary(item(defect=d))["wrong"],
                         "The engine wiring harness may chafe, approx. 2 in. from the U.S. connector.")
        self.assertEqual(T.first_sentence("Ford Motor Co. is recalling X. Y."), "Ford Motor Co. is recalling X.")

    def test_wrong_skips_boilerplate(self):
        d = ("Ford Motor Company (Ford) is recalling certain 2023 Bronco and Ranger vehicles. "
             "Please refer to the report for specific model information. "
             "The wheel lug nuts may loosen.")
        self.assertEqual(T.summary(item(defect=d))["wrong"], "The wheel lug nuts may loosen.")
        only = "Honda is recalling certain 2016 Accord vehicles."
        self.assertEqual(T.summary(item(defect=only))["wrong"], only)  # 다른 문장이 없으면 그대로


if __name__ == "__main__":
    unittest.main()
