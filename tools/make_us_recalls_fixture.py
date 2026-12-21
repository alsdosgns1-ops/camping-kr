"""NHTSA 리콜 zip에서 테스트용 샘플 TSV를 뽑는다 (한 줄씩 읽어 메모리를 거의 안 씀).

    python3 tools/make_us_recalls_fixture.py FLAT_RCL_POST_2010.zip tests/fixtures/us_recalls_sample.tsv
"""
import io
import sys
import zipfile

# 리콜 번호 → 이 샘플로 확인하는 것
CAMPAIGNS = {
    "23V283000": "Do Not Drive (Ford Ranger, Bronco 2023)",
    "22V346000": "Park Outside (Ford Expedition, Lincoln Navigator 2021)",
    "19V060000": "Honda Accord 2015-2017 여러 연식",
    "22V013000": "F-450/F-550은 남고 F-650은 빠짐",
    "22V896000": "Volvo VNL만 → 리콜 전체 제외",
    "22V729000": "Forest River RV → 제외",
    "22E102000": "장비 리콜 → 제외",
    "10V035000": "Toyota Camry 2007-2008 → 2015년 이전 제외",
    "22V781000": "Harley-Davidson (최대 40행)",
}
MAX_ROWS = 40


def main(zip_path, out_path):
    kept = {k: 0 for k in CAMPAIGNS}
    with zipfile.ZipFile(zip_path) as z, z.open(z.namelist()[0]) as f, \
            open(out_path, "w", encoding="utf-8", newline="") as out:
        for line in io.TextIOWrapper(f, encoding="utf-8", errors="replace", newline=""):
            camp = line.split("\t", 2)[1]
            if camp in kept and kept[camp] < MAX_ROWS:
                kept[camp] += 1
                out.write(line if line.endswith("\n") else line + "\n")
    print(kept)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
