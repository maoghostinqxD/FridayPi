#!/usr/bin/env bash
# Установка Friday на Raspberry Pi 4 (2 ГБ). Запускать из папки проекта: ./install.sh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

MODEL_NAME="vosk-model-small-ru-0.22"
MODEL_DIR="$PROJECT_DIR/$MODEL_NAME"
MODEL_URL="https://alphacephei.com/vosk/models/$MODEL_NAME.zip"

echo "==> Папка проекта: $PROJECT_DIR"

if command -v apt-get >/dev/null 2>&1; then
  echo "==> Системные пакеты: espeak-ng, PortAudio, venv..."
  sudo apt-get update
  sudo apt-get install -y espeak-ng portaudio19-dev python3-venv python3-pip unzip curl alsa-utils mpv
  echo "==> RHVoice + Speech Dispatcher (более живой голос; необязательно)..."
  sudo apt-get install -y speech-dispatcher speech-dispatcher-rhvoice rhvoice-russian \
    || echo "!! RHVoice недоступен в репозитории, останется espeak-ng."
else
  echo "!! apt-get не найден: установите espeak-ng и PortAudio вручную."
fi

echo "==> Виртуальное окружение .venv..."
python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --upgrade pip wheel
python -m pip install -r requirements.txt

if [ ! -d "$MODEL_DIR" ]; then
  echo "==> Vosk-модель не найдена, скачиваю $MODEL_NAME..."
  tmp_zip="$(mktemp /tmp/vosk-model.XXXXXX.zip)"
  curl -L --fail -o "$tmp_zip" "$MODEL_URL"
  unzip -q "$tmp_zip" -d "$PROJECT_DIR"
  rm -f "$tmp_zip"
else
  echo "==> Vosk-модель уже на месте: $MODEL_DIR"
fi

if [ ! -f "$PROJECT_DIR/.env" ]; then
  cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
  echo "==> Создан .env из .env.example. Проверьте FRIDAY_OLLAMA_URL и город."
fi

echo "==> Установка systemd-сервиса friday.service..."
sed -e "s|__PROJECT_DIR__|$PROJECT_DIR|g" \
    -e "s|__USER__|${USER}|g" \
    "$PROJECT_DIR/friday.service" | sudo tee /etc/systemd/system/friday.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable friday.service

cat <<EOF

Готово. Дальше:
  1. Проверить микрофон и звук:
       arecord -l
       arecord -d 5 -f S16_LE -r 16000 -c 1 /tmp/mic.wav && aplay /tmp/mic.wav
       espeak-ng -v ru "Привет, я Пятница"
       source .venv/bin/activate && python main.py --check-audio
  2. Ручной запуск:
       source .venv/bin/activate && python main.py
  3. Автозапуск через systemd:
       sudo systemctl start friday
       journalctl -u friday -f
EOF
