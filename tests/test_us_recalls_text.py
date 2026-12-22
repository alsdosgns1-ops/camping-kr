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


class RedesignRulesTest(unittest.TestCase):
    """2026-12-21 개편: 제목·수리·연락처·상태 태그 규칙 (실제 리콜 문구로 검증)."""

    def test_headline_strips_lead_in(self):
        d = "Ford Motor Company (Ford) is recalling certain 2023 Bronco. In the affected vehicles, the fuel pump may fail."
        self.assertEqual(T.headline(item(defect=d)), "The fuel pump may fail.")
        d = "Due to a software error, in the affected vehicles, the camera image may not display."
        self.assertEqual(T.headline(item(defect=d)), "Due to a software error, the camera image may not display.")

    def test_headline_please_see_falls_back_to_consequence(self):
        it = item(defect="Please see the recall report for details.", consequence="A loose wheel can increase the risk of a crash.")
        self.assertEqual(T.headline(it), "A loose wheel can increase the risk of a crash.")
        it = item(defect="Honda is recalling certain 2019 Accord vehicles.", consequence="Brakes may fail. More.")
        self.assertEqual(T.headline(it), "Brakes may fail.")

    def test_headline_cuts_at_clause(self):
        d = ("The front passenger seat weight sensor may crack and short circuit, which can cause the air bags "
             "to deploy unintentionally during a crash and in other conditions that are described in detail here.")
        self.assertEqual(T.headline(item(defect=d)), "The front passenger seat weight sensor may crack and short circuit.")

    def test_fix_line(self):
        r = "Ford will notify owners, and dealers will retighten the lug nuts, free of charge. Owner letters were mailed."
        self.assertEqual(T.fix_line(item(remedy=r)), "Dealers will retighten the lug nuts, free of charge.")
        r = "Owners are advised not to ride until the remedy is complete. Dealers will replace the ACG stator, free of charge."
        self.assertEqual(T.fix_line(item(remedy=r)), "Dealers will replace the ACG stator, free of charge.")
        r = "Tesla released an over-the-air software update, free of charge. Owner letters were mailed."
        self.assertEqual(T.fix_line(item(remedy=r)), "Tesla released an over-the-air software update, free of charge.")

    def test_is_free(self):
        self.assertTrue(T.is_free(item(remedy="Dealers will replace it, free of charge.")))
        self.assertTrue(T.is_free(item(remedy="Dealers will replace it, free or charge.")))
        self.assertFalse(T.is_free(item(remedy="Ford will repurchase the vehicles.")))

    def test_contacts(self):
        r = ("Dealers will fix it. Owners may contact Ford customer service at 1-866-436-7332. Ford's number for this "
             "recall is 23S17. Owners may also contact the National Highway Traffic Safety Administration Vehicle "
             "Safety Hotline at 1-888-327-4236.")
        self.assertEqual(T.contacts(item(remedy=r)), [("Ford", "1-866-436-7332")])
        r = "The recall began May 1. Owners may contact Mitsubishi customer service at 800-853-1403."
        self.assertEqual(T.contacts(item(remedy=r)), [("Mitsubishi", "1-800-853-1403")])
        r = "Owners may contact Chevrolet customer service at 1-800-222-1020 and GMC customer service at 1-800-462-8782."
        self.assertEqual(T.contacts(item(remedy=r)), [("Chevrolet", "1-800-222-1020"), ("GMC", "1-800-462-8782")])
        r = "Owners may contact MBUSA customer service at 1-800-367-6372."
        self.assertEqual(T.contacts(item(remedy=r)), [("Mercedes-Benz", "1-800-367-6372")])

    def test_maker_numbers(self):
        self.assertEqual(T.maker_number(item(remedy="Ford's number for this recall is 23S17. Owners")), "23S17")
        self.assertEqual(T.maker_number(item(remedy="General Motors' number for this recall is N202. More.")), "N202")
        self.assertEqual(T.maker_number(item(remedy="Honda's number for this recall is KV6")), "KV6")
        self.assertEqual(T.maker_number(item(remedy="No number here.")), "")

    def test_fix_pending(self):
        self.assertTrue(T.fix_pending(item(remedy="The remedy is currently under development.")))
        self.assertTrue(T.fix_pending(item(remedy="Parts are not yet available.")))
        self.assertFalse(T.fix_pending(item(remedy="Interim letters were mailed. Dealers will replace the part.")))

    def test_software_only_and_ota(self):
        self.assertTrue(T.software_only(item(remedy="Dealers will update the software, free of charge.")))
        self.assertFalse(T.software_only(item(remedy="Dealers will update the software and replace the module.")))
        self.assertTrue(T.ota(item(remedy="Tesla released an over-the-air (OTA) software update.")))
        self.assertFalse(T.ota(item(remedy="Dealers will update the software.")))

    def test_replaced_by(self):
        self.assertEqual(T.replaced_by(item(remedy="This recall has been replaced by recall 24V838.")), "24V838000")
        # 실제 문구들 (2026-12-22: 40건 중 5건만 잡히던 것)
        self.assertEqual(T.replaced_by(item(notes="This recall has been superseded by Recall 23V361.")), "23V361000")
        self.assertEqual(T.replaced_by(item(remedy="Superseded by 18V-685.")), "18V685000")
        self.assertEqual(T.replaced_by(item(notes="replaced by NHTSA recall number 22V-354.")), "22V354000")
        self.assertEqual(T.replaced_by(item(remedy="Dealers will fix it.")), "")

    def test_tags(self):
        keys = lambda it: [k for k, _ in T.tags(it)]
        self.assertEqual(keys(item(do_not_drive=True, consequence="fire")), ["dnd"])
        self.assertEqual(keys(item(park_outside=True)), ["park"])
        self.assertEqual(keys(item(consequence="It may cause a fire.")), ["fire"])
        self.assertEqual(keys(item(consequence="Risk of a crash.")), [])  # 'Safety risk' 태그는 없다
        self.assertEqual(keys(item(remedy="The remedy is currently under development.")), ["pending"])
        # 소프트웨어·OTA 수리는 태그가 아니라 수리 문장으로만 보여준다 (5차 검토)
        self.assertEqual(keys(item(remedy="Tesla released an over-the-air software update.")), [])
        self.assertEqual(keys(item(remedy="Dealers will update the software.")), [])

    def test_family_key(self):
        self.assertEqual(T.family_key("C 300"), T.family_key("C 300 4MATIC"))
        self.assertEqual(T.family_key("F-150"), T.family_key("F-150 HYBRID"))
        self.assertNotEqual(T.family_key("F-150"), T.family_key("F-250 SD"))
        self.assertNotEqual(T.family_key("MODEL 3"), T.family_key("MODEL Y"))

    def test_model_name_acronyms(self):
        self.assertEqual(T.model_name("ESCAPE PHEV"), "Escape PHEV")
        self.assertEqual(T.model_name("MUSTANG MACH E"), "Mustang Mach-E")
        self.assertEqual(T.model_name("POLICE INTERCEPTOR UTILIT"), "Police Interceptor Utility")
