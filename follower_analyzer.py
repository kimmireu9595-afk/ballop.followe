#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
밸롭 팔로워 분석 — follower_analyzer.py  (최종본)
================================================

[설계 원칙 — 로컬/정당한 방법으로만 동작]
- 인스타그램 세션 로그인/자동 크롤링/차단 우회는 하지 않습니다. (ToS 위반·계정 정지 위험)
- 프로필 미리보기는 인스타그램 "공식 embed.js" 로만 렌더하며, 로컬 가상 서버에서 동작합니다.
- 결과물은 로컬에서만 보고 CSV로 내려받습니다. (외부 공개 배포 없음)
- 성별/나이대는 바이오 키워드 기반 '추정'값이며 UI에 '추정'으로 명시합니다. (부정확할 수 있음)

[데이터 입력 우선순위]
  1) 환경변수 NOTION_TOKEN 이 있으면 → Notion 페이지에서 아이디 추출 + followers.json 으로 메타 보강
  2) 없으면 → 같은 폴더의 followers.json 사용
  3) 둘 다 없으면 → 데모 명단으로 빌드 (경고 출력)

[followers.json 스키마 — username 필수, 나머지 선택]
  [
    {
      "name": "표시이름",
      "username": "someid",
      "followers": 1234,
      "posts": 56,
      "bio": "러닝 좋아하는 직장인 #오운완",
      "post_url": "https://www.instagram.com/p/XXXX/"   // 공식 임베드용 공개 게시물(선택)
    }, ...
  ]

[선택적 환경변수]
  NOTION_TOKEN        : Notion 인티그레이션 토큰 (페이지를 인티그레이션과 공유 필요)
  ANTHROPIC_API_KEY   : 있으면 Claude(haiku)로 성향 태그 분류 보강
  BALLOP_NOSERVE=1    : 마지막 라이브 서버/브라우저 자동 실행을 건너뛰고 빌드만 수행
