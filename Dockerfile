FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

# 1. Install Khmer fonts (Noto, Khmer OS, Suwannaphum) & Poppler
RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-noto-core \
    fonts-khmeros \
    poppler-utils \
    curl \
    ca-certificates \
    && mkdir -p /usr/share/fonts/truetype/suwannaphum \
    && curl -fSL "https://githubusercontent.com" -o /usr/share/fonts/truetype/suwannaphum/Suwannaphum-Regular.ttf \
    && curl -fSL "https://githubusercontent.com" -o /usr/share/fonts/truetype/suwannaphum/Suwannaphum-Bold.ttf \
    && fc-cache -fv \
    && rm -rf /var/lib/apt/lists/*

# 2. Install Python dependencies & Playwright Chromium
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium

# 3. Copy project code
COPY . .
RUN mkdir -p /app/data

CMD ["python", "-m", "bot.main"]
