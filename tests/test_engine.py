import json
import re
import pathlib
import tempfile
import time
import unittest
from datetime import date

from engine import core
from engine.sites import camping_kr as site

FIX = pathlib.Path(__file__).parent / "fixtures" / "camping_sample.json"


def items():
    return [site.normalize(r) for r in json.loads(FIX.read_text("utf-8"))]


class ValidateTest(unittest.TestCase):
    def test_ok(self):
        good, dropped = core.validate(items(), None, site.REQUIRED, 10)
        self.assertEqual((len(good), dropped), (45, 0))

    def test_drops_few_missing(self):
        its = items()
        its[0]["addr"] = ""
        good, dropped = core.validate(its, None, site.REQUIRED, 10)
        self.assertEqual((len(good), dropped), (44, 1))

    def test_format_change_fails(self):  # 필드명이 바뀌어 대부분 비면 실패
        its = items()
        for it in its[:10]:
            it["name"] = ""
        with self.assertRaises(core.ValidationError):
            core.validate(its, None, site.REQUIRED, 10)

    def test_count_jump_fails(self):
        with self.assertRaises(core.ValidationError):
            core.validate(items()[:30], items(), site.REQUIRED, 10)

    def test_min_count(self):
        with self.assertRaises(core.ValidationError):
            core.validate(items(), None, site.REQUIRED, 500)


class DiffTest(unittest.TestCase):
    def test_diff(self):
        prev, cur = items(), items()
        cur[0]["tel"] = "x"
        removed = cur.pop()
        a, r, c = core.diff(prev, cur)
        self.assertEqual((len(a), [x["id"] for x in r], len(c)), (0, [removed["id"]], 1))


class BuildTest(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d)
            its = items()
            rels = site.build(its, out, "https://x.pages.dev", coupang_url="https://link.coupang.com/a/x")
            core.write_sitemap(out, "https://x.pages.dev", rels)
            self.assertTrue((out / "index.html").exists())
            for it in its:  # 모든 캠핑장 상세 페이지
                self.assertTrue((out / "camp" / it["id"] / "index.html").exists())
            self.assertTrue((out / "region" / "gyeonggi" / "가평군" / "index.html").exists())
            # 3곳 미만 조건 페이지는 만들지 않는다 (빈 페이지 금지)
            for rel in rels:
                self.assertTrue((out / rel / "index.html").exists() if rel.endswith("/") or not rel else True)
            home = (out / "index.html").read_text("utf-8")
            self.assertIn("쿠팡 파트너스 활동의 일환", home)
            self.assertIn("전국 캠핑장 45곳", home)
            self.assertTrue((out / "map" / "index.html").exists())
            pts = json.loads((out / "assets" / "camps.json").read_text("utf-8"))
            self.assertEqual(len(pts), 45)
            self.assertTrue((out / "theme" / "summer" / "index.html").exists())   # 테마 페이지
            self.assertTrue((out / "facet" / "online" / "index.html").exists())   # 새 조건 페이지
            self.assertTrue((out / "assets" / "app.js").exists() and (out / "assets" / "style.css").exists())
            sm = (out / "sitemap.xml").read_text("utf-8")
            self.assertEqual(sm.count("<url>"), len(rels))
            self.assertIn("%EA%B0%80%ED%8F%89%EA%B5%B0", sm)  # 가평군, URL 인코딩

    def test_escape(self):
        its = items()
        its[0]["name"] = "<script>x</script>"
        with tempfile.TemporaryDirectory() as d:
            site.build(its, pathlib.Path(d), "https://x.pages.dev")
            html = (pathlib.Path(d) / "camp" / its[0]["id"] / "index.html").read_text("utf-8")
            self.assertNotIn("<script>x", html)

    def test_no_affiliate_without_url(self):
        with tempfile.TemporaryDirectory() as d:
            site.build(items(), pathlib.Path(d), "https://x.pages.dev")
            self.assertNotIn("쿠팡", (pathlib.Path(d) / "index.html").read_text("utf-8"))

    def test_old_and_new_do_names_merge(self):  # 실제 API: "강원도"와 "강원특별자치도"가 섞여 옴
        raw = json.loads(FIX.read_text("utf-8"))
        gw = [r for r in raw if r["doNm"] in ("강원도", "강원특별자치도")]
        for i, r in enumerate(gw):
            r["doNm"] = "강원도" if i % 2 else "강원특별자치도"
        its = [site.normalize(r) for r in raw]
        with tempfile.TemporaryDirectory() as d:
            rels = site.build(its, pathlib.Path(d), "https://x.pages.dev")
        self.assertEqual(len(rels), len(set(rels)))  # 같은 주소에 두 번 쓰지 않는다
        self.assertEqual({c["do"] for c in its if "강원" in c["do"]}, {"강원특별자치도"})