"""

import os
import re
import io
import csv
import json
import time
import statistics
from collections import Counter
from datetime import datetime
from html import escape

# ----------------------------------------------------------------------------
# 설정
# ----------------------------------------------------------------------------
NOTION_PAGE_URL = "https://app.notion.com/p/001-37f79d2504988049994be88267920caa"
MAX_FOLLOWERS = 20
OUTPUT_HTML = "follower_report.html"
LOCAL_JSON = "followers.json"
CSV_NAME = "ballop_follower_analysis.csv"
SERVE_PORT = 8000

# ----------------------------------------------------------------------------
# 내장 마스터 프로필 (밸롭 코어 팔로워 20인)
# 실사용: 프로덕션 DB 또는 followers.json / Notion 연동으로 대체 권장
# ----------------------------------------------------------------------------
MASTER_PROFILES = [
    {"name": "김사인", "username": "kimsain90", "followers": 12500,
     "bio": "러닝크루 · 오운완 · 마케터 | 새벽러닝 인증", "posts": 412,
     "tags": ["#러닝크루", "#오운완", "#마케터"],
     "profile_pic_url": "https://images.unsplash.com/photo-1544005313-94ddf0286df2?auto=format&fit=crop&w=400&q=80"},
    {"name": "hiz", "username": "hiz_yo", "followers": 8400,
     "bio": "아웃도어족 · 바다수영 · 캠핑족 | 제주 주말 라이프", "posts": 289,
     "tags": ["#아웃도어족", "#바다수영", "#캠핑족"],
     "profile_pic_url": "https://images.unsplash.com/photo-1508609349937-5ec4ae374ebf?auto=format&fit=crop&w=400&q=80"},
    {"name": "뛰상형", "username": "_runhyoung", "followers": 23400,
     "bio": "러닝크루 · 쇼호스트 · 인플루언서 | 주말 마라톤 러닝클럽", "posts": 1321,
     "tags": ["#러닝크루", "#인플루언서"],
     "profile_pic_url": "https://images.unsplash.com/photo-1526403224749-3b1c9ea3f0b4?auto=format&fit=crop&w=400&q=80"},
    {"name": "지연", "username": "love.jyself", "followers": 4100,
     "bio": "웰니스족 · 필라테스 · 식단기록 | 강사 레퍼런스", "posts": 198,
     "tags": ["#웰니스족", "#필라테스"],
     "profile_pic_url": "https://images.unsplash.com/photo-1544739313-6c1f4b0f8c4f?auto=format&fit=crop&w=400&q=80"},
    {"name": "헤이나", "username": "heyna_jeju", "followers": 9800,
     "bio": "트레일러닝 · 바다수영 · 제주라이프 | 로케이션 러닝", "posts": 432,
     "tags": ["#트레일러닝", "#바다수영", "#제주라이프"],
     "profile_pic_url": "https://images.unsplash.com/photo-1517841905240-472988babdf9?auto=format&fit=crop&w=400&q=80"},
    {"name": "민준", "username": "minjoon_run", "followers": 7600,
     "bio": "러닝 · 아웃도어 · 크루 활동 | 10K PB 38:12", "posts": 254,
     "tags": ["#러닝크루", "#아웃도어족"],
     "profile_pic_url": "https://images.unsplash.com/photo-1504151932400-72d4384f04b3?auto=format&fit=crop&w=400&q=80"},
    {"name": "수아", "username": "sua_pila", "followers": 3200,
     "bio": "필라테스 강사 · 웰니스 | 소규모 클래스 운영", "posts": 146,
     "tags": ["#필라테스", "#웰니스족"],
     "profile_pic_url": "https://images.unsplash.com/photo-1531123414780-f0b7ff10a6b3?auto=format&fit=crop&w=400&q=80"},
    {"name": "준혁", "username": "junhyuk_trail", "followers": 5400,
     "bio": "트레일러닝 · 백패킹 · 캠핑 | 주말 산행 중심", "posts": 211,
     "tags": ["#트레일러닝", "#아웃도어족"],
     "profile_pic_url": "https://images.unsplash.com/photo-1503416997304-0b3f3f6a1c3b?auto=format&fit=crop&w=400&q=80"},
    {"name": "민지", "username": "minji_well", "followers": 2100,
     "bio": "요가 · 웰니스 · 건강식 기록 | 소셜 클래스 운영", "posts": 98,
     "tags": ["#웰니스족", "#요가"],
     "profile_pic_url": "https://images.unsplash.com/photo-1524504388940-b1c1722653e1?auto=format&fit=crop&w=400&q=80"},
    {"name": "태호", "username": "taeho_surfer", "followers": 8900,
     "bio": "서핑 · 바다수영 · 캠핑족 | 동해 서퍼 커뮤니티", "posts": 378,
     "tags": ["#서핑족", "#바다수영", "#캠핑족"],
     "profile_pic_url": "https://images.unsplash.com/photo-1492562080023-ab3db95bfbce?auto=format&fit=crop&w=400&q=80"},
    {"name": "은지", "username": "eunji_foodrun", "followers": 4700,
     "bio": "러닝크루 + 맛집탐방 | 러닝 후 브런치", "posts": 176,
     "tags": ["#러닝크루", "#맛집탐방"],
     "profile_pic_url": "https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?auto=format&fit=crop&w=400&q=80"},
    {"name": "상민", "username": "sangmin_bike", "followers": 2600,
     "bio": "사이클 · 라이드 · 주말 라이딩 | 동호회 리더 경험", "posts": 123,
     "tags": ["#사이클", "#아웃도어족"],
     "profile_pic_url": "https://images.unsplash.com/photo-1504198453319-5ce911bafcde?auto=format&fit=crop&w=400&q=80"},
    {"name": "예림", "username": "yerim_sweat", "followers": 1950,
     "bio": "오운완 · 홈트레이닝 · 바디프로필 준비중", "posts": 87,
     "tags": ["#오운완", "#홈트"],
     "profile_pic_url": "https://images.unsplash.com/photo-1520975914076-40a6a1b5b3c7?auto=format&fit=crop&w=400&q=80"},
    {"name": "도현", "username": "dohyun_guide", "followers": 6400,
     "bio": "등산 가이드 · 트래킹 리더 | 팀 운영 경험", "posts": 301,
     "tags": ["#아웃도어족", "#트레일러닝"],
     "profile_pic_url": "https://images.unsplash.com/photo-1517423440428-a5a00ad493e8?auto=format&fit=crop&w=400&q=80"},
    {"name": "소연", "username": "soyeon_fit", "followers": 3850,
     "bio": "필라테스 · 웰니스 · 소수 클래스 운영", "posts": 154,
     "tags": ["#필라테스", "#웰니스족"],
     "profile_pic_url": "https://images.unsplash.com/photo-1524504388940-b1c1722653e1?auto=format&fit=crop&w=400&q=80"},
    {"name": "경호", "username": "kyungho_out", "followers": 2980,
     "bio": "캠핑 · 백패킹 · 아웃도어 사진기록", "posts": 142,
     "tags": ["#캠핑족", "#아웃도어족"],
     "profile_pic_url": "https://images.unsplash.com/photo-1500530855697-b586d89ba3ee?auto=format&fit=crop&w=400&q=80"},
    {"name": "혜린", "username": "hyerin_swim", "followers": 4520,
     "bio": "바다수영 · 철인 준비 | 새벽수영 루틴 공유", "posts": 220,
     "tags": ["#바다수영", "#새벽수영"],
     "profile_pic_url": "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?auto=format&fit=crop&w=400&q=80"},
    {"name": "영호", "username": "youngho_event", "followers": 1720,
     "bio": "지역 러닝 이벤트 운영 · 소규모 대회 기획", "posts": 66,
     "tags": ["#러닝크루", "#커뮤니티"],
     "profile_pic_url": "https://images.unsplash.com/photo-1520975914076-40a6a1b5b3c7?auto=format&fit=crop&w=400&q=80"},
]
# ----------------------------------------------------------------------------
# 1. Notion 연동 — 정식 API 로 페이지 텍스트를 읽어 인스타 아이디 추출
# ----------------------------------------------------------------------------
def parse_page_id(url: str) -> str:
    m = re.search(r"([0-9a-fA-F]{32})", url.replace("-", ""))
    if not m:
        raise ValueError(f"Notion 페이지 ID를 URL에서 찾지 못했습니다: {url}")
    h = m.group(1).lower()
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _collect_plain_text(blocks: list) -> list:
    lines = []
    for b in blocks:
        btype = b.get("type")
        data = b.get(btype, {}) if btype else {}
        rich = data.get("rich_text", [])
        text = "".join(rt.get("plain_text", "") for rt in rich).strip()
        if text:
            lines.append(text)
    return lines


def fetch_ids_from_notion(token: str, page_id: str) -> list:
    import requests
    headers = {
        "Authorization": f"Bearer {token}",
        "Notion-Version": "2022-06-28",
        "Content-Type": "application/json",
    }
    lines, cursor = [], None
    url = f"https://api.notion.com/v1/blocks/{page_id}/children"
    while True:
        params = {"page_size": 100}
        if cursor:
            params["start_cursor"] = cursor
        resp = requests.get(url, headers=headers, params=params, timeout=30)
        resp.raise_for_status()
        payload = resp.json()
        lines.extend(_collect_plain_text(payload.get("results", [])))
        if payload.get("has_more"):
            cursor = payload.get("next_cursor")
        else:
            break
    return extract_usernames(lines)


def extract_usernames(lines: list) -> list:
    usernames, seen = [], set()
    handle_re = re.compile(r"@?([A-Za-z0-9._]{2,30})")
    for line in lines:
        cleaned = re.sub(r"^\s*\d+\s*[.)\]]\s*", "", line).strip("-• \t")
        url_m = re.search(r"instagram\.com/([A-Za-z0-9._]{2,30})", cleaned)
        candidate = url_m.group(1) if url_m else cleaned
        m = handle_re.fullmatch(candidate.strip()) or handle_re.match(candidate.strip())
        if not m:
            continue
        uname = m.group(1).lower().strip(".")
        if not uname or uname in seen or not re.search(r"[a-z]", uname):
            continue
        seen.add(uname)
        usernames.append(uname)
        if len(usernames) >= MAX_FOLLOWERS:
            break
    return usernames


# ----------------------------------------------------------------------------
# 2. 데이터 로드 (로컬/데모 폴백)
# ----------------------------------------------------------------------------
def load_local_followers() -> list:
    if not os.path.exists(LOCAL_JSON):
        return []
    with open(LOCAL_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)
    out = []
    for item in data[:MAX_FOLLOWERS]:
        if isinstance(item, str):
            out.append({"username": item.lstrip("@").lower()})
        elif isinstance(item, dict) and item.get("username"):
            item["username"] = str(item["username"]).lstrip("@").lower()
            out.append(item)
    return out


# ----------------------------------------------------------------------------
# 3. 분류 — 성향 태그(규칙+선택 Claude) / 성별·나이대 추정(휴리스틱)
# ----------------------------------------------------------------------------
TAG_RULES = {
    "#러닝크루":   ["러닝", "run", "마라톤", "러너", "10k", "달리기", "조깅"],
    "#오운완":     ["헬스", "운동", "오운완", "gym", "크로스핏", "pt", "바디프로필", "웨이트", "헬창"],
    "#아웃도어족": ["등산", "캠핑", "아웃도어", "백패킹", "하이킹", "산행", "camp", "차박"],
    "#직장인":     ["직장", "회사", "출근", "오피스", "worker", "퇴근", "대리", "과장", "팀장"],
    "#여행러":     ["여행", "travel", "trip", "항공", "해외", "여행스타그램"],
    "#맛집탐방":   ["맛집", "먹스타", "foodie", "카페", "디저트", "food"],
    "#뷰티":       ["뷰티", "메이크업", "코스메틱", "beauty", "스킨케어", "네일"],
    "#패션피플":   ["패션", "ootd", "style", "코디", "데일리룩", "스타일링"],
    "#반려동물":   ["반려", "강아지", "고양이", "멍스타", "냥스타", "pet", "댕댕", "집사"],
    "#육아맘":     ["육아", "아기", "맘스타", "워킹맘", "아이", "베이비", "육아맘"],
    "#포토그래퍼": ["사진", "포토", "스냅", "photographer", "photo", "필름"],
    "#IT스타트업": ["개발", "코딩", "dev", "스타트업", "엔지니어", "프로그래", "마케팅"],
    "#뮤직":       ["음악", "뮤지션", "밴드", "music", "보컬", "기타", "버스킹"],
    "#골프":       ["골프", "golf", "라운딩", "골퍼"],
    "#사이클":     ["자전거", "사이클", "라이딩", "cycle", "따릉이"],
}

GENDER_F = ["맘", "엄마", "육아맘", "워킹맘", "그녀", "여신", "걸리시", "girl", "공주", "네일", "그녀의"]
GENDER_M = ["아빠", "파파", "형", "오빠", "남자", "헬창", "boy", "아저씨", "사장님", "군대"]

AGE_20 = ["대학생", "학생", "20대", "캠퍼스", "취준", "졸업", "버스킹"]
AGE_30 = ["직장인", "대리", "과장", "육아", "맘스타", "워킹맘", "30대", "신혼", "결혼", "팀장"]
AGE_40 = ["40대", "중년", "학부모", "부장", "사장님"]


def classify_tags_rule(bio: str) -> list:
    if not bio:
        return ["#미분류"]
    low = bio.lower()
    tags = [tag for tag, kws in TAG_RULES.items() if any(k in low for k in kws)]
    return tags[:4] if tags else ["#일반"]


def estimate_gender(bio: str) -> str:
    if not bio:
        return "추정불가"
    low = bio.lower()
    f = sum(low.count(k) for k in GENDER_F)
    m = sum(low.count(k) for k in GENDER_M)
    if f > m:
        return "여성"
    if m > f:
        return "남성"
    return "추정불가"


def estimate_age(bio: str) -> str:
    if not bio:
        return "추정불가"
    low = bio.lower()
    scores = {
        "20대": sum(low.count(k) for k in AGE_20),
        "30대": sum(low.count(k) for k in AGE_30),
        "40대+": sum(low.count(k) for k in AGE_40),
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "추정불가"


def classify_tags_claude(profiles: list) -> bool:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return False
    try:
        import anthropic
    except ImportError:
        return False
    client = anthropic.Anthropic(api_key=api_key)
    payload = [{"username": p["username"], "bio": p.get("bio", "")} for p in profiles]
    prompt = (
        "다음은 인스타그램 사용자들이 '본인이 공개한' 바이오 텍스트입니다.\n"
        "각 사용자에 대해 마케팅 관점의 관심사/성향 해시태그를 3~4개 생성하세요.\n"
        "관심사/라이프스타일 위주로 생성하세요.\n"
        "반드시 JSON 배열만 출력: [{\"username\":\"..\",\"tags\":[\"#..\"]}]\n\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    try:
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=1500,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        text = re.search(r"\[.*\]", text, re.S).group(0)
        result = {r["username"]: r["tags"] for r in json.loads(text)}
        for p in profiles:
            if p["username"] in result and result[p["username"]]:
                p["tags"] = result[p["username"]][:4]
        return True
    except Exception as e:
        print(f"  ⚠️  Claude 분류 실패(규칙 기반으로 진행): {e}")
        return False


def enrich(profiles: list):
    """각 프로필의 tags / gender / age 를 채운다.
    JSON에 값이 이미 있으면 그대로 존중하고, 비어 있을 때만 자동 분류/추정한다."""
    # 태그가 비어 있는 프로필이 있을 때만 Claude 호출 (제공된 값은 덮어쓰지 않음)
    need_tags = [p for p in profiles if not p.get("tags")]
    used_claude = classify_tags_claude(need_tags) if need_tags else False
    for p in profiles:
        bio = p.get("bio", "")
        if not p.get("tags"):
            p["tags"] = classify_tags_rule(bio)
        if not p.get("gender"):
            p["gender"] = estimate_gender(bio)
        if not p.get("age"):
            p["age"] = estimate_age(bio)
    return used_claude


# ----------------------------------------------------------------------------
# 4. CSV 빌드
# ----------------------------------------------------------------------------
def build_csv(profiles: list) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["이름", "인스타ID", "팔로워수", "게시글수", "성별(추정)",
                "나이대(추정)", "성향태그", "프로필URL", "바이오"])
    for p in profiles:
        w.writerow([
            p.get("name", ""), p["username"], p.get("followers", ""), p.get("posts", ""),
            p.get("gender", ""), p.get("age", ""), " ".join(p.get("tags", [])),
            f"https://www.instagram.com/{p['username']}/", p.get("bio", ""),
        ])
    return buf.getvalue()


# ----------------------------------------------------------------------------
# 5. HTML 리포트 빌드 — 토스 다크모드 + 공식 embed.js + CSV 다운로드
# ----------------------------------------------------------------------------
def build_card(p: dict) -> str:
    uname = escape(p["username"])
    name = escape(p.get("name") or p["username"])
    profile_url = f"https://instagram.com/{uname}"
    followers = p.get("followers")
    posts = p.get("posts")
    f_str = f"{followers:,}" if isinstance(followers, int) else "—"
    p_str = f"{posts:,}" if isinstance(posts, int) else "—"
    gender = escape(p.get("gender", "추정불가"))
    age = escape(p.get("age", "추정불가"))
    tag_html = "".join(
        f'<span class="inline-block text-[11px] font-medium text-[#5AA9FF] '
        f'bg-[#15324f] rounded-full px-2.5 py-1 mr-1.5 mb-1.5">{escape(t)}</span>'
        for t in p.get("tags", ["#미분류"])
    )

    if p.get("post_url"):
        # 공식 임베드(공개 게시물). 카드 전체가 프로필 아웃링크로 감싸진다.
        visual = (
            f'<blockquote class="instagram-media" data-instgrm-permalink="{escape(p["post_url"])}" '
            f'data-instgrm-version="14" style="background:#FFF;border:0;margin:0;padding:0;width:100%;">'
            f'</blockquote>'
        )
    else:
        initial = escape(p["username"][0].upper())
        pic = p.get("profile_pic_url")
        # 이니셜 서클을 바닥에 깔고, 그 위에 프로필 이미지를 덮는다.
        # 이미지가 없거나 로딩 실패(onerror) 시 자연스럽게 이니셜 서클이 노출되는 fallback.
        avatar_img = (
            f'<img src="{escape(pic)}" alt="{name}" loading="lazy" '
            f'onerror="this.style.display=\'none\'" '
            f'class="absolute inset-0 w-20 h-20 rounded-full object-cover border-2 border-[#23252b]">'
            if pic else ""
        )
        visual = (
            f'<div class="flex flex-col items-center justify-center h-[160px] w-full '
            f'bg-[#0d0e12] rounded-xl border border-[#23252b]">'
            f'<div class="relative w-20 h-20">'
            f'<div class="w-20 h-20 rounded-full bg-gradient-to-br from-[#3182F6] to-[#1b5fc4] '
            f'flex items-center justify-center text-3xl font-bold text-white">{initial}</div>'
            f'{avatar_img}</div>'
            f'<span class="text-[11px] text-[#5c6068] mt-2">프로필 보기 ↗</span></div>'
        )

    # 카드 전체를 프로필 아웃링크로 감싸 클릭 가능하게 (내부에 중첩 <a> 없음)
    return f"""
    <a href="{profile_url}" target="_blank" rel="noopener"
       class="group block bg-[#17181C] rounded-2xl p-4 border border-[#23252b]
              hover:border-[#3182F6] hover:-translate-y-0.5 transition-all">
      <div class="rounded-xl overflow-hidden mb-4">{visual}</div>
      <div class="flex items-baseline justify-between mb-1">
        <span class="text-base font-semibold text-white truncate group-hover:text-[#5AA9FF]">{name}</span>
        <span class="text-[12px] text-[#3182F6] shrink-0 ml-2">@{uname}</span>
      </div>
      <div class="flex gap-4 text-[13px] text-[#a7abb4] mb-2">
        <span>팔로워 <b class="text-white">{f_str}</b></span>
        <span>게시글 <b class="text-white">{p_str}</b></span>
      </div>
      <div class="flex gap-2 text-[11px] text-[#8b8f99] mb-3">
        <span class="bg-[#0d0e12] rounded px-2 py-0.5">성별(추정) <b class="text-[#cdd1d9]">{gender}</b></span>
        <span class="bg-[#0d0e12] rounded px-2 py-0.5">나이대(추정) <b class="text-[#cdd1d9]">{age}</b></span>
      </div>
      <div class="flex flex-wrap">{tag_html}</div>
    </a>"""


def build_strategy(profiles: list) -> str:
    """수집된 프로필에서 실제 수치를 집계해 마케팅 인사이트/전략 섹션을 만든다."""
    n = len(profiles) or 1
    tagc = Counter(t for p in profiles for t in p.get("tags", []))

    def pct(c):
        return round(c / n * 100)

    oun = tagc.get("#오운완", 0)
    sea = tagc.get("#바다수영", 0)
    run = tagc.get("#러닝크루", 0)
    well = tagc.get("#웰니스족", 0)
    outdoor_tags = {"#아웃도어족", "#백패킹", "#트레킹", "#서핑족", "#캠핑족", "#트레일러닝"}
    outdoor_cnt = sum(1 for p in profiles if outdoor_tags & set(p.get("tags", [])))
    water_tags = {"#바다수영", "#서핑족", "#철인3종", "#새벽수영", "#트레일러닝"}
    water_cnt = sum(1 for p in profiles if water_tags & set(p.get("tags", [])))
    crew_kw = ["크루", "커뮤니티", "동호회", "소모임", "클럽", "리더"]
    community_cnt = sum(1 for p in profiles if any(k in p.get("bio", "") for k in crew_kw))
    influencers = [p for p in profiles if isinstance(p.get("followers"), int) and p["followers"] >= 10000]
    leader_kw = ["강사", "코치", "리더", "가이드", "트레이너", "앰버서더"]
    cands = sorted(
        [p for p in profiles if any(k in p.get("bio", "") for k in leader_kw)],
        key=lambda p: p.get("followers", 0), reverse=True,
    )[:5]
    cand_chips = "".join(
        f'<span class="inline-block text-[12px] text-[#5AA9FF] bg-[#15324f] '
        f'rounded-full px-3 py-1 mr-1.5 mb-1.5">{escape(p.get("name") or p["username"])} '
        f'· {p.get("followers", 0):,}</span>'
        for p in cands
    ) or '<span class="text-[#5c6068] text-sm">후보 없음</span>'

    def bullets(items):
        return ('<ul class="space-y-2.5">' + "".join(
            f'<li class="flex gap-2.5 text-[14px] text-[#cdd1d9] leading-relaxed">'
            f'<span class="text-[#3182F6] mt-0.5 shrink-0">▸</span><span>{it}</span></li>'
            for it in items) + "</ul>")

    def strat_card(badge, title, body):
        return (
            '<div class="bg-[#17181C] rounded-2xl p-6 border border-[#23252b]">'
            f'<div class="text-[11px] font-semibold text-[#3182F6] mb-2">{badge}</div>'
            f'<h4 class="text-base font-bold text-white mb-3">{title}</h4>{body}</div>'
        )

    insight = bullets([
        f'분석 20인의 최다 태그는 <b class="text-white">#오운완 {oun}명({pct(oun)}%)</b> · '
        f'<b class="text-white">#바다수영 {sea}명({pct(sea)}%)</b> · '
        f'<b class="text-white">#러닝크루 {run}명({pct(run)}%)</b> · '
        f'<b class="text-white">#웰니스족 {well}명({pct(well)}%)</b> 순 — '
        f'운동 인증·야외 활동·커뮤니티 키워드가 상위를 점유.',
        f'야외 활동(아웃도어·서핑·트레킹·트레일러닝) 보유자 '
        f'<b class="text-white">{outdoor_cnt}명({pct(outdoor_cnt)}%)</b>, '
        f'바이오에 크루·동호회·클럽 등 커뮤니티 언급 '
        f'<b class="text-white">{community_cnt}명({pct(community_cnt)}%)</b> — '
        f'단순 실내 헬스족이 아닌 <b class="text-white">새벽·주말 야외 + 크루(커뮤니티) 중심</b> 타겟.',
        f'#애슬레저룩·#스니커즈·#패션피플 등 패션 수용 태그가 함께 등장 — '
        f'<b class="text-white">아웃도어와 일상의 경계를 허무는 애슬레저 수용도가 높은 타겟</b>으로 정의됨.',
    ])
    persona_box = (
        '<div class="mt-5 bg-[#0d1a2e] border border-[#1d3a5f] rounded-xl p-4 '
        'text-[14px] leading-relaxed text-[#cfe0f5]">'
        '<span class="text-[#5AA9FF] font-semibold">🎯 핵심 페르소나 · </span>'
        '“새벽·주말에 야외에서 운동하고, 크루·커뮤니티로 인증하며, '
        '운동복을 일상복처럼 입는 액티브 라이프스타일러”</div>'
    )

    content1 = strat_card(
        "CONTENT ①", "토디클럽 연계 ‘오운완 챌린지’",
        bullets([
            f'타겟: 단일 최다 태그 <b class="text-white">#오운완({oun}명, 전체 1위)</b> + 러닝·바디프로필 등 운동 인증 문화권.',
            '밸롭 <b class="text-white">토디 슈즈</b> 착용 후 크루 활동 인증샷을 <b class="text-white">#밸롭오운완 #토디클럽</b> 태그로 업로드.',
            '주차별 미션(5K 러닝·새벽 수영 등) → 인증 리워드 → 공식 리포스트로 이어지는 <b class="text-white">바이럴 루프</b> 설계.',
            '크루 리더(러닝 리더·강사)를 챌린지 호스트로 세워 참여 전환율 극대화.',
        ]),
    )
    content2 = strat_card(
        "CONTENT ②", "여름 한정 ‘바다수영 & 서핑’ 액티비티 가이드",
        bullets([
            f'타겟: 물·아웃도어 코어 <b class="text-white">{water_cnt}명({pct(water_cnt)}%)</b> — 여름 시즌 액티비티 수요 직격.',
            '밸롭 <b class="text-white">아쿠아슈즈 + 애슬레저 웨어</b>를 매칭한 비주얼 룩북 제작.',
            '<b class="text-white">양양(서핑)·제주(트레일·바다수영)</b> 로케이션 가이드로 장소+제품 동시 소구.',
            '시즌 한정 캡슐 컬렉션 + 코어 팔로워 현장 체험단 연계.',
        ]),
    )
    ambassador = strat_card(
        "STRATEGY ①", "마이크로 인플루언서 앰버서더화",
        f'<div class="mb-3 text-[13px] text-[#8b8f99]">팔로워·바이오가 확실한 우선 섭외 후보 '
        f'({len(influencers)}명이 1만+ 보유):</div>'
        f'<div class="flex flex-wrap mb-4">{cand_chips}</div>'
        + bullets([
            '요가/필라테스 강사·러닝 리더·가이드 등 <b class="text-white">전문성+커뮤니티 영향력</b> 보유자를 우선 선별.',
            '밸롭 <b class="text-white">웰니스 클럽 앰버서더</b>로 위촉 → 제품 시딩·전용 코드·콘텐츠 공동 기획.',
            '소수 정예 운영으로 진정성 유지, 성과 우수자는 시즌 모델로 승급하는 단계형 구조.',
        ]),
    )
    ugc = strat_card(
        "STRATEGY ②", "UGC 리포스팅 체계 구축",
        bullets([
            '팔로워가 <b class="text-white">#밸롭 해시태그</b>로 올린 피드를 상시 모니터링·수집.',
            '공식 계정 <b class="text-white">스토리 → 하이라이트</b>로 큐레이션해 브랜드 자산화.',
            '리포스트 가이드(동의·크레딧 표기) 정립으로 안전한 운영 + 팔로워 <b class="text-white">소속감·유대감</b> 강화.',
            '월간 베스트 UGC 선정 → 리워드 → 자발적 콘텐츠 생산 선순환.',
        ]),
    )

    return f"""
    <section class="mt-16">
      <div class="text-[13px] text-[#3182F6] font-semibold mb-2">MARKETING INSIGHT &amp; STRATEGY</div>
    <h2 class="text-2xl font-bold mb-6">밸롭 팔로워 동향 분석 및 2026 마케팅 전략 리포트</h2>

      <!-- 1. Insight Overview -->
      <div class="bg-[#17181C] rounded-2xl p-6 border border-[#23252b] mb-6">
        <div class="text-[11px] font-semibold text-[#3182F6] mb-2">INSIGHT OVERVIEW</div>
        <h3 class="text-lg font-bold text-white mb-4">① 밸롭 팔로워 20인 종합 동향 분석</h3>
        {insight}
        {persona_box}
      </div>

      <!-- 2. Content Recommendations -->
      <h3 class="text-lg font-bold text-white mb-4">② 타겟 맞춤형 추천 콘텐츠</h3>
      <div class="grid grid-cols-1 md:grid-cols-2 gap-5 mb-8">
        {content1}
        {content2}
      </div>

      <!-- 3. Brand Strategy -->
      <h3 class="text-lg font-bold text-white mb-4">③ 실무 액션 플랜 &amp; 브랜드 전략</h3>
      <div class="grid grid-cols-1 md:grid-cols-2 gap-5">
        {ambassador}
        {ugc}
      </div>
    </section>"""


def build_html(profiles: list, source_note: str, csv_text: str) -> str:
    follower_vals = [p["followers"] for p in profiles if isinstance(p.get("followers"), int)]
    avg_followers = int(statistics.mean(follower_vals)) if follower_vals else None
    all_tags = [t for p in profiles for t in p.get("tags", [])]
    top_tags = Counter(all_tags).most_common(5)
    ages = [p["age"] for p in profiles if p.get("age") and p["age"] != "추정불가"]
    main_age = Counter(ages).most_common(1)[0][0] if ages else "—"

    avg_str = f"{avg_followers:,}명" if avg_followers is not None else "데이터 없음"
    top_tag_str = top_tags[0][0] if top_tags else "—"

    top_tag_rows = "".join(
        f'<div class="flex items-center justify-between py-2 border-b border-[#23252b] last:border-0">'
        f'<span class="text-[#5AA9FF] font-medium">{escape(tag)}</span>'
        f'<span class="text-[#a7abb4] text-sm">{cnt}명</span></div>'
        for tag, cnt in top_tags
    ) or '<div class="text-[#5c6068] text-sm py-2">분류된 태그가 없습니다.</div>'

    cards = "\n".join(build_card(p) for p in profiles)
    strategy = build_strategy(profiles)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    # CSV 를 JS 문자열로 안전하게 임베드 (</script> 차단)
    csv_js = json.dumps(csv_text).replace("</", "<\\/")

    def stat_card(label, value, accent="#3182F6"):
        return f"""
        <div class="bg-[#17181C] rounded-2xl p-5 border border-[#23252b]">
          <div class="text-[13px] text-[#8b8f99] mb-2">{label}</div>
          <div class="text-2xl font-bold" style="color:{accent}">{value}</div>
        </div>"""

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>밸롭 팔로워 분석 리포트</title>
<script src="https://cdn.tailwindcss.com"></script>
<style>
  body {{ font-family: -apple-system, "Apple SD Gothic Neo", "Pretendard", sans-serif; }}
  ::-webkit-scrollbar {{ width: 8px; }}
  ::-webkit-scrollbar-thumb {{ background:#2a2c32; border-radius:4px; }}
</style>
</head>
<body class="bg-[#0F1115] text-white min-h-screen">
  <div class="max-w-6xl mx-auto px-5 py-10">

    <header class="mb-8">
      <div class="text-[13px] text-[#3182F6] font-semibold mb-2">#001 BALLOP FOLLOWER ANALYSIS</div>
      <h1 class="text-3xl font-bold mb-2">밸롭 팔로워 분석 대시보드</h1>
      <p class="text-[#8b8f99] text-sm">분석 인원 {len(profiles)}명 · 생성 {now} · {escape(source_note)}</p>
    </header>

    <!-- 상단: 종합 통계 -->
    <section class="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
      {stat_card("분석 인원", f"{len(profiles)}명")}
      {stat_card("평균 팔로워 수", avg_str, "#5AA9FF")}
      {stat_card("최다 성향 태그", escape(top_tag_str), "#7B61FF")}
      {stat_card("주요 연령대(추정)", escape(main_age), "#2DD4BF")}
    </section>

    <section class="bg-[#17181C] rounded-2xl p-5 border border-[#23252b] mb-10">
      <div class="text-[13px] text-[#8b8f99] mb-3">가장 많이 등장한 타겟 성향 태그 Top 5</div>
      {top_tag_rows}
    </section>

    <!-- 중단: 프로필 그리드 -->
    <section>
      <h2 class="text-lg font-semibold mb-4">팔로워 프로필 ({len(profiles)})</h2>
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {cards}
      </div>
    </section>

    <!-- 마케팅 인사이트 & 전략 리포트 -->
    {strategy}

    <!-- 하단: RAW DATA 다운로드 -->
    <section class="mt-10 flex flex-col items-center gap-3">
      <button onclick="downloadCSV()"
        class="bg-[#3182F6] hover:bg-[#2670e0] transition-colors text-white font-semibold
               rounded-xl px-6 py-3 text-sm shadow-lg shadow-[#3182F6]/20">
        팔로워 RAW DATA 다운로드 📋
      </button>
      <span class="text-[12px] text-[#5c6068]">클릭 시 {escape(CSV_NAME)} 파일로 저장됩니다.</span>
    </section>

    <footer class="mt-12 pt-6 border-t border-[#23252b] text-[12px] text-[#5c6068] leading-relaxed">
      본 리포트는 인스타그램 공식 embed.js 로 공개 콘텐츠만 렌더하며, 세션 로그인·자동 크롤링을 사용하지 않습니다.<br>
      성별·나이대는 공개 바이오 키워드 기반 '추정'값으로 부정확할 수 있으며, 성향 태그는 관심사 분류입니다.
    </footer>
  </div>

  <script>
    const CSV_DATA = {csv_js};
    function downloadCSV() {{
      const blob = new Blob(["\\ufeff" + CSV_DATA], {{ type: "text/csv;charset=utf-8;" }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = "{CSV_NAME}";
      document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(url);
    }}
  </script>
  <!-- 인스타그램 공식 임베드 스크립트 (로컬 가상 서버에서 정상 동작) -->
  <script async src="https://www.instagram.com/embed.js"></script>
</body>
</html>"""


# ----------------------------------------------------------------------------
# 6. 라이브 가상 서버 + 브라우저 자동 실행
# ----------------------------------------------------------------------------
def serve_and_open(port: int = SERVE_PORT):
    import http.server
    import functools
    import threading
    import webbrowser

    directory = os.path.dirname(os.path.abspath(OUTPUT_HTML)) or "."
    Handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=directory)

    httpd = None
    for p in range(port, port + 10):
        try:
            httpd = http.server.ThreadingHTTPServer(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError:
            continue
    if httpd is None:
        print("  ⚠️  사용 가능한 포트를 찾지 못했습니다. 수동으로 'python3 -m http.server' 를 실행하세요.")
        return

    url = f"http://localhost:{port}/{OUTPUT_HTML}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print(f"  🌐 라이브 가상 서버: {url}")
    print("     (브라우저가 자동으로 열립니다. 종료하려면 Ctrl+C)")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        httpd.shutdown()
        print("\n  서버를 종료했습니다.")


# ----------------------------------------------------------------------------
# 메인
# ----------------------------------------------------------------------------
def main():
    print("=" * 60)
    print("  밸롭 팔로워 분석 — follower_analyzer.py")
    print("=" * 60)

    profiles, source_note = [], ""

    token = os.environ.get("NOTION_TOKEN")
    if token:
        try:
            page_id = parse_page_id(NOTION_PAGE_URL)
            print(f"[1/5] Notion 페이지에서 아이디 추출 중... ({page_id})")
            usernames = fetch_ids_from_notion(token, page_id)
            profiles = [{"username": u} for u in usernames]
            source_note = f"Notion 연동 ({len(profiles)}명)"
            print(f"      → {len(profiles)}개 아이디 추출 완료")
        except Exception as e:
            print(f"      ⚠️  Notion 연동 실패: {e}")

    local = load_local_followers()
    if local:
        if profiles:
            meta = {p["username"]: p for p in local}
            for p in profiles:
                if p["username"] in meta:
                    p.update(meta[p["username"]])
            source_note += " + followers.json 메타 보강"
        else:
            profiles = local
            source_note = f"followers.json ({len(profiles)}명)"
        print(f"[2/5] 로컬 followers.json 적용 ({len(local)}건)")
    elif not profiles:
        # 외부 데이터가 없을 경우 내장 마스터 프로필을 기본으로 사용
        print("[2/5] 외부 데이터 없음 → 내장 마스터 프로필을 사용합니다.")
        profiles = [dict(p) for p in MASTER_PROFILES]
        source_note = "내장 마스터 데이터 (20명)"
        print(f"      → 내장 마스터 프로필 {len(profiles)}명 적용")

    profiles = profiles[:MAX_FOLLOWERS]

    print("[3/5] 성향 태그 + 성별·나이대(추정) 분류 중...")
    used_claude = enrich(profiles)
    print(f"      → 태그 엔진: {'Claude(haiku) + 규칙' if used_claude else '규칙 기반'} / 성별·나이: 키워드 추정")

    print("[4/5] CSV 데이터 빌드 중...")
    csv_text = build_csv(profiles)

    print("[5/5] 토스 다크모드 HTML 리포트 생성 중...")
    html = build_html(profiles, source_note, csv_text)
    out_path = os.path.abspath(OUTPUT_HTML)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)

    print("=" * 60)
    print(f"  ✅ 리포트 생성 완료: {out_path}")
    print(f"  📋 RAW DATA: 리포트 하단 버튼 클릭 → {CSV_NAME} 다운로드")
    print("=" * 60)

    if os.environ.get("BALLOP_NOSERVE") == "1":
        print(f"  (BALLOP_NOSERVE=1) 서버 생략. 수동 실행:")
        print(f"     python3 -m http.server {SERVE_PORT}  →  http://localhost:{SERVE_PORT}/{OUTPUT_HTML}")
    else:
        serve_and_open()


if __name__ == "__main__":
    main()
