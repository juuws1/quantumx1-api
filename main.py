import os
import json
import time
import base64
import requests
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
from PIL import Image, ImageDraw, ImageFont
import matplotlib.font_manager as fm
from flask import Flask, request, jsonify

# ==========================
# 🔧 기본 설정
# ==========================
APP_KEY = os.getenv("APP_KEY", "")
APP_SECRET = os.getenv("APP_SECRET", "")
TOKEN_FILE = "kis_token.json"

# ==========================
# 💾 토큰 저장/로드
# ==========================
def load_saved_token():
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, "r") as f:
            data = json.load(f)
            if data.get("expires_at") and datetime.now() < datetime.fromisoformat(data["expires_at"]):
                print("♻️ 저장된 토큰 재사용")
                return data["access_token"]
    return None

def save_token(token, expires_in):
    expires_at = datetime.now() + timedelta(seconds=expires_in)
    with open(TOKEN_FILE, "w") as f:
        json.dump({"access_token": token, "expires_at": expires_at.isoformat()}, f)

# ==========================
# 🔐 한국투자증권 토큰 발급
# ==========================
def get_access_token():
    saved = load_saved_token()
    if saved:
        return saved

    url = "https://openapivts.koreainvestment.com:29443/oauth2/tokenP"
    headers = {"content-type": "application/json"}
    body = {
        "grant_type": "client_credentials",
        "appkey": APP_KEY,
        "appsecret": APP_SECRET
    }

    try:
        res = requests.post(url, headers=headers, json=body)
        data = res.json()
        if "access_token" in data:
            print("✅ 토큰 발급 성공")
            save_token(data["access_token"], data.get("expires_in", 86400))
            return data["access_token"]
        else:
            print("❌ 토큰 발급 실패:", data)
            return None
    except Exception as e:
        print("⚠️ 예외 발생:", e)
        return None

# ==========================
# 🔠 폰트 설정
# ==========================
font_path = "NanumGothic.ttf"
if os.path.exists(font_path):
    fm.fontManager.addfont(font_path)
    plt.rc("font", family="NanumGothic")
    print("✅ 나눔고딕 폰트 적용 완료")
else:
    plt.rcParams["font.family"] = "DejaVu Sans"
    print("⚠️ 나눔고딕 폰트 없음 → 기본 폰트 사용")

plt.rcParams['axes.unicode_minus'] = False

# ==========================
# 🌎 종목 코드 변환
# ==========================
def get_stock_code_global(name):
    kor_map = {
        "삼성전자": "005930",
        "한화엔진": "011210",
        "포스코DX": "022100",
        "카카오": "035720",
        "LG에너지솔루션": "373220",
        "셀트리온": "068270",
        "현대차": "005380",
        "기아": "000270"
    }
    name = name.strip().upper()
    if name in ["TSLA", "NVDA", "AAPL", "MSFT", "AMZN", "GOOG"]:
        return name
    return kor_map.get(name, None)

# ==========================
# 🇰🇷 네이버 데이터
# ==========================
def get_korea_stock_data(code):
    try:
        url = f"https://finance.naver.com/item/sise_day.naver?code={code}"
        dfs = pd.read_html(requests.get(url, headers={"User-Agent": "Mozilla/5.0"}).text)
        df = dfs[0].dropna()
        df = df.rename(columns={"날짜":"date", "종가":"close", "전일비":"diff", "거래량":"volume"})
        df["date"] = pd.to_datetime(df["date"])
        df["close"] = df["close"].astype(int)
        df["MA5"] = df["close"].rolling(window=5).mean()
        df["MA20"] = df["close"].rolling(window=20).mean()
        return df
    except Exception as e:
        print("⚠️ 한국 주식 데이터 오류:", e)
        return pd.DataFrame()