class FeatureTest(unittest.TestCase):
    def _build(self, **kw):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        out = pathlib.Path(d.name)
        site.build(items(), out, "https://x.pages.dev", **kw)
        return out

    def test_cards_use_small_images_and_lazy(self):
        html = (self._build() / "region" / "gyeonggi" / "index.html").read_text("utf-8")
        self.assertIn('class="card"', html)
        self.assertIn("https://wsrv.nl/?url=", html)
        self.assertIn('loading="lazy"', html)
        self.assertIn('data-o="https://example.invalid/sample/1.jpg"', html)  # 실패 시 원본으로 대체

    def test_no_empty_sections(self):
        html = (self._build() / "index.html").read_text("utf-8")
        self.assertNotIn('<div class="grid"></div>', html)

    def test_detail_actions_gallery_weather(self):
        its = items()
        c = its[0]
        extras = {"images": {c["id"]: {"m": c["modified"], "u": ["https://example.invalid/g1.jpg"]}},
                  "weather": {"base": "2026-12-19 02시", "areas": {f'{c["do"]}|{c["sigungu"]}': [
                      {"date": "2026-12-19", "tmin": -3.0, "tmax": 5.0, "pop": 20, "sky": "맑음"}]}}}
        with tempfile.TemporaryDirectory() as d:
            site.build(its, pathlib.Path(d), "https://x.pages.dev", extras=extras)
            html = (pathlib.Path(d) / "camp" / c["id"] / "index.html").read_text("utf-8")
        self.assertIn('href="tel:010-0000-0001"', html)
        self.assertIn('class="bar"', html)                 # 모바일 하단 고정 버튼
        self.assertIn("g1.jpg", html)                       # 갤러리
        self.assertIn("3일 날씨", html)
        self.assertIn("샘플로", html)                        # &apos; 풀림
        self.assertNotIn("&amp;apos;", html)
        self.assertIn('"@type": "BreadcrumbList"', html)
        self.assertIn('og:image', html)

    def test_share_image_fallback(self):
        # 사진이 없는 페이지는 대표 이미지, 사진이 있는 캠핑장은 자기 사진. 모든 페이지에 하나씩만.
        out = self._build()
        for rel in ("map/", "near/", "checklist/", "theme/", "about/", "saved/"):
            f = out / rel / "index.html"
            if f.exists():
                html = f.read_text("utf-8")
                self.assertIn('<meta property="og:image" content="https://', html, rel)
                self.assertIn("/assets/og.png", html, rel)
                self.assertIn('content="summary_large_image"', html, rel)
        self.assertTrue((out / "map" / "index.html").exists())
        for p in out.rglob("index.html"):
            self.assertEqual(p.read_text("utf-8").count('property="og:image"'), 1, p)
        png = (out / "assets" / "og.png").read_bytes()
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual((int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")), (1200, 630))
        self.assertLess(len(png), 300_000)  # 카카오톡 등에서 빨리 뜨게
        photo = dict(items()[0], image="https://example.invalid/p.jpg")
        with tempfile.TemporaryDirectory() as d:
            site.build([photo], pathlib.Path(d), "https://x.pages.dev")
            html = (pathlib.Path(d) / "camp" / photo["id"] / "index.html").read_text("utf-8")
        self.assertIn('og:image" content="https://example.invalid/p.jpg"', html)
        self.assertNotIn("/assets/og.png", html)

    def test_winter_compare_page(self):
        base = dict(items()[0], lat=37.6, lng=127.0, season="봄,여름,가을,겨울", facilities=["전기", "온수"], hvof=["", ""],
                    status="운영", glamp_inner=[], carav_inner=[], equip=[])
        its = [dict(base, id=f"h{i}", name=f"난방대여{i}", equip=["난방기구", "일산화탄소감지기"]) for i in range(3)]
        its += [dict(base, id=f"g{i}", name=f"따뜻글램핑{i}", glamp_inner=["난방기구", "내부화장실"]) for i in range(3)]
        its += [dict(base, id="z1", name="휴장난방", equip=["난방기구"], status="휴장"),
                dict(base, id="z2", name="여름만난방", equip=["난방기구"], season="여름"),
                dict(base, id="z3", name="먼난방", equip=["난방기구"], lat=35.1, lng=129.0)]
        with tempfile.TemporaryDirectory() as d:
            rels = site.build(its, pathlib.Path(d), "https://x.pages.dev")
            self.assertIn("near/seoul/winter/", rels)
            html = (pathlib.Path(d) / "near/seoul/winter/index.html").read_text("utf-8")
            self.assertIn('href="/near/seoul/winter/"', (pathlib.Path(d) / "near/seoul/index.html").read_text("utf-8"))
        self.assertIn("<em>6곳</em>", html)
        self.assertIn("난방기구를 빌려주는 곳 3곳", html)
        self.assertIn("글램핑·카라반 3곳", html)
        for no in ("휴장난방", "여름만난방", "먼난방"):
            self.assertNotIn(no, html)
        with tempfile.TemporaryDirectory() as d:   # 자료가 적으면 만들지 않고 링크도 없다
            rels = site.build(its[3:6], pathlib.Path(d), "https://x.pages.dev")
            self.assertNotIn("near/seoul/winter/", rels)
            self.assertNotIn("seoul/winter", (pathlib.Path(d) / "index.html").read_text("utf-8"))

    def test_external_links_open_new_window(self):
        out = self._build()
        html = (out / "camp" / "100001" / "index.html").read_text("utf-8")
        import re
        kakao = re.findall(r'<a [^>]*href="https://map\.kakao\.com[^"]*"[^>]*>', html)
        self.assertTrue(kakao)
        for a in kakao:
            self.assertIn('target="_blank"', a)
            self.assertIn("noopener", a)
        self.assertIn("카카오맵", html)

    def test_list_page_has_and_filter_chips(self):
        html = (self._build() / "region" / "gyeonggi" / "index.html").read_text("utf-8")
        self.assertIn('class="chip" data-f="pet" aria-pressed="false"', html)
        self.assertIn('data-f="pet', html)            # 카드에도 조건 표시
        self.assertIn("data-reset", html)

    def test_minimap_json_is_script_safe(self):
        its = items()
        its[0]["name"] = "</script><b>x"
        with tempfile.TemporaryDirectory() as d:
            site.build(its, pathlib.Path(d), "https://x.pages.dev")
            html = (pathlib.Path(d) / "region" / "gyeonggi" / "index.html").read_text("utf-8")
        self.assertNotIn("</script><b>x", html)


class ExtrasTest(unittest.TestCase):
    def test_kma_grid_seoul(self):
        self.assertEqual(site.kma_grid(37.5665, 126.9780), (60, 127))  # 기상청 서울 격자

    def test_parse_forecast(self):
        rows = [{"fcstDate": "20261220", "fcstTime": t, "category": c, "fcstValue": v} for t, c, v in [
            ("0600", "TMN", "-4.0"), ("1500", "TMX", "6.0"), ("1200", "SKY", "1"), ("1200", "POP", "10"),
            ("1200", "TMP", "5"), ("1800", "PTY", "0")]]
        rows += [{"fcstDate": "20261221", "fcstTime": "1200", "category": c, "fcstValue": v}
                 for c, v in [("TMP", "2"), ("PTY", "3"), ("POP", "70")]]
        days = site.parse_forecast(rows)
        self.assertEqual(days[0], {"date": "2026-12-20", "tmin": -4.0, "tmax": 6.0, "pop": 10, "sky": "맑음"})
        self.assertEqual((days[1]["sky"], days[1]["pop"]), ("눈", 70))

    def test_weather_unregistered_key_stops_quietly(self):
        calls = []

        def get(url):
            calls.append(url)
            return {"OpenAPI_ServiceResponse": {"cmmMsgHeader": {"returnReasonCode": "30"}}}
        w, note = site.fetch_weather("k", items(), get=get)
        self.assertEqual((w, len(calls)), ({}, 1))
        self.assertIn("미신청", note)

    def test_weather_http_403_stops_quietly(self):
        calls = []

        def get(url):
            calls.append(url)
            raise RuntimeError("API 요청 1회 실패 (HTTPError: HTTP Error 403: Forbidden)")
        w, note = site.fetch_weather("k", items(), get=get)
        self.assertEqual((w, len(calls)), ({}, 1))
        self.assertIn("미신청", note)

    def test_images_budget_and_cache(self):
        its = items()
        calls = []

        def get(url):
            calls.append(url)
            return {"response": {"body": {"items": {"item": [{"imageUrl": "https://example.invalid/a.jpg"}]}}}}
        cache = {"gone": {"m": "", "u": []}}
        note = site.fetch_images("k", its, cache, budget=10, get=get)
        self.assertEqual(len(calls), 10)
        self.assertNotIn("gone", cache)                      # 사라진 캠핑장은 지운다
        self.assertIn("35곳", note)
        site.fetch_images("k", its, cache, budget=100, get=get)
        self.assertEqual(len(cache), 45)
        calls.clear()
        site.fetch_images("k", its, cache, budget=100, get=get)
        self.assertEqual(calls, [])                          # 바뀐 곳이 없으면 호출 안 함

    def test_images_stop_after_failures(self):
        def get(url):
            raise OSError("down")
        cache = {}
        site.fetch_images("k", items(), cache, budget=100, get=get)
        self.assertEqual(cache, {})


class NormalizeTest(unittest.TestCase):
    def test_bad_coords(self):
        c = site.normalize({"contentId": 1, "facltNm": "a", "mapX": "", "mapY": None})
        self.assertEqual((c["id"], c["lat"], c["lng"]), ("1", None, None))

    def test_tel_trailing_hyphen(self):
        self.assertEqual(site.normalize({"tel": "1522-1861-"})["tel"], "1522-1861")


class TravelTest(unittest.TestCase):
    """반려동물 여행·근교·일출일몰·국립공원 요금·찜/체크리스트 페이지."""

    def test_sun_times_seoul_winter(self):
        from datetime import date
        from engine.sites import camping_kr_extra as X
        rise, sset = X.sun_times(37.5665, 126.978, date(2026, 12, 21))
        self.assertTrue("07:40" <= rise <= "07:50", rise)  # 서울 동지 일출 약 07:43
        self.assertTrue("17:10" <= sset <= "17:22", sset)  # 일몰 약 17:17

    def test_platform(self):
        from engine.sites import camping_kr_extra as X
        self.assertEqual(X.platform("https://booking.naver.com/x")[0], "네이버 예약")
        self.assertEqual(X.platform("https://reservation.knps.or.kr/")[0], "국립공원 예약")
        self.assertEqual(X.platform("http://my-camp.kr")[0], "홈페이지 예약")
        self.assertEqual(X.platform("")[0], "")

    def test_parse_knps(self):
        from engine.sites import camping_kr_extra as X
        text = ("상세식별자,국립공원명,시설명,자료단위,상세유형,시설번호,기준인원,주중요금(원),주말성수기요금(원),요금조건,"
                "규격및바닥정보,입퇴실정보,이용조건,편의시설정보,주소\n"
                "a,가야산,백운동 야영장,x,하우스(4인),A1,4,55000,70000,,,오후 3시,,,경북 성주군\n"
                "b,가야산,백운동 야영장,x,하우스(4인),A2,4,50000,70000,,,,,,경북 성주군\n")
        f = X.parse_knps(text)[0]
        self.assertEqual((f["park"], f["name"]), ("가야산", "백운동 야영장"))
        self.assertEqual(f["kinds"][0], {"kind": "하우스", "n": 2, "wd": [50000, 55000], "we": [70000, 70000]})

    def test_fetch_forests_real_response_shape(self):
        """전국휴양림표준데이터는 {"response": …} 없이 {"header", "body"}로 온다 (2026-12-22 실제 응답)."""
        from engine.sites import camping_kr_extra as X
        rows = [{"rcrfrstNm": "기찬자연휴양림", "ctprvnNm": "전라남도", "rcrfrstType": "공유림", "admfee": "무료",
                 "stayngPosblYn": "Y", "mainFcltyNm": "숲속의집+생태숲+야영장",
                 "rdnmadr": "전라남도 영암군 미암면 곤미현로 1190-76", "telephoneNumber": "061-470-2736",
                 "homepageUrl": "https://www.foresttrip.go.kr/indvz/main.do?hmpgId=ID02030121",
                 "latitude": "34.6886543300", "longitude": "126.6002950000"},
                {"rcrfrstNm": "국립희리산해송자연휴양림", "rcrfrstType": "국유림", "latitude": "36.1", "longitude": "126.6",
                 "rdnmadr": "충청남도 서천군", "telephoneNumber": "041-953-2230"}]
        data = {"header": {"resultCode": "00", "resultMsg": "NORMAL SERVICE."},
                "body": {"items": {"item": rows}, "totalCount": "2", "numOfRows": "500", "pageNo": "1"}}
        got = X.fetch_forests("k", lambda u: data, time.time() + 60)
        self.assertEqual(len(got), 2)
        f = next(x for x in got if x["n"] == "기찬자연휴양림")
        self.assertEqual((f["tel"], f["kind"], f["stay"], f["fee"]), ("061-470-2736", "공유림", "Y", "무료"))
        self.assertTrue(f["home"].startswith("https://www.foresttrip.go.kr"))

    def test_fetch_forests_unregistered_key(self):
        from engine.sites import camping_kr_extra as X
        err = {"OpenAPI_ServiceResponse": {"cmmMsgHeader": {"returnReasonCode": "30"}}}
        with self.assertRaises(PermissionError):
            X.fetch_forests("k", lambda u: err, time.time() + 60)

    def test_tour_list_retries_a_dropped_page(self):
        """반려동물 목록은 10쪽 중 1~2쪽이 연결 끊김으로 실패한다 (2026-12-22 두 번 재현). 한 쪽 실패로 전체를 버리지 않는다."""
        from engine.sites import camping_kr_extra as X
        calls = []

        def get(url):
            page = int(re.search(r"pageNo=(\d+)", url).group(1))
            calls.append(page)
            if page == 2 and calls.count(2) == 1:
                raise RuntimeError("API 요청 1회 실패 (RemoteDisconnected)")
            return {"response": {"body": {"items": {"item": [{"contentid": str(page)}]}, "totalCount": 3}}}
        X.RETRY_WAIT = 0
        rows = X._tour_list("https://x.invalid/list", "k", {}, get, time.time() + 60, per=1)
        self.assertEqual([r["contentid"] for r in rows], ["1", "2", "3"])
        self.assertEqual(calls.count(2), 2)

    def test_pet_api_unregistered_is_quiet(self):
        from engine.sites import camping_kr_extra as X

        def opener(*a, **k):
            raise OSError("offline")
        notes, cache = X.collect("k", items(), {}, lambda u: {"OpenAPI_ServiceResponse": {}}, opener=opener)
        self.assertTrue(any("미신청" in n for n in notes), notes)

    def test_pages_exist_and_identity(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        out = pathlib.Path(d.name)
        pets = [{"id": str(i), "t": "관광지", "n": f"공원{i}", "a": "경기도 가평군", "lat": 37.8, "lng": 127.5, "img": ""}
                for i in range(4)]
        rels = site.build(items(), out, "https://x.pages.dev", extras={"pets": pets})
        for r in ("pet/", "checklist/", "saved/"):
            self.assertIn(r, rels)
        home = (out / "index.html").read_text("utf-8")
        head = home.split("</h1>")[0]
        self.assertNotIn("반려", head)                  # 기본은 캠핑: 사이트 이름·첫 화면 제목에 반려동물 강조 없음
        self.assertNotIn('<a href="/pet/">', home.split("</header>")[0])  # 주 메뉴에도 없음
        self.assertIn('href="/pet/"', home)             # 카테고리로는 찾아갈 수 있음
        self.assertIn('href="/pet/"', (out / "theme" / "index.html").read_text("utf-8"))
        self.assertIn('href="/facet/pet/"', home)       # 조건별 목록의 '반려동물 동반'
        detail = next((out / "camp").rglob("index.html")).read_text("utf-8")
        self.assertNotIn("pet-zone", detail)
        ck = (out / "checklist" / "index.html").read_text("utf-8")
        self.assertIn('id="pet"', ck)


class DataDateTest(unittest.TestCase):
    def _home(self, extras):
        with tempfile.TemporaryDirectory() as d:
            site.build(items(), pathlib.Path(d), "https://x.pages.dev", extras=extras)
            return (pathlib.Path(d) / "index.html").read_text("utf-8")

    def test_footer_shows_when_data_was_received(self):  # 이전 데이터로 배포한 날 오늘 날짜를 쓰면 거짓이 된다
        self.assertIn("갱신되며(2026-01-02)", self._home({"_data_date": "2026-01-02"}))

    def test_footer_defaults_to_today(self):
        self.assertIn(f"갱신되며({date.today().isoformat()})", self._home({}))

    def test_camping_uses_snapshot_when_source_is_down(self):
        self.assertTrue(site.USE_SNAPSHOT_IF_DOWN)


if __name__ == "__main__":
    unittest.main()


class CampingPolishTest(unittest.TestCase):
    """2026-12-22 화면 점검에서 나온 7가지."""

    FOREST = {"n": "자굴산 자연휴양림", "lat": 37.65, "lng": 127.5, "a": "경기도 가평군 가평읍 1", "kind": "공유림",
              "fee": "개인(어른1000원+청소년600원+어린이300원) 단체(어른800원+청소년500원+어린이200원) 주차 3000원",
              "stay": "Y", "tel": "031-000-0000", "home": "https://www.foresttrip.go.kr/x", "fac": ""}

    def forests(self):
        dup = dict(self.FOREST, n="자굴산자연휴양림(의령)", lat=37.65001, tel="", home="", id="b")
        others = [dict(self.FOREST, n=f"숲{i}자연휴양림", lat=37.0 + i, id=f"o{i}", fee="무료", stay="N",
                       a=f"경기도 가평군 숲{i}길 {i}") for i in range(3)]
        return [dict(self.FOREST, id="a"), dup] + others

    def build(self, its=None, **extras):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        out = pathlib.Path(d.name)
        site.build(its or items(), out, "https://x.pages.dev", extras=extras)
        return out

    def test_forest_duplicates_merge(self):
        from engine.sites import camping_kr_extra as X
        got = X.dedupe_forests(self.forests())
        names = [f["n"] for f in got]
        self.assertEqual(len(got), 4)
        self.assertIn("자굴산 자연휴양림", names)          # 괄호 없는 이름을 남긴다
        self.assertNotIn("자굴산자연휴양림(의령)", names)

    def test_forest_same_address_merges(self):
        from engine.sites import camping_kr_extra as X
        a = dict(self.FOREST, n="갈모봉자연휴양림(고성)", a="경상남도 고성군 고성읍 갈모봉숲길 42", lat=34.98, lng=128.30)
        b = dict(self.FOREST, n="고성갈모봉 자연휴양림", a="경상남도 고성군 고성읍 갈모봉숲길 42", lat=34.98, lng=128.31)
        c = dict(self.FOREST, n="옆동네자연휴양림", a="경상남도 고성군 다른길 1", lat=34.99, lng=128.40)
        got = X.dedupe_forests([a, b, c])
        self.assertEqual(sorted(f["n"] for f in got), ["고성갈모봉 자연휴양림", "옆동네자연휴양림"])

    def test_forest_keeps_forest_name(self):
        from engine.sites import camping_kr_extra as X
        a = dict(self.FOREST, n="방화동가족휴가촌", a="전북 장수군 번암면 1", lat=35.6, lng=127.5)
        b = dict(self.FOREST, n="방화동자연휴양림", a="전북 장수군 번암면 1", lat=35.6, lng=127.5)
        self.assertEqual([f["n"] for f in X.dedupe_forests([a, b])], ["방화동자연휴양림"])

    def test_forest_fee_short(self):
        from engine.sites import camping_kr_extra as X
        self.assertEqual(X.fee_short("무료"), "무료")
        self.assertEqual(X.fee_short("어른 1000원"), "어른 1000원")
        self.assertEqual(X.fee_short(self.FOREST["fee"]), "어른 1,000원 등")
        self.assertLessEqual(len(X.fee_short("가" * 200)), 31)

    def test_forest_page_tel_stay_short_fee(self):
        html = (self.build(forests=self.forests()) / "forest" / "index.html").read_text("utf-8")
        self.assertIn('href="tel:031-000-0000"', html)
        self.assertIn("숙박 가능", html)
        self.assertIn("입장료 어른 1,000원 등", html)
        self.assertNotIn("청소년600원", html)
        self.assertEqual(html.count("자굴산"), 1)            # 중복 없이 한 번
        self.assertIn("전국 자연휴양림 4곳", html)

    def test_hero_falls_back_to_gallery(self):
        its = items()
        c = next(x for x in its if not x["image"])
        out = self.build(its, images={c["id"]: {"m": c["modified"], "u": ["https://example.invalid/a/g1.jpg",
                                                                       "https://example.invalid/a/g2.jpg"]}})
        html = (out / "camp" / c["id"] / "index.html").read_text("utf-8")
        hero = html.split("<h1>")[0]
        self.assertIn('class="hero', hero)
        self.assertIn("g1.jpg", hero)

    def test_sort_ignores_corporate_prefix(self):
        its = items()
        its[0] = dict(its[0], name="(주)가나캠핑")
        cards = site._cards([its[0], its[1]], sortable=False)
        self.assertIn('data-k="가나캠핑"', cards)
        self.assertEqual(site.sort_name("㈜ 하늘캠핑"), "하늘캠핑")
        self.assertEqual(site.sort_name("주식회사 숲캠핑"), "숲캠핑")

    def test_kakao_button_short(self):
        acts = " ".join(site._actions(items()[0]))
        self.assertIn(">카카오맵<", acts)
        self.assertNotIn("카카오맵에서 보기", acts)


class TelegramRetryTest(unittest.TestCase):
    """2026-12-22: 텔레그램 연결이 한 번 끊겨 빌드·배포는 성공했는데 워크플로가 실패로 기록됐다."""

    def test_retries_after_connection_reset(self):
        import os
        import urllib.error
        from unittest import mock
        calls = []

        def fake(*a, **k):
            calls.append(1)
            if len(calls) == 1:
                raise urllib.error.URLError(ConnectionResetError(104, "Connection reset by peer"))
            return mock.MagicMock()
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "c"}), \
                mock.patch("urllib.request.urlopen", fake), mock.patch("time.sleep"):
            self.assertTrue(core.telegram("hi"))
        self.assertEqual(len(calls), 2)


class SitemapLastmodTest(unittest.TestCase):
    """lastmod는 페이지 본문이 실제로 바뀐 날만 바뀐다 (매일 바뀌는 바닥글 날짜는 무시)."""

    def build(self, out, pages):
        for rel, html in pages.items():
            core.write_page(out, rel, html)
        return list(pages)

    def lastmods(self, out):
        sm = (out / "sitemap.xml").read_text("utf-8")
        return dict(re.findall(r"<loc>https://x\.dev/([^<]*)</loc><lastmod>([^<]+)</lastmod>", sm))

    def test_keeps_date_when_body_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            out, state = pathlib.Path(d) / "o", pathlib.Path(d) / "lastmod.json"
            page = lambda body, day: f"<html><head><title>T</title></head><body><main>{body}</main><footer>checked {day}</footer></body></html>"
            rels = self.build(out, {"": page("home", 1), "a/": page("A", 1), "b/": page("B", 1)})
            core.write_sitemap(out, "https://x.dev", rels, state_path=state, today="2026-12-20")
            self.assertEqual(set(self.lastmods(out).values()), {"2026-12-20"})

            # 다음 날: a만 본문이 바뀜, 바닥글 날짜는 모두 바뀜, c는 새 페이지
            rels = self.build(out, {"": page("home", 2), "a/": page("A2", 2), "b/": page("B", 2), "c/": page("C", 2)})
            core.write_sitemap(out, "https://x.dev", rels, state_path=state, today="2026-12-21")
            self.assertEqual(self.lastmods(out), {"": "2026-12-20", "a/": "2026-12-21",
                                                  "b/": "2026-12-20", "c/": "2026-12-21"})

    def test_without_state_uses_today(self):
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d)
            rels = self.build(out, {"a/": "<body>A<footer>x</footer></body>"})
            core.write_sitemap(out, "https://x.dev", rels, today="2026-12-21")
            self.assertEqual(self.lastmods(out), {"a/": "2026-12-21"})

    def test_removed_pages_leave_state(self):
        with tempfile.TemporaryDirectory() as d:
            out, state = pathlib.Path(d) / "o", pathlib.Path(d) / "lastmod.json"
            rels = self.build(out, {"a/": "<body>A</body>", "b/": "<body>B</body>"})
            core.write_sitemap(out, "https://x.dev", rels, state_path=state, today="2026-12-20")
            core.write_sitemap(out, "https://x.dev", ["a/"], state_path=state, today="2026-12-21")
            self.assertEqual(sorted(json.loads(state.read_text("utf-8"))), ["a/"])


