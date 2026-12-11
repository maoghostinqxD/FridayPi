#!/usr/bin/env bash
# Friday: установка на Raspberry Pi 4 / 2 ГБ.
# Запуск: ./install.sh   (можно повторять — установка идемпотентна)
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

MODEL_NAME="vosk-model-small-ru-0.22"
MODEL_DIR="$PROJECT_DIR/$MODEL_NAME"
MODEL_URL="https://alphacephei.com/vosk/models/$MODEL_NAME.zip"
VENV="$PROJECT_DIR/.venv"
SERVICE="/etc/systemd/system/friday.service"
SUDO=""
if [ "$(id -u)" -ne 0 ]; then SUDO="sudo"; fi

step() { echo; echo "==> $*"; }
warn() { echo "!! $*"; }
ok() { echo "   OK: $*"; }

step "Проверка окружения"
if [ ! -f "$PROJECT_DIR/main.py" ]; then
  echo "Не найден main.py в $PROJECT_DIR. Запустите install.sh из папки проекта." >&2
  exit 1
fi
if [ ! -f "$PROJECT_DIR/requirements.txt" ]; then
  echo "Не найден requirements.txt." >&2
  exit 1
fi
ok "папка проекта: $PROJECT_DIR"

if command -v apt-get >/dev/null 2>&1; then
  step "Системные пакеты"
  $SUDO apt-get update -qq
  $SUDO apt-get install -y -qq espeak-ng portaudio19-dev python3-venv \
    python3-pip unzip curl alsa-utils mpv chromium-browser
  ok "основные пакеты установлены"

  step "RHVoice (необязательно, если недоступен — espeak-ng)"
  if ! $SUDO apt-get install -y -qq speech-dispatcher \
      speech-dispatcher-rhvoice rhvoice-russian 2>/dev/null; then
    warn "RHVoice недоступен в репозитории; используется espeak-ng."
  else
    ok "RHVoice и Speech Dispatcher установлены"
  fi
else
  warn "apt-get не найден: установите espeak-ng и PortAudio вручную."
fi

step "Виртуальное окружение"
if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
fi
source "$VENV/bin/activate"
python -m pip install --upgrade -q pip wheel
python -m pip install -q -r requirements.txt
ok "зависимости Python актуальны"

step "Модель Vosk"
if [ -f "$MODEL_DIR/graph/HCLr.fst" ]; then
  ok "модель уже на месте"
else
  warn "модель не найдена или неполная, скачиваю..."
  rm -rf "$MODEL_DIR"
  tmp_zip="$(mktemp /tmp/vosk-model.XXXXXX.zip)"
  if curl -L --fail --retry 3 -o "$tmp_zip" "$MODEL_URL"; then
    unzip -q "$tmp_zip" -d "$PROJECT_DIR"
    rm -f "$tmp_zip"
    ok "модель загружена"
  else
    rm -f "$tmp_zip"
    echo "Не удалось скачать модель. Проверьте интернет и повторите install.sh." >&2
    exit 1
  fi
fi

step "Конфигурация"
if [ ! -f "$PROJECT_DIR/.env" ]; then
  cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
  ok "создан .env из .env.example"
else
  ok ".env уже существует, не перезаписываем"
fi

step "Проверка конфигурации"
if ! "$VENV/bin/python" main.py --doctor --no-ui; then
  warn "часть проверок не прошла (это нормально до настройки звука/ИИ)."
fi

step "systemd-сервис"
sed -e "s|__PROJECT_DIR__|$PROJECT_DIR|g" \
    -e "s|__USER__|${USER:-pi}|g" \
    "$PROJECT_DIR/friday.service" > "$PROJECT_DIR/.friday.service.tmp"
$SUDO cp "$PROJECT_DIR/.friday.service.tmp" "$SERVICE"
rm -f "$PROJECT_DIR/.friday.service.tmp"
$SUDO systemctl daemon-reload
$SUDO systemctl enable friday.service
ok "friday.service установлен и включён"

step "Готово"
cat <<EOF

Проверьте микрофон и звук:
  arecord -l
  arecord -d 5 -f S16_LE -r 16000 -c 1 /tmp/mic.wav && aplay /tmp/mic.wav
  espeak-ng -v ru "Привет, я Пятница"
  source .venv/bin/activate && python main.py --selftest

Логи и статус:
  sudo systemctl status friday
  journalctl -u friday -f

Перезапуск после изменений кода:
  sudo systemctl restart friday
EOF