# ==========================
# 🇺🇸 미국 주식 데이터
# ==========================
def get_us_stock_data(ticker):
    try:
        end = datetime.now()
        start = end - timedelta(days=30)
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&period1={int(start.timestamp())}&period2={int(end.timestamp())}"
        data = requests.get(url).json()["chart"]["result"][0]
        df = pd.DataFrame({
            "date": [datetime.fromtimestamp(x) for x in data["timestamp"]],
            "close": data["indicators"]["quote"][0]["close"],
            "volume": data["indicators"]["quote"][0]["volume"]
        })
        df["MA5"] = df["close"].rolling(window=5).mean()
        df["MA20"] = df["close"].rolling(window=20).mean()
        return df
    except Exception as e:
        print("⚠️ 미국 주식 데이터 오류:", e)
        return pd.DataFrame()

# ==========================
# 💹 매집 점수 계산
# ==========================
def calculate_accumulation_score(df):
    if df.empty:
        return 0
    try:
        price_change = (df["close"].iloc[-1] - df["close"].iloc[-5]) / df["close"].iloc[-5] * 100
        volume_mean = df["volume"].tail(5).mean()
        ma_gap = ((df["MA5"].iloc[-1] - df["MA20"].iloc[-1]) / df["MA20"].iloc[-1]) * 100
        score = 50 + (price_change * 0.5) + (ma_gap * 0.8)
        if volume_mean > df["volume"].mean():
            score += 10
        return round(max(min(score, 100), 0), 2)
    except Exception as e:
        print("⚠️ 매집 점수 계산 오류:", e)
        return 0

# ==========================
# 🖼️ 리포트 이미지 생성
# ==========================
def quantumx_visual_report(stock_name, df, score, grade, timing):
    if df.empty:
        return None, None
    fig, ax1 = plt.subplots(figsize=(10, 6))
    ax1.plot(df["date"], df["close"], label="종가", linewidth=2)
    ax1.plot(df["date"], df["MA5"], label="5일선", linestyle="--")
    ax1.plot(df["date"], df["MA20"], label="20일선", linestyle="--")
    ax1.set_title(f"{stock_name} 주가 추세", fontsize=14, weight="bold")
    ax1.legend()
    ax1.grid(alpha=0.3)
    plt.tight_layout()

    chart_path = f"{stock_name}_chart.png"
    plt.savefig(chart_path, dpi=300)
    plt.close()

    report_path = f"{stock_name}_report.png"
    report = Image.new("RGB", (900, 1100), (255, 255, 255))
    draw = ImageDraw.Draw(report)
    font_title = ImageFont.load_default()
    draw.text((30, 30), f"QuantumX Report - {stock_name}", fill=(0, 0, 0), font=font_title)
    draw.text((30, 70), f"점수: {score} / 등급: {grade} / 상태: {timing}", fill=(0, 0, 0), font=font_title)
    chart = Image.open(chart_path).resize((800, 500))
    report.paste(chart, (50, 150))
    report.save(report_path)

    with open(report_path, "rb") as img:
        img_base64 = base64.b64encode(img.read()).decode("utf-8")

    return report_path, img_base64

# ==========================
# 🚀 Flask 서버
# ==========================
app = Flask(__name__)
token = get_access_token()

@app.route("/quantumx", methods=["POST"])
def quantumx_endpoint():
    data = request.get_json()
    stock = data.get("stock_name", "삼성전자")
    mode = data.get("mode", "3")

    code = get_stock_code_global(stock)
    if not code:
        return jsonify({"error": "❌ 종목 코드 인식 실패"})

    df = get_korea_stock_data(code) if len(code) == 6 else get_us_stock_data(code)
    score = calculate_accumulation_score(df)
    timing, grade = ("🚀 강매집 (BUY STRONG)", "A+") if score >= 80 else ("🟢 매수 우위 (BUY)", "A")

    result = {
        "종목명": stock,
        "매집점수": score,
        "등급": grade,
        "타이밍": timing
    }

    if mode == "3":
        report_path, img_base64 = quantumx_visual_report(stock, df, score, grade, timing)
        result["리포트파일"] = report_path
        result["리포트이미지(Base64)"] = img_base64

    return jsonify(result)

if __name__ == "__main__":
    print("\n🚀 QuantumX PRO 서버 실행 중... (Render 24/7)")
    port = int(os.environ.get("PORT", 8080))
    print(f"🟢 Flask listening on port {port}")
    app.run(host="0.0.0.0", port=port)