class CampingUsabilityTest(unittest.TestCase):
    """2026-12-22 사용성 재점검: 404, 소개·개인정보, 메뉴 현재 위치, 전화·주소 복사."""

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.TemporaryDirectory()
        cls.out = pathlib.Path(cls.d.name)
        cls.rels = site.build(items(), cls.out, "https://x.pages.dev")

    @classmethod
    def tearDownClass(cls):
        cls.d.cleanup()

    def test_404_page(self):
        html = (self.out / "404.html").read_text("utf-8")
        self.assertIn('<meta name="robots" content="noindex">', html)
        self.assertNotIn('rel="canonical"', html)
        self.assertIn('action="/map/"', html)               # 검색으로 다시 찾기
        self.assertIn('href="/region/gyeonggi/"', html)     # 지역 링크
        self.assertNotIn("404.html", self.rels)             # 사이트맵에 넣지 않는다

    def test_about_page_and_footer_links(self):
        self.assertIn("about/", self.rels)
        about = (self.out / "about" / "index.html").read_text("utf-8")
        self.assertIn('id="privacy"', about)
        self.assertIn("localStorage", about)
        self.assertIn('id="contact"', about)
        self.assertIn('href="mailto:contact@campingkr.com"', about)
        self.assertIn("문의 메일을 보내면", about)  # 메일로 받는 정보도 개인정보 안내에 적는다
        home = (self.out / "index.html").read_text("utf-8")
        self.assertIn('href="/about/#privacy"', home.split("<footer>")[1])
        self.assertIn('href="/about/#contact"', home.split("<footer>")[1])

    def test_menu_marks_current_section(self):
        nav = lambda rel: (self.out / rel / "index.html").read_text("utf-8").split('aria-label="주 메뉴">')[1].split("</nav>")[0]
        self.assertIn('href="/map/" aria-current="page"', nav("map"))
        self.assertIn('href="/theme/" aria-current="true"', nav("facet/online"))
        self.assertNotIn("aria-current", nav(""))

    def test_detail_tel_link_and_copy_address(self):
        c = next(c for c in items() if c["tel"])
        html = (self.out / "camp" / c["id"] / "index.html").read_text("utf-8")
        facts = html.split('class="facts">')[1].split("</table>")[0]
        self.assertIn('href="tel:', facts)
        self.assertIn('class="copy lnk" data-copy=', facts)


