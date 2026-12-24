FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

# 1. Install system Khmer fonts (Noto, Khmer OS), fontconfig, Poppler, & libatomic1
RUN apt-get update && apt-get install -y --no-install-recommends \
    fontconfig \
    fonts-noto-core \
    fonts-khmeros \
    poppler-utils \
    libatomic1 \
    && rm -rf /var/lib/apt/lists/*

# 2. Copy local Suwannaphum fonts and refresh font cache
COPY fonts/ /usr/share/fonts/truetype/suwannaphum/
RUN fc-cache -fv

# 3. Install Python dependencies & Playwright Chromium
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium

# 4. Copy project code
COPY . .
RUN mkdir -p /app/data

CMD ["python", "-m", "bot.main"]
