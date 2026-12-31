import os
import io
import json
import time
import urllib.parse
import textwrap
from datetime import datetime, timezone, timedelta
import requests
from bs4 import BeautifulSoup
from google import genai
from PIL import Image, ImageDraw, ImageFont

KST = timezone(timedelta(hours=9))
today = datetime.now(KST)
date_str = today.strftime("%Y년 %m월 %d일")
month_day_str = f"{today.month}월 {today.day}일"
weekday_kor = ["월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"][today.weekday()]

ZODIAC_MAP = {
    "おひつじ座": ("♈", "양자리"),
    "おうし座": ("♉", "황소자리"),
    "ふたご座": ("♊", "쌍둥이자리"),
    "かに座": ("♋", "게자리"),
    "しし座": ("♌", "사자자리"),
    "おとめ座": ("♍", "처녀자리"),
    "てんびん座": ("♎", "천칭자리"),
    "さそり座": ("♏", "전갈자리"),
    "いて座": ("♐", "사수자리"),
    "やぎ座": ("♑", "염소자리"),
    "みずがめ座": ("♒", "물병자리"),
    "うお座": ("♓", "물고기자리"),
}

def fetch_ohaasa():
    url = "https://asahi.co.jp"
    headers = {"User-Agent": "Mozilla/5.0"}
    res = requests.get(url, headers=headers, timeout=15)
    res.encoding = res.apparent_encoding
    soup = BeautifulSoup(res.text, "html.parser")
    full_text = soup.get_text("\n", strip=True)

    # 안전장치: 오늘 날짜(M月D日)가 페이지에 반영되었는지 확인
    jp_date_check = f"{today.month}月{today.day}日"
    if jp_date_check not in full_text:
        raise RuntimeError(f"아직 공식 홈페이지에 오늘({jp_date_check}) 운세가 업데이트되지 않았습니다.")

    raw_items = []
    for li in soup.select(".oa_horoscope_list li, .horoscope_list li, ul li"):
        text = li.get_text(" ", strip=True)
        for jp_name in ZODIAC_MAP:
            if jp_name in text and len(text) > 15:
                raw_items.append(text)
                break
    return "\n".join(raw_items[:12]) if raw_items else full_text[:3500]

def translate_and_extract_prompt(raw_text):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
다음은 오늘({date_str}) 일본 아사히TV 오하아사 별자리 운세 원문입니다.
아래 JSON 객체 형식으로만 정확히 출력하세요. 마크다운 코드블록 없이 순수 JSON만 반환하세요.

[규칙]
1. rankings: 1위부터 12위까지 순서대로 담은 배열
   - rank: 순위 숫자 (1~12)
   - zodiac: 한국어 별자리 이름 (쌍둥이자리, 물병자리, 천칭자리, 처녀자리, 사수자리, 사자자리, 물고기자리, 황소자리, 전갈자리, 염소자리, 양자리, 게자리 중 하나)
   - text: 한국어 운세 한 줄 요약 (28~42자 내외, '~하는 날', '~하기 좋은 날' 등 명사형 종결). 원문에 행운 요소가 있는 순위는 끝에 ' / 색상 · 아이템' 형태로 추가.
2. image_prompt: 오늘 1위 별자리의 운세 분위기와 행운 요소를 바탕으로 AI 일러스트를 그리기 위한 짧은 영어 프롬프트 (감성적이고 따뜻한 파스텔 일러스트 스타일, 글자 포함 금지).

[출력 예시]
{{
  "image_prompt": "cute cozy illustration of a golden key and starry sky lanterns, soft pastel dark background, lofi aesthetic, no text",
  "rankings": [
    {{"rank": 1, "zodiac": "쌍둥이자리", "text": "최고의 행운이 따르며 하루를 기분 좋게 시작하기 좋은 날"}}
  ]
}}