class DetailIntroTest(unittest.TestCase):
    """상세 페이지 '소개': 특징(featureNm)과 소개글(intro)이 둘 다 있으면 둘 다 보여 준다."""

    def intro(self, feature, desc):
        its = items()
        its[0].update(feature=feature, desc=desc)
        with tempfile.TemporaryDirectory() as d:
            site.build(its, pathlib.Path(d), "https://x.pages.dev")
            html = (pathlib.Path(d) / "camp" / its[0]["id"] / "index.html").read_text("utf-8")
        parts = html.split("<h2>소개</h2>")
        return re.findall(r'<p class="pre">(.*?)</p>', parts[1].split("</section>")[0], re.S) if len(parts) > 1 else None

    def test_shows_both_texts(self):
        self.assertEqual(self.intro("매주 화요일 휴무", "잣나무 숲속에 있는 야영장이다."),
                         ["매주 화요일 휴무", "잣나무 숲속에 있는 야영장이다."])

    def test_single_text(self):
        self.assertEqual(self.intro("동물 모양 카라반", ""), ["동물 모양 카라반"])
        self.assertEqual(self.intro("", "잣나무 숲속에 있는 야영장이다."), ["잣나무 숲속에 있는 야영장이다."])

    def test_no_section_without_text(self):
        self.assertIsNone(self.intro("", ""))

    def test_repeated_text_shown_once(self):  # 띄어쓰기·문장부호만 다른 반복도 한 번만
        long = "계곡 옆 캠핑장! 여름에 시원하다."
        self.assertEqual(self.intro("계곡옆 캠핑장", long), [long])
        self.assertEqual(self.intro(long, "계곡옆 캠핑장"), [long])
        self.assertEqual(self.intro(long, long), [long])
