#!/usr/bin/env python3
"""코코나우(CocoNow) 일본 코스트코 핫딜·꿀팁 Threads 자동 발행 봇 (이미지 1장 + 텍스트).

- 데이터 소스: 레포 루트의 hotdeals_jp.json
- 카드 이미지 생성: Pillow (1080x1080 일본어 카드) -> threads_cards/latest.png
- 공식 Meta Threads API (https://graph.threads.net/v1.0) 사용
  - 본문: media_type=IMAGE (이미지 1장 + 순수 정보성 텍스트, 외부 링크 X)
  - 첫 답글(reply_to_id): 코코나우 일본 앱스토어 링크 부착
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

API_BASE = "https://graph.threads.net/v1.0"
APP_STORE_JP_URL = "https://apps.apple.com/jp/app/id6785926830"
MAX_THREADS_CHARS = 500

REPO_ROOT = Path(__file__).resolve().parents[2]
DEALS_PATH = REPO_ROOT / "hotdeals_jp.json"
STATE_PATH = Path(__file__).resolve().parent / "threads_jp_state.json"
DEFAULT_CARD_PATH = REPO_ROOT / "threads_cards" / "latest.png"

# 컬러 팔레트 (코코나우 톤)
BG_LIGHT = (244, 246, 251)
NAVY = (28, 38, 66)
BLUE = (48, 86, 211)
BLUE_SOFT = (232, 240, 254)
RED = (224, 52, 48)
RED_SOFT = (254, 234, 233)
AMBER = (217, 130, 15)
AMBER_SOFT = (255, 245, 220)
GRAY = (115, 124, 142)
LINE = (224, 229, 239)
WHITE = (255, 255, 255)

# 일본어 폰트 후보 (Ubuntu GitHub Actions -> macOS 로컬 순)
FONT_CANDIDATES_BOLD = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansJP-Bold.ttf",
    "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
]
FONT_CANDIDATES_REG = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansJP-Regular.ttf",
    "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
]

# 일본 코스트코 실전 꿀팁 풀 (카드용 구조화 + 스레드 본문)
COSTCO_JP_TIPS: list[dict] = [
    {
        "id": "price_ending_77",
        "badge": "値札の裏ワザ",
        "headline": "コストコ値札の末尾\nチェックしてますか？",
        "points": [
            "末尾「77」「97」→ 在庫処分・値下げサイン",
            "右上に「＋」→ 次回入荷未定（売り切り）",
            "右上に「＊」→ 終売予定のマーク",
        ],
        "footer_note": "お気に入り商品に「＋」「77」があったら買い時！",
        "text": (
            "【コストコ値札の裏ワザ🏷️】\n"
            "値札の末尾、チェックしてますか？\n\n"
            "・末尾「77」や「97」→ 在庫処分・値下げサイン\n"
            "・右上に「＋」マーク → 次回入荷未定（売り切り）\n"
            "・右上に「＊」マーク → 終売予定\n\n"
            "お気に入り商品に「＋」や「77」がついていたら、"
            "見つけた時が買い時です🛒\n\n"
            "#コストコ #コストコお得情報 #コストコ購入品"
        ),
    },
    {
        "id": "best_time_to_visit",
        "badge": "混雑回避テク",
        "headline": "コストコが空いてる\n狙い目の時間帯は？",
        "points": [
            "平日の開店直後〜11時頃は比較的スムーズ",
            "平日の夕方17時以降も穴場の時間帯",
            "土日は開店前の早め到着 or 閉店1〜2時間前",
        ],
        "footer_note": "出発前の混雑チェックで駐車場待ちを短縮！",
        "text": (
            "【コストコが空いてる狙い目時間⏰】\n"
            "土日の昼間は駐車場待ちだけで30分以上かかることも…\n\n"
            "比較的すいている時間帯👇\n"
            "・平日の開店直後〜11時頃\n"
            "・平日の夕方17時以降\n"
            "・土日なら開店前の早め到着 or 閉店1〜2時間前\n\n"
            "出発前に混雑予測を見ておくと、買い物がぐっとラクになります🙌\n\n"
            "#コストコ #コストコ混雑 #コストコライフ"
        ),
    },
    {
        "id": "bread_freeze_tip",
        "badge": "保存テクニック",
        "headline": "コストコパンを美味しく\n冷凍保存するコツ",
        "points": [
            "買った当日に1個ずつラップでぴったり包む",
            "ジップロックに入れて空気をしっかり抜く",
            "食べる時はレンジ20秒 → トースター1〜2分",
        ],
        "footer_note": "焼きたてみたいにサクふわ食感が復活します！",
        "text": (
            "【コストコパンの冷凍保存テク🥖】\n"
            "ディナーロールやクロワッサン、食べきれない分は"
            "買った当日に冷凍するのがいちばん美味しいです✨\n\n"
            "① 1個ずつラップでぴったり包む\n"
            "② ジップロックに入れて空気を抜く\n"
            "③ 食べる時はレンジ20秒→トースター1〜2分\n\n"
            "焼きたてみたいにサクふわ復活します😋\n\n"
            "#コストコ #コストコ購入品 #コストコパン"
        ),
    },
    {
        "id": "gas_station_tip",
        "badge": "節約ワザ",
        "headline": "コストコのガスステーション\n活用ポイント3選",
        "points": [
            "周辺より1Lあたり10〜15円ほど安いことも",
            "ホースが長いので給油口が逆側でもそのままOK",
            "買い物の「前」に入れると帰り道がスムーズ",
        ],
        "footer_note": "会員証＋Mastercard（またはプリペイド）を用意！",
        "text": (
            "【コストコのガソリンスタンド活用術⛽】\n"
            "コストコのガスステーション、周辺より1Lあたり10〜15円ほど安いことも多いですよね。\n\n"
            "💡プチTips\n"
            "・給油ホースが長いので、給油口が逆側でもそのまま給油OK\n"
            "・買い物の「前」に入れると帰り道がスムーズ\n"
            "・支払いはコストコ会員証＋Mastercard（またはプリペイド）\n\n"
            "これだけで年会費の元を取ってる人も多いです🚗\n\n"
            "#コストコ #節約術 #コストコお得情報"
        ),
    },
    {
        "id": "executive_breakeven",
        "badge": "会員ガイド",
        "headline": "エグゼクティブ会員\n損益分岐点はいくら？",
        "points": [
            "通常会員との年会費差は5,060円（税込）",
            "2%リワード還元で元が取れるのは年25.3万円〜",
            "月約2.1万円以上使うならエグゼクティブがお得",
        ],
        "footer_note": "月2万円未満なら通常会員の方がお得です",
        "text": (
            "【エグゼクティブ会員って本当にお得？💳】\n"
            "通常会員との年会費差は5,060円（税込）。\n"
            "リワード還元率は2%なので…\n\n"
            "👉 年間25万3,000円以上（月約2.1万円）使うならプラスになります！\n\n"
            "逆に月2万円未満なら通常会員の方がお得。\n"
            "迷ったら自分の年間コストコ予算で計算してみてください📊\n\n"
            "#コストコ #節約 #コストコ会員"
        ),
    },
    {
        "id": "rotisserie_chicken",
        "badge": "アレンジ術",
        "headline": "ロティサリーチキンを\n最後まで使い切る方法",
        "points": [
            "1日目：そのまま＆サラダのトッピングに",
            "2日目：ほぐしてサンドイッチ・グラタン・カレーへ",
            "残った骨：生姜＋長ネギで煮込んで絶品スープに",
        ],
        "footer_note": "骨まで使い切るとコスパ最強です！",
        "text": (
            "【ロティサリーチキンを最後まで楽しむ方法🍗】\n"
            "定番の丸鶏、1回で食べきれなくても大丈夫！\n\n"
            "・1日目：そのまま＆サラダに\n"
            "・2日目：ほぐしてチキンサンド・グラタン・カレーに\n"
            "・残った骨：水＋生姜＋長ネギで煮込むと絶品鶏ガラスープに🍲\n\n"
            "骨まで使い切るとコスパ最強です✨\n\n"
            "#コストコ #コストコ購入品 #時短レシピ"
        ),
    },
    {
        "id": "shopping_list_prep",
        "badge": "節約ルール",
        "headline": "コストコで買いすぎを\n防ぐ3つのコツ",
        "points": [
            "空腹で行かない（先に軽食 or フードコート）",
            "出発前に冷蔵庫・冷凍庫の空きスペース確認",
            "事前に今週の割引商品だけチェックしてメモ",
        ],
        "footer_note": "この3つだけで衝動買いがグッと減ります",
        "text": (
            "【コストコで買いすぎを防ぐ3つのコツ📝】\n"
            "気づいたらカートが3万円超え…あるあるですよね😂\n\n"
            "① 空腹で行かない（行く前に軽く食べるor先にフードコート）\n"
            "② 冷蔵庫・冷凍庫のスペースを出発前に確認\n"
            "③ 事前に今週の割引商品だけチェックしてメモ\n\n"
            "この3つだけで衝動買いがかなり減ります🛒\n\n"
            "#コストコ #節約術 #まとめ買い"
        ),
    },
    {
        "id": "meat_freeze_tip",
        "badge": "保存テクニック",
        "headline": "大容量お肉の上手な\n小分け冷凍ワザ",
        "points": [
            "1回分ずつ薄く平らにしてラップ＆保存袋へ",
            "金属トレイの上で急速冷凍すると鮮度キープ",
            "袋に日付とグラム数をメモしておくと便利",
        ],
        "footer_note": "薄く凍らせると解凍が速くドリップも減少！",
        "text": (
            "【大容量お肉の上手な小分けワザ🥩】\n"
            "プルコギやさくらどり、小分け冷凍する時のひと工夫👇\n\n"
            "・1回分ずつ薄く平らにしてラップ＆保存袋へ\n"
            "・金属トレイ（またはアルミホイル）の上で急速冷凍\n"
            "・袋に日付とグラム数をメモ\n\n"
            "薄くしておくと解凍が速く、ドリップも出にくくなります✨\n\n"
            "#コストコ #コストコ購入品 #作り置き"
        ),
    },
    {
        "id": "return_policy_tip",
        "badge": "お買い物知識",
        "headline": "知っておきたい\nコストコの返品保証",
        "points": [
            "食品も半分以上残っていれば満足保証で相談OK",
            "レシートなしでも会員証の購入履歴から照会可能",
            "家電など一部商品は90日以内のルールあり",
        ],
        "footer_note": "初めての大容量商品も安心して試しやすい！",
        "text": (
            "【知っておきたいコストコの返品保証🔄】\n"
            "コストコは会員の満足保証がとても手厚いです。\n\n"
            "・食品でも「口に合わなかった」場合、半分以上残っていれば返品相談OK\n"
            "・レシートがなくても会員証の購入履歴から照会可能\n"
            "・家電など一部商品は90日以内のルールあり\n\n"
            "初挑戦の大容量商品も安心して試しやすいのが嬉しいですね🙌\n\n"
            "#コストコ #コストコお得情報 #買い物メモ"
        ),
    },
    {
        "id": "food_court_tip",
        "badge": "フードコート",
        "headline": "コストコフードコート\nスマートな活用法",
        "points": [
            "ホールピザは買い物前に注文・受取時間を確認",
            "ドリンク付きホットドッグは定番のコスパ最強",
            "保冷バッグに氷や保冷剤を多めに入れておくと安心",
        ],
        "footer_note": "みなさんの推しメニューは何ですか？",
        "text": (
            "【コストコのフードコート活用法🌭】\n"
            "買い物後のフードコート、レジが長蛇の列になりがちですよね。\n\n"
            "・ホールピザは買い物前に注文・受取時間を確認しておくとスムーズ\n"
            "・ドリンク付きホットドッグは定番のコスパ最強メニュー\n"
            "・保冷バッグに氷や保冷剤を多めに入れておくと帰りも安心🧊\n\n"
            "みなさんのフードコート推しメニューは何ですか？\n\n"
            "#コストコ #コストコフードコート #コストコライフ"
        ),
    },
]

REPLY_TEMPLATES = [
    (
        "今週のセール一覧＆全国37倉庫店のリアルタイム混雑予測は、"
        f"無料アプリ「ココナウ」でまとめてチェックできます👇\n{APP_STORE_JP_URL}"
    ),
    (
        "店頭・オンラインの特価情報と、時間帯別のコストコ混雑予測は"
        f"無料アプリ「ココナウ」で毎日更新中です👇\n{APP_STORE_JP_URL}"
    ),
]

PREFERRED_CATEGORIES = {"食品", "生活用品", "健康・美容", "幼児・子供", "ペット"}


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = FONT_CANDIDATES_BOLD if bold else FONT_CANDIDATES_REG
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def wrap_jp(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for ch in text.strip():
        if ch == "\n":
            lines.append(cur)
            cur = ""
            if len(lines) >= max_lines:
                return lines[:max_lines]
            continue
        if draw.textlength(cur + ch, font=font) > max_w:
            lines.append(cur)
            cur = ch
            if len(lines) >= max_lines:
                break
        else:
            cur += ch
    if len(lines) < max_lines and cur:
        lines.append(cur)
    consumed = sum(len(l) for l in lines)
    raw_len = len(text.strip().replace("\n", ""))
    if consumed < raw_len and lines:
        last = lines[-1]
        while draw.textlength(last + "…", font=font) > max_w and len(last) > 1:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines


def draw_pill(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    bg: tuple[int, int, int],
    fg: tuple[int, int, int],
    padx: int = 20,
    pady: int = 10,
) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    w, h = tw + padx * 2, th + pady * 2
    draw.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=bg)
    draw.text((x + padx - bbox[0], y + pady - bbox[1]), text, font=font, fill=fg)
    return x + w, y + h


def render_hotdeal_card(deals: list[dict], today: dt.date, out_path: Path) -> None:
    W, H = 1080, 1080
    img = Image.new("RGB", (W, H), BG_LIGHT)
    d = ImageDraw.Draw(img)

    # 상단 헤더 영역 (네이비 배경)
    d.rectangle([0, 0, W, 220], fill=NAVY)
    f_badge = load_font(26, bold=True)
    f_h1 = load_font(48, bold=True)
    f_date = load_font(26, bold=False)

    draw_pill(d, 56, 44, "COSTCO JAPAN SALE", f_badge, RED, WHITE, padx=22, pady=8)
    date_txt = f"{today.month}/{today.day} 更新"
    db = d.textbbox((0, 0), date_txt, font=f_date)
    d.text((W - 56 - (db[2] - db[0]), 54), date_txt, font=f_date, fill=(195, 206, 230))
    d.text((56, 118), "今週のコストコ注目セール3選", font=f_h1, fill=WHITE)

    # 상품 카드 3장
    f_num = load_font(28, bold=True)
    f_title = load_font(31, bold=True)
    f_orig = load_font(26, bold=False)
    f_price = load_font(44, bold=True)
    f_meta = load_font(23, bold=True)

    card_x0, card_x1 = 56, W - 56
    card_h = 224
    gap = 22
    start_y = 252

    for i, item in enumerate(deals[:3]):
        y0 = start_y + i * (card_h + gap)
        y1 = y0 + card_h
        d.rounded_rectangle([card_x0, y0, card_x1, y1], radius=24, fill=WHITE, outline=LINE, width=2)

        # 왼쪽 순번 배지
        badge_bg = BLUE if i == 0 else NAVY
        d.rounded_rectangle([card_x0 + 26, y0 + 28, card_x0 + 78, y0 + 80], radius=16, fill=badge_bg)
        nb = d.textbbox((0, 0), str(i + 1), font=f_num)
        d.text(
            (card_x0 + 52 - (nb[2] - nb[0]) / 2 - nb[0], y0 + 54 - (nb[3] - nb[1]) / 2 - nb[1]),
            str(i + 1),
            font=f_num,
            fill=WHITE,
        )

        # 상품명 (최대 2줄)
        title_lines = wrap_jp(d, item["title"], f_title, max_w=(card_x1 - card_x0) - 130, max_lines=2)
        ty = y0 + 26
        for line in title_lines:
            d.text((card_x0 + 98, ty), line, font=f_title, fill=NAVY)
            ty += 42

        # 하단 가격 영역
        price = parse_int(item["price"])
        orig = parse_int(item["originalPrice"])
        rate = (item.get("discountRate") or "").strip()
        end_date = (item.get("endDate") or "").strip()
        badge = (item.get("badgeText") or "").strip()

        py = y1 - 76
        # 정가 (취소선)
        orig_txt = f"¥{orig:,}"
        ob = d.textbbox((0, 0), orig_txt, font=f_orig)
        ox = card_x0 + 98
        d.text((ox, py + 16), orig_txt, font=f_orig, fill=GRAY)
        strike_y = py + 16 + ob[1] + (ob[3] - ob[1]) // 2
        d.line([(ox - 2, strike_y), (ox + (ob[2] - ob[0]) + 4, strike_y)], fill=GRAY, width=3)

        # 화살표 + 할인가
        ax = ox + (ob[2] - ob[0]) + 16
        d.text((ax, py + 14), "→", font=f_orig, fill=GRAY)
        px = ax + 34
        price_txt = f"¥{price:,}"
        d.text((px, py), price_txt, font=f_price, fill=RED)

        # 우측 할인율 + 마감/구분 필
        pb = d.textbbox((0, 0), price_txt, font=f_price)
        rx = card_x1 - 28
        if badge:
            bb = d.textbbox((0, 0), badge, font=f_meta)
            bw = (bb[2] - bb[0]) + 28
            rx -= bw
            b_bg = BLUE_SOFT if badge == "店頭" else AMBER_SOFT
            b_fg = BLUE if badge == "店頭" else AMBER
            draw_pill(d, rx, py + 8, badge, f_meta, b_bg, b_fg, padx=14, pady=8)
            rx -= 12

        if end_date:
            et = f"{end_date}まで"
            eb = d.textbbox((0, 0), et, font=f_meta)
            ew = (eb[2] - eb[0]) + 28
            rx -= ew
            draw_pill(d, rx, py + 8, et, f_meta, BG_LIGHT, GRAY, padx=14, pady=8)
            rx -= 12

        if rate:
            rt = f"{rate} OFF"
            rb = d.textbbox((0, 0), rt, font=f_meta)
            rw = (rb[2] - rb[0]) + 30
            rx = max(rx - rw, px + (pb[2] - pb[0]) + 16)
            draw_pill(d, rx, py + 8, rt, f_meta, RED_SOFT, RED, padx=15, pady=8)

    # 하단 브랜드 푸터
    f_foot = load_font(24, bold=True)
    foot_txt = "コストコ混雑予測＆特価情報アプリ「ココナウ」"
    fb = d.textbbox((0, 0), foot_txt, font=f_foot)
    d.text(((W - (fb[2] - fb[0])) / 2, H - 64), foot_txt, font=f_foot, fill=GRAY)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True)


def render_tip_card(tip: dict, out_path: Path) -> None:
    W, H = 1080, 1080
    img = Image.new("RGB", (W, H), BG_LIGHT)
    d = ImageDraw.Draw(img)

    # 상단 블루 배너
    d.rectangle([0, 0, W, 310], fill=NAVY)
    f_badge = load_font(26, bold=True)
    f_h1 = load_font(54, bold=True)

    draw_pill(d, 64, 52, f"COSTCO TIPS｜{tip['badge']}", f_badge, BLUE, WHITE, padx=24, pady=10)
    hy = 132
    for line in tip["headline"].split("\n"):
        d.text((64, hy), line, font=f_h1, fill=WHITE)
        hy += 72

    # 포인트 카드 3개
    f_num = load_font(30, bold=True)
    f_pt = load_font(33, bold=True)
    card_x0, card_x1 = 64, W - 64
    y = 352
    for i, pt in enumerate(tip["points"][:3]):
        card_h = 152
        d.rounded_rectangle([card_x0, y, card_x1, y + card_h], radius=24, fill=WHITE, outline=LINE, width=2)
        d.rounded_rectangle([card_x0 + 28, y + 46, card_x0 + 88, y + 106], radius=18, fill=BLUE_SOFT)
        nt = f"0{i + 1}"
        nb = d.textbbox((0, 0), nt, font=f_num)
        d.text(
            (card_x0 + 58 - (nb[2] - nb[0]) / 2 - nb[0], y + 76 - (nb[3] - nb[1]) / 2 - nb[1]),
            nt,
            font=f_num,
            fill=BLUE,
        )
        lines = wrap_jp(d, pt, f_pt, max_w=(card_x1 - card_x0) - 145, max_lines=2)
        total_h = len(lines) * 46
        ty = y + (card_h - total_h) // 2
        for line in lines:
            d.text((card_x0 + 112, ty), line, font=f_pt, fill=NAVY)
            ty += 46
        y += card_h + 24

    # 하단 요약 배너 + 브랜드
    f_note = load_font(28, bold=True)
    d.rounded_rectangle([64, y + 8, W - 64, y + 84], radius=20, fill=AMBER_SOFT)
    note = tip["footer_note"]
    nb = d.textbbox((0, 0), note, font=f_note)
    d.text(((W - (nb[2] - nb[0])) / 2, y + 30), note, font=f_note, fill=AMBER)

    f_foot = load_font(24, bold=True)
    foot_txt = "コストコ混雑予測＆特価情報アプリ「ココナウ」"
    fb = d.textbbox((0, 0), foot_txt, font=f_foot)
    d.text(((W - (fb[2] - fb[0])) / 2, H - 56), foot_txt, font=f_foot, fill=GRAY)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True)


def jst_today() -> dt.date:
    jst = dt.timezone(dt.timedelta(hours=9))
    return dt.datetime.now(jst).date()


def parse_int(val: str) -> int:
    digits = re.sub(r"[^\d]", "", str(val or ""))
    return int(digits) if digits else 0


def parse_end_date(end_str: str, today: dt.date) -> dt.date | None:
    m = re.match(r"^\s*(\d{1,2})/(\d{1,2})\s*$", str(end_str or ""))
    if not m:
        return None
    month, day = int(m.group(1)), int(m.group(2))
    year = today.year
    if today.month >= 11 and month <= 2:
        year += 1
    elif today.month <= 2 and month >= 11:
        year -= 1
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"posted_barcodes": [], "posted_tips": [], "post_count": 0}


def save_state(state: dict) -> None:
    state["posted_barcodes"] = state.get("posted_barcodes", [])[-60:]
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def shorten_title(title: str, max_len: int = 32) -> str:
    t = re.sub(r"\s+", " ", title).strip()
    if len(t) <= max_len:
        return t
    return t[: max_len - 1].rstrip() + "…"


def pick_hotdeals(deals: list[dict], recent_barcodes: set[str], today: dt.date, count: int = 3) -> list[dict]:
    candidates = []
    for item in deals:
        barcode = str(item.get("barcode") or "").strip()
        price = parse_int(item.get("price", ""))
        orig = parse_int(item.get("originalPrice", ""))
        rate = parse_int(item.get("discountRate", ""))
        title = (item.get("title") or "").strip()
        if not barcode or not title or price <= 0 or orig <= price or rate < 15:
            continue

        end_dt = parse_end_date(item.get("endDate", ""), today)
        if end_dt is not None and end_dt < today:
            continue

        price_bonus = 20 if 800 <= price <= 15000 else (5 if price <= 30000 else -15)
        cat_bonus = 25 if item.get("category") in PREFERRED_CATEGORIES else 0
        best_bonus = 30 if item.get("bestPrice") else (15 if item.get("goodPrice") else 0)
        store_bonus = 10 if item.get("badgeText") == "店頭" else 0
        fresh_bonus = 0 if barcode in recent_barcodes else 40

        score = rate + price_bonus + cat_bonus + best_bonus + store_bonus + fresh_bonus
        candidates.append((score, item))

    candidates.sort(key=lambda x: x[0], reverse=True)

    picked: list[dict] = []
    cat_counts: dict[str, int] = {}
    for _, item in candidates:
        cat = item.get("category") or "その他"
        if cat_counts.get(cat, 0) >= 2:
            continue
        picked.append(item)
        cat_counts[cat] = cat_counts.get(cat, 0) + 1
        if len(picked) >= count:
            break
    return picked


def build_hotdeal_post(deals: list[dict], state: dict, today: dt.date) -> tuple[str, list[dict]]:
    recent = set(state.get("posted_barcodes", []))
    picked = pick_hotdeals(deals, recent, today, count=3)
    if not picked:
        raise RuntimeError("No eligible active hot deals found in hotdeals_jp.json")

    headers = [
        "【今週のコストコ注目セール3選🛒】",
        "【コストコ割引チェック🔥 今週のお得3選】",
        "【買い出し前にチェック🛒 コストコ特価3選】",
    ]
    closings = [
        "気になる商品はありましたか？🙌",
        "今週の買い出しメモにぜひ📝",
        "狙ってた商品が入ってたらラッキーです✨",
    ]
    idx = state.get("post_count", 0)
    nums = ["①", "②", "③"]
    lines = [headers[idx % len(headers)], ""]

    for i, item in enumerate(picked):
        price = parse_int(item["price"])
        orig = parse_int(item["originalPrice"])
        rate = item.get("discountRate", "")
        end_date = (item.get("endDate") or "").strip()
        badge = (item.get("badgeText") or "").strip()
        title = shorten_title(item["title"], max_len=32)

        meta_parts = [p for p in [f"{rate}OFF" if rate else "", f"{end_date}まで" if end_date else "", badge] if p]
        lines.append(f"{nums[i]} {title}")
        lines.append(f"¥{orig:,} → ¥{price:,}（{'｜'.join(meta_parts)}）")
        lines.append("")

    lines.append(closings[idx % len(closings)])
    lines.append("#コストコ #コストコ割引 #コストコ購入品")

    text = "\n".join(lines).strip()
    if len(text) > MAX_THREADS_CHARS:
        text = text[: MAX_THREADS_CHARS - 1] + "…"
    return text, picked


def pick_tip(state: dict) -> dict:
    posted = set(state.get("posted_tips", []))
    remaining = [t for t in COSTCO_JP_TIPS if t["id"] not in posted]
    if not remaining:
        state["posted_tips"] = []
        remaining = COSTCO_JP_TIPS
    return remaining[0]


def api_request(method: str, path: str, params: dict[str, str]) -> dict:
    url = f"{API_BASE}{path}"
    encoded = urllib.parse.urlencode(params)
    if method == "GET":
        req = urllib.request.Request(f"{url}?{encoded}", method="GET")
    else:
        req = urllib.request.Request(
            url,
            data=encoded.encode("utf-8"),
            method=method,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Threads API {method} {path} failed ({e.code}): {body}") from e


def resolve_user_id(token: str, user_id: str | None) -> str:
    if user_id:
        return user_id.strip()
    res = api_request("GET", "/me", {"fields": "id,username", "access_token": token})
    uid = res.get("id")
    if not uid:
        raise RuntimeError(f"Could not resolve Threads user ID from /me: {res}")
    print(f"Resolved Threads user: @{res.get('username', '?')} (id={uid})")
    return str(uid)


def wait_container_ready(token: str, creation_id: str, timeout_sec: int = 45) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        res = api_request("GET", f"/{creation_id}", {"fields": "status,error_message", "access_token": token})
        status = res.get("status")
        if status == "FINISHED":
            return
        if status == "ERROR":
            raise RuntimeError(f"Threads media container error: {res}")
        time.sleep(3)
    raise RuntimeError(f"Timed out waiting for container {creation_id} to finish")


def publish_thread(
    token: str,
    user_id: str,
    text: str,
    image_url: str | None = None,
    reply_to_id: str | None = None,
) -> str:
    params: dict[str, str] = {
        "media_type": "IMAGE" if image_url else "TEXT",
        "text": text,
        "access_token": token,
    }
    if image_url:
        params["image_url"] = image_url
    if reply_to_id:
        params["reply_to_id"] = reply_to_id

    created = api_request("POST", f"/{user_id}/threads", params)
    creation_id = created.get("id")
    if not creation_id:
        raise RuntimeError(f"Container creation returned no id: {created}")

    if image_url:
        wait_container_ready(token, str(creation_id))
    else:
        time.sleep(3)

    published = api_request(
        "POST",
        f"/{user_id}/threads_publish",
        {"creation_id": str(creation_id), "access_token": token},
    )
    post_id = published.get("id")
    if not post_id:
        raise RuntimeError(f"Publish returned no id: {published}")
    return str(post_id)


def choose_mode(mode_arg: str, today: dt.date) -> str:
    if mode_arg in ("hotdeal", "tip"):
        return mode_arg
    return "tip" if today.weekday() == 6 else "hotdeal"


def cmd_generate(args: argparse.Namespace) -> None:
    today = jst_today()
    mode = choose_mode(args.mode, today)
    state = load_state()
    card_path = Path(args.card_out)

    if mode == "hotdeal":
        if not DEALS_PATH.exists():
            sys.exit(f"Deals file not found: {DEALS_PATH}")
        data = json.loads(DEALS_PATH.read_text(encoding="utf-8"))
        post_text, picked = build_hotdeal_post(data.get("deals", []), state, today)
        render_hotdeal_card(picked, today, card_path)
        new_barcodes = [str(x["barcode"]) for x in picked]
        new_tip_id = None
    else:
        tip = pick_tip(state)
        post_text = tip["text"]
        render_tip_card(tip, card_path)
        new_barcodes = []
        new_tip_id = tip["id"]

    reply_text = REPLY_TEMPLATES[state.get("post_count", 0) % len(REPLY_TEMPLATES)]
    payload = {
        "mode": mode,
        "date": str(today),
        "post_text": post_text,
        "reply_text": reply_text,
        "card_path": str(card_path),
        "new_barcodes": new_barcodes,
        "new_tip_id": new_tip_id,
    }
    if args.payload_out:
        Path(args.payload_out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"=== MODE: {mode} | DATE (JST): {today} | LEN: {len(post_text)}/{MAX_THREADS_CHARS} ===")
    print(f"Card saved: {card_path}")
    print(post_text)
    print("\n--- FIRST REPLY (App Store Link) ---")
    print(reply_text)
    print("=========================================")


def cmd_publish(args: argparse.Namespace) -> None:
    payload = json.loads(Path(args.publish_payload).read_text(encoding="utf-8"))
    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
    if not token:
        sys.exit("Error: THREADS_ACCESS_TOKEN environment variable is required.")
    if not args.image_url:
        sys.exit("Error: --image-url is required for IMAGE publishing.")

    user_id = resolve_user_id(token, os.environ.get("THREADS_USER_ID"))
    print(f"Publishing IMAGE thread with url: {args.image_url}")
    post_id = publish_thread(token, user_id, payload["post_text"], image_url=args.image_url)
    print(f"Published main thread: id={post_id}")

    if not args.no_reply:
        time.sleep(3)
        reply_id = publish_thread(token, user_id, payload["reply_text"], reply_to_id=post_id)
        print(f"Published reply thread: id={reply_id}")

    state = load_state()
    if payload.get("new_barcodes"):
        state.setdefault("posted_barcodes", []).extend(payload["new_barcodes"])
    if payload.get("new_tip_id"):
        state.setdefault("posted_tips", []).append(payload["new_tip_id"])
    state["post_count"] = state.get("post_count", 0) + 1
    state["last_posted_at"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat()
    save_state(state)
    print(f"Updated state: {STATE_PATH}")


def main() -> None:
    parser = argparse.ArgumentParser(description="CocoNow JP Threads auto-poster (1 image + text)")
    parser.add_argument("--mode", choices=["auto", "hotdeal", "tip"], default="auto")
    parser.add_argument("--card-out", default=str(DEFAULT_CARD_PATH), help="Output PNG path")
    parser.add_argument("--payload-out", default="", help="Write generated JSON payload to path")
    parser.add_argument("--publish-payload", default="", help="Publish a previously generated payload JSON")
    parser.add_argument("--image-url", default="", help="Public HTTPS URL of the card image")
    parser.add_argument("--no-reply", action="store_true", help="Skip App Store link reply")
    args = parser.parse_args()

    if args.publish_payload:
        cmd_publish(args)
    else:
        cmd_generate(args)


if __name__ == "__main__":
    main()