[원문 데이터]
{raw_text}
"""
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    cleaned = response.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(cleaned)

def generate_ai_illustration(image_prompt, size=(280, 280)):
    try:
        encoded = urllib.parse.quote(image_prompt)
        seed = int(today.strftime("%Y%m%d"))
        url = f"https://pollinations.ai{encoded}?width=512&height=512&seed={seed}&nologo=true"
        res = requests.get(url, timeout=45)
        res.raise_for_status()
        ai_img = Image.open(io.BytesIO(res.content)).convert("RGBA")
        ai_img = ai_img.resize(size, Image.Resampling.LANCZOS)

        mask = Image.new("L", size, 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.rounded_rectangle([(0, 0), size], radius=28, fill=255)
        rounded_img = Image.new("RGBA", size, (0, 0, 0, 0))
        rounded_img.paste(ai_img, (0, 0), mask)
        return rounded_img
    except Exception as e:
        print("⚠️ AI 일러스트 생성 지연으로 기본 그래픽으로 대체합니다:", e)
        return None

def create_story_image(data, output_path="ohaasa_story.png"):
    items = data["rankings"]
    image_prompt = data.get("image_prompt", "cute starry night aesthetic illustration, no text")

    W, H = 1080, 1920
    img = Image.new("RGBA", (W, H), "#121212")
    draw = ImageDraw.Draw(img)

    font_bold = "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"
    font_reg = "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"

    font_title = ImageFont.truetype(font_bold, 34)
    font_sub = ImageFont.truetype(font_reg, 22)
    font_rank = ImageFont.truetype(font_bold, 23)
    font_zodiac = ImageFont.truetype(font_bold, 23)
    font_desc = ImageFont.truetype(font_reg, 22)
    font_big_date = ImageFont.truetype(font_bold, 48)
    font_badge = ImageFont.truetype(font_bold, 24)
    font_1st_title = ImageFont.truetype(font_bold, 28)

    # 1. 좌측 상단 헤더
    draw.text((40, 65), f"{date_str} 오하아사 순위", fill="#FFFFFF", font=font_title)
    draw.text((40, 118), "별자리, 한 줄 요약 및 행운 요소", fill="#A0A0A0", font=font_sub)

    # 2. 우측 상단 날짜 배지
    draw.rounded_rectangle([(760, 65), (1040, 225)], radius=24, fill="#1E1E24", outline="#383842", width=2)
    draw.text((788, 88), month_day_str, fill="#FFFFFF", font=font_big_date)
    draw.text((792, 158), f"✨ {weekday_kor}", fill="#FFD166", font=font_badge)

    # 3. 오늘의 1위 별자리 스페셜 카드
    first_item = items[0]
    first_zodiac = first_item["zodiac"]
    kr_to_emoji = {v[1]: v[0] for v in ZODIAC_MAP.values()}
    first_emoji = kr_to_emoji.get(first_zodiac, "👑")

    draw.rounded_rectangle([(760, 255), (1040, 620)], radius=24, fill="#1A1B26", outline="#FFD166", width=2)
    draw.text((785, 280), "👑 TODAY'S 1ST", fill="#FFD166", font=font_sub)

    custom_asset_path = f"assets/{first_zodiac}.png"
    if os.path.exists(custom_asset_path):
        char_img = Image.open(custom_asset_path).convert("RGBA").resize((170, 170), Image.Resampling.LANCZOS)
        img.paste(char_img, (815, 325), char_img)
    else:
        draw.ellipse([(835, 330), (965, 460)], fill="#282A3A", outline="#FFD166", width=2)
        draw.text((875, 365), first_emoji, fill="#FFD166", font=ImageFont.truetype(font_bold, 54))

    draw.text((825, 485), first_zodiac, fill="#FFFFFF", font=font_1st_title)
    short_1st = textwrap.fill(first_item["text"].split("/")[0].strip(), width=13)
    draw.multiline_text((785, 530), short_1st, fill="#CCCCCC", font=ImageFont.truetype(font_reg, 19), spacing=6)

    # 4. 매일 AI가 새로 그리는 오늘의 운세 감성 일러스트
    ai_illust = generate_ai_illustration(image_prompt, size=(280, 280))
    if ai_illust:
        img.paste(ai_illust, (760, 655), ai_illust)
        draw.text((765, 950), "🎨 Today's Mood Art", fill="#888888", font=ImageFont.truetype(font_reg, 18))

    # 우측 최하단 계정 워터마크
    draw.text((785, 1775), "별자리 공방", fill="#888888", font=font_badge)
    draw.text((785, 1815), "@astro.star.sign", fill="#555555", font=font_sub)

    # 5. 좌측 1~12위 순위표
    table_x = 35
    table_w = 700
    start_y = 175
    row_h = 136

    draw.line([(table_x, start_y), (table_x + table_w, start_y)], fill="#2E2E2E", width=2)

    for idx, item in enumerate(items[:12]):
        y = start_y + idx * row_h
        rank_str = f"{item['rank']}위"
        zodiac_name = item["zodiac"]
        emoji = kr_to_emoji.get(zodiac_name, "✨")
        desc = item["text"]

        rank_color = "#FFD166" if item["rank"] <= 3 else "#E0E0E0"

        draw.text((48, y + 25), rank_str, fill=rank_color, font=font_rank)
        draw.text((135, y + 22), f"{emoji} {zodiac_name}", fill="#FFFFFF", font=font_zodiac)

        wrapped = textwrap.fill(desc, width=21)
        draw.multiline_text((285, y + 20), wrapped, fill="#DCDCDC", font=font_desc, spacing=8)

        draw.line([(table_x, y + row_h), (table_x + table_w, y + row_h)], fill="#262626", width=1)

    final_img = img.convert("RGB")
    final_img.save(output_path)
    return output_path

def upload_to_imgbb(image_path):
    api_key = os.environ["IMGBB_API_KEY"]
    with open(image_path, "rb") as f:
        res = requests.post(
            "https://imgbb.com",
            params={"key": api_key, "expiration": 600},
            files={"image": f},
            timeout=30
        )
    res.raise_for_status()
    return res.json()["data"]["url"]

def publish_instagram_story(image_url):
    ig_user_id = os.environ["IG_USER_ID"]
    access_token = os.environ["IG_ACCESS_TOKEN"]
    base_url = f"https://facebook.com{ig_user_id}"

    create_res = requests.post(
        f"{base_url}/media",
        data={
            "image_url": image_url,
            "media_type": "STORIES",
            "access_token": access_token
        },
        timeout=30
    )
    create_res.raise_for_status()
    creation_id = create_res.json()["id"]

    time.sleep(10)

    publish_res = requests.post(
        f"{base_url}/media_publish",
        data={
            "creation_id": creation_id,
            "access_token": access_token
        },
        timeout=30
    )
    publish_res.raise_for_status()
    print("✅ 인스타그램 스토리 자동 업로드 완료:", publish_res.json())

if __name__ == "__main__":
    raw = fetch_ohaasa()
    parsed_data = translate_and_extract_prompt(raw)
    img_path = create_story_image(parsed_data)
    public_img_url = upload_to_imgbb(img_path)
    publish_instagram_story(public_img_url)
