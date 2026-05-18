# pip install selenium
# pip install webdriver_manager
# pip install paddlepaddle==2.6.2
# pip install paddleocr==2.8.1

import json
import os
import re
import tempfile
import requests
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from paddleocr import PaddleOCR

# 네이버 API 설정
client_id = "qdrPVw0WtyIj5d3l1uoM"
client_secret = "czfuqupEJa"
url = "https://openapi.naver.com/v1/search/blog"

keyword = input("검색 API 검색어: ")
display_count = 1


# 광고/바이럴 판별 키워드 설정
TARGET_KEYWORDS = ["업체", "소정", "대가", "서포터즈", "협찬", "지원"]

params = {"query": keyword, "display": display_count, "sort": "sim"}

headers = {"X-Naver-Client-Id": client_id, "X-Naver-Client-Secret": client_secret}


# OCR 및 브라우저 초기화
print("\nOCR 모델을 로드합니다... (초기 로딩에 시간이 걸릴 수 있습니다)")
ocr = PaddleOCR(lang="korean", use_textline_orientation=True, use_mkldnn=False)

chrome_options = Options()
chrome_options.add_argument("--headless")
chrome_options.add_argument("--no-sandbox")
chrome_options.add_argument("--disable-dev-shm-usage")

print("브라우저를 실행합니다...")
driver = webdriver.Chrome(
    service=Service(ChromeDriverManager().install()), options=chrome_options
)


# 이미지 URL을 다운로드 및 OCR 분석 후 텍스트 반환
def extract_text_from_image(img_url):
    if not img_url or not img_url.startswith("http"):
        return ""

    try:
        img_headers = {"Referer": "https://blog.naver.com/"}
        img_resp = requests.get(img_url, headers=img_headers, timeout=10)

        if img_resp.status_code == 200:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp_file:
                tmp_file.write(img_resp.content)
                tmp_path = tmp_file.name

            result = ocr.ocr(tmp_path)
            os.remove(tmp_path)

            if result and result[0]:
                extracted_texts = [line[1][0] for line in result[0]]
                return " ".join(extracted_texts)
    except Exception as e:
        print(f"    [!] 이미지 분석 실패: {e}")

    return ""


# 블로그 URL에서 제목과 본문 추출.
def get_blog_data(blog_url):
    try:
        if "blog.naver.com" in blog_url and "m.blog.naver.com" not in blog_url:
            blog_url = blog_url.replace("blog.naver.com", "m.blog.naver.com")

        driver.get(blog_url)

        # 제목
        title_element = WebDriverWait(driver, 5).until(
            EC.presence_of_element_located(
                (
                    By.CSS_SELECTOR,
                    "h2.se-title-text, h2.title, div.se-title-text, span.se-combined-title-text",
                )
            )
        )
        title = title_element.get_attribute("title")
        if not title or title.strip() == "":
            title = title_element.text

        # 본문
        content_element = WebDriverWait(driver, 5).until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "div.se-main-container, div.post_ct")
            )
        )

        js_script = """
        let container = arguments[0];
        let imgs = Array.from(container.getElementsByTagName('img'));
        for(let i = 0; i < imgs.length; i++) {
            let src = imgs[i].getAttribute('data-lazy-src') || imgs[i].src || '';
            let textNode = document.createTextNode('\\n[NAVER_IMG_URL:' + src + ']\\n');
            imgs[i].parentNode.replaceChild(textNode, imgs[i]);
        }
        """
        driver.execute_script(js_script, content_element)
        content = content_element.text

        # 이미지 처리
        pattern = re.compile(r"\[NAVER_IMG_URL:(.*?)\]")
        matches = pattern.findall(content)

        if matches:
            total_imgs = len(matches)
            target_indices = set()

            if total_imgs <= 3:
                target_indices.update(range(total_imgs))
            else:
                target_indices.update([0, 1, total_imgs - 1])

            print(
                f"  -> 총 {total_imgs}개의 이미지 중 앞뒤 {len(target_indices)}개만 OCR을 수행합니다."
            )

        for i, img_url in enumerate(matches):
            if i in target_indices and img_url:
                ocr_text = extract_text_from_image(img_url)
                if ocr_text.strip():
                    replace_str = f"\n[이미지 텍스트: {ocr_text}]\n"
                else:
                    replace_str = f"\n[image_{i + 1}]\n"
            else:
                replace_str = f"\n[image_{i + 1}]\n"

            content = content.replace(f"[NAVER_IMG_URL:{img_url}]", replace_str, 1)

        return title.strip(), content.strip()

    except Exception as e:
        return "제목 추출 실패", f"본문 추출 실패: {e}"


# 메인
print("\nAPI 호출 중...")
response = requests.get(url, params=params, headers=headers)
blog_results = []

if response.status_code == 200:
    data = response.json()

    for idx, item in enumerate(data["items"], start=1):
        raw_link = item["link"]
        print(f"\n[{idx}/{display_count}] 블로그 수집 중: {raw_link}")

        scraped_title, scraped_content = get_blog_data(raw_link)

        label = 0
        detected_sentences = []

        lines = scraped_content.split("\n")
        for line in lines:
            line_stripped = line.strip()
            if not line_stripped:
                continue

            for kw in TARGET_KEYWORDS:
                if kw in line_stripped:
                    label = 1
                    detected_sentences.append((kw, line_stripped))

        # 결과 출력
        if label == 1:
            print("광고/협찬 의심글(Label: 1)")
            # 중복 문장 출력 방지를 위해 Set 활용 후 순회
            for kw, sentence in set(detected_sentences):
                print(f"      - 키워드 '{kw}' 검출: \"{sentence}\"")
        else:
            print("일반글 추정(Label: 0)")

        # 데이터 저장 구조 완성
        blog_item = {
            "title": scraped_title,
            "link": raw_link,
            "body": scraped_content,
            "label": label,
        }
        blog_results.append(blog_item)

else:
    print(f"API Error: {response.status_code}")

driver.quit()


# JSON 파일 저장
if blog_results:
    target_filename = "blog_data.json"
    existing_data = []

    if os.path.exists(target_filename):
        try:
            with open(target_filename, "r", encoding="utf-8") as f:
                existing_data = json.load(f)
        except json.JSONDecodeError:
            pass

    existing_links = {item["link"] for item in existing_data}
    new_data_filtered = [
        item for item in blog_results if item["link"] not in existing_links
    ]
    existing_data.extend(new_data_filtered)

    with open(target_filename, "w", encoding="utf-8") as f:
        json.dump(existing_data, f, ensure_ascii=False, indent=4)

    print("\n" + "=" * 50)
    if new_data_filtered:
        print(
            f"새로운 데이터 {len(new_data_filtered)}건 누적 저장 완료! (총 누적: {len(existing_data)}건)"
        )
    else:
        print(f"추가할 새로운 데이터가 없습니다. (총 누적: {len(existing_data)}건)")
    print("=" * 50)
else:
    print("\n수집된 데이터가 없어 파일을 저장하지 않았습니다.")
