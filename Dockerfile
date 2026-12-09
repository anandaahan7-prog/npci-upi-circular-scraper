# Recipe for the scraper's image. Docker reads it top to bottom, and each
# instruction adds one "layer".

# 1. Start from an official, small Linux image that already has Python 3.12.
FROM python:3.12-slim

# 2. Settings baked into the image.
#    PYTHONUNBUFFERED  -> print logs immediately (otherwise Docker shows them late)
#    PLAYWRIGHT_BROWSERS_PATH -> put Chromium in a shared folder, not root's home
#    TZ -> show log times in Indian time instead of UTC
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    TZ=Asia/Kolkata

# 3. Everything happens inside /app in the container.
WORKDIR /app

# 4. Install the Python packages first. Copying only requirements.txt before the
#    code means Docker can reuse this slow step when you only edit .py files.
COPY requirements.txt .
RUN pip install -r requirements.txt

# 5. Install Chromium and the Linux libraries it needs (fonts, graphics, ...),
#    plus time-zone data so TZ above works. libatomic1 is needed by the small
#    Node.js program that ships inside Playwright; the slim image leaves it out.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tzdata libatomic1 \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

# 6. Now copy our own code in.
COPY npci_scraper ./npci_scraper
COPY run.py .

# 7. Don't run as the all-powerful root user: create a normal user and switch.
RUN useradd --create-home scraper \
 && mkdir -p /app/downloads \
 && chown -R scraper /app
USER scraper

# 8. What runs when a container starts from this image: the hourly watcher.
CMD ["python", "run.py"]
