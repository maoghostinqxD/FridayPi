# Friday

Голосовой ассистент-прототип для **Raspberry Pi 4 / 2 ГБ**. Без GUI: только терминал,
микрофон и динамик. Голос: **Windows SAPI** на ПК, на Pi — **RHVoice** через
Speech Dispatcher (если установлен), иначе **espeak-ng**. Распознавание речи — Vosk (small ru),
ИИ — удалённо, Ollama на ПК по LAN (на Pi модель не ставится и по умолчанию выключена).

## Что умеет

- Слушает микрофон и реагирует только на wake word **«пятница»** в любой форме
  (пятница, пятницу, пятницы, пятницей…). Без него — молчит.
- Во время речи **«стоп»** или **«пятница, стоп»** прерывает озвучку.
- Команды: ютуб, блокнот, проводник, время, дата, погода, протокол,
  «спроси …» и «забудь контекст».
- Помнит диалог: массив `role/content` в `memory.json`.
- Может записывать протокол разговора в Markdown-файл.
- ИИ опционален: если включён, незнакомая фраза уходит в Ollama на ПК.

## Структура

```
Friday/
├── main.py            # цикл ассистента, режимы --text/--ui/--voice, CLI
├── ui.py              # консольный UI в стиле neofetch (rich)
├── logo.py            # ASCII-логотип: круг из букв «ПЯТНИЦА»
├── audio.py           # Vosk + микрофон, wake word, «стоп»
├── tts.py             # SAPI / RHVoice / espeak-ng
├── ai.py              # клиент Ollama /api/chat
├── memory.py          # память диалога (memory.json)
├── protocols.py       # запись протокола в Markdown
├── commands.py        # ютуб, блокнот, проводник, время, дата, погода…
├── numerals.py        # русские числительные и длительности
├── timers.py          # таймеры и будильники
├── volume.py          # громкость ALSA (amixer)
├── config.py          # Config + чтение .env
├── install.sh         # установка на Raspberry Pi
├── friday.cmd         # запуск в отдельном окне терминала (Windows)
├── friday.service     # systemd-юнит (шаблон)
├── .env.example       # настройки
├── requirements.txt   # vosk, sounddevice
├── tests/             # pytest, 52 теста
└── vosk-model-small-ru-0.22/   # модель Vosk (в поставке)
```

## Быстрая проверка на ПК

Текстовый режим не требует микрофона, Vosk и sounddevice:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r requirements-dev.txt
pip install rich
python -m pytest tests -q
python main.py --text
```

### Консольный UI

```bash
python main.py --ui
```

Neofetch-стиль: слева синий круг из букв «ПЯТНИЦА», справа информация о системе,
голосе и ИИ, ниже чат. Пока ИИ думает, логотип вращается. В консоли wake word
можно не писать: «время» само превратится в «пятница, время». Это текстовый
режим без микрофона; он работает и на Pi по SSH, но основной режим на Pi —
голосовой.

Тот же вид используется и в голосовом режиме: `python main.py` показывает шапку
с логотипом, распознанные фразы и ответы панелями. Для systemd/логов есть
`--no-ui` (сервис запускается с ним), а `--text` остаётся совсем простым
текстовым режимом.

Если в окне Output Visual Studio всё серое — это не тема, а среда вывода:
IDE не считается терминалом, и rich отключает цвета. Варианты:

```powershell
friday.cmd --ui                  # откроет отдельное окно терминала
python FridayPi.py --ui --color  # если IDE умеет показывать ANSI
```

`friday.cmd` без аргументов открывает голосовой режим в отдельном окне.

Пример диалога в текстовом режиме:

```
Вы: пятница, время
Friday: Сейчас 14 часов 5 минут.
Вы: пятница, спроси кто ты
Friday: ИИ выключен. Включите FRIDAY_AI_ENABLED=1 в файле .env.
```

Для полного голосового режима на ПК (микрофон) дополнительно нужен
`pip install -r requirements.txt`. Голос берётся из Windows SAPI
(по умолчанию `Microsoft Irina Desktop`, ru-RU).

## Установка на Raspberry Pi 4

```bash
# скопируйте папку проекта на Pi, например:
scp -r Friday pi@raspberrypi.local:~/

ssh pi@raspberrypi.local
cd Friday
chmod +x install.sh
./install.sh
```

`install.sh`:

1. ставит `espeak-ng`, `portaudio19-dev`, `alsa-utils`, `python3-venv`, `unzip`, `curl`,
   а также пытается поставить RHVoice + Speech Dispatcher;
2. создаёт `.venv` и ставит `requirements.txt`;
3. скачивает Vosk-модель, только если её нет в папке проекта;
4. создаёт `.env` из `.env.example`;
5. устанавливает и включает `friday.service` в systemd.

### Проверка микрофона и звука

```bash
arecord -l                          # список микрофонов
arecord -d 5 -f S16_LE -r 16000 -c 1 /tmp/mic.wav && aplay /tmp/mic.wav
espeak-ng -v ru "Привет, я Пятница"       # запасной голос
spd-say -l ru "Привет, я Пятница"         # RHVoice, если установлен
source .venv/bin/activate
python main.py --check-audio              # TTS backend + устройства sounddevice
```

Если микрофон не по умолчанию, укажите его в `~/.asoundrc` или через
`arecord -D plughw:1,0 ...` / настройки sounddevice. Для USB-микрофона часто
достаточно `sudo raspi-config` → System Options → Audio.

### Ручной запуск и systemd

```bash
source .venv/bin/activate
python main.py                       # голосовой режим
sudo systemctl start friday          # автозапуск через systemd
journalctl -u friday -f              # логи
sudo systemctl disable --now friday  # выключить автозапуск
```

`install.sh` уже выполняет `systemctl enable friday.service`: после перезагрузки
ассистент стартует сам.

## Настройки (.env)

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `FRIDAY_AI_ENABLED` | `0` | Включить ИИ (Ollama) |
| `FRIDAY_OLLAMA_URL` | `http://127.0.0.1:11434` | Адрес Ollama на ПК в LAN |
| `FRIDAY_OLLAMA_MODEL` | `qwen2.5:7b` | Имя модели на ПК |
| `FRIDAY_AI_TIMEOUT` | `60` | Таймаут запроса, сек |
| `FRIDAY_AI_KEEP_ALIVE` | `24h` | Сколько держать модель в памяти ПК |
| `FRIDAY_AI_NUM_PREDICT` | `80` | Максимум токенов ответа |
| `FRIDAY_AI_TEMPERATURE` | `0.4` | Температура генерации |
| `FRIDAY_AI_CONTEXT_MESSAGES` | `8` | Сколько сообщений диалога отправлять в ИИ |
| `FRIDAY_FOLLOW_UP_SECONDS` | `8` | Окно вопроса без wake word после ответа |
| `FRIDAY_ALSA_MIXER` | `Master` | Микшер ALSA для громкости |
| `FRIDAY_WEATHER_CITY` | `Moscow` | Город для погоды по умолчанию |
| `FRIDAY_SAPI_VOICE` | `Microsoft Irina Desktop` | Голос Windows SAPI (ПК) |
| `FRIDAY_TTS_VOICE` | `ru` | Язык espeak-ng (запасной на Pi) |
| `FRIDAY_TTS_VARIANT` | `+f3` | Вариант голоса (`+f1`…`+f5` — женские) |
| `FRIDAY_TTS_RATE` | `145` | Скорость речи |
| `FRIDAY_TTS_PITCH` | `70` | Тон (0–99) |
| `FRIDAY_TTS_AMPLITUDE` | `150` | Громкость (0–200) |
| `FRIDAY_TTS_GAP` | `3` | Пауза между словами |
| `FRIDAY_SAMPLE_RATE` | `16000` | Частота микрофона |
| `FRIDAY_BLOCK_SIZE` | `8000` | Размер блока (0.5 c при 16 кГц) |
| `FRIDAY_MEMORY_LIMIT` | `40` | Сколько сообщений хранить |
| `FRIDAY_MODEL_DIR` | `vosk-model-small-ru-0.22` | Путь к модели Vosk |
| `FRIDAY_WAKE_WORD_STEM` | `пятниц` | Основа wake word |
| `FRIDAY_STOP_WORD` | `стоп` | Стоп-слово |

### ИИ на ПК (Ollama)

На Pi модель не ставится и память Pi не расходуется: Pi только шлёт HTTP-запросы.
На ПК (Windows):

```powershell
# один раз: разрешить подключения из LAN и перезапустить Ollama
[Environment]::SetEnvironmentVariable('OLLAMA_HOST','0.0.0.0:11434','User')
# перезапустить Ollama (трей-иконка → Quit, затем снова запустить)

ollama pull qwen2.5:1.5b

# PowerShell от администратора: открыть порт в брандмауэре
New-NetFirewallRule -DisplayName "Ollama 11434" -Direction Inbound -Protocol TCP -LocalPort 11434 -Action Allow
```

Затем в `.env` на Pi (или на ПК):

```ini
FRIDAY_AI_ENABLED=1
FRIDAY_OLLAMA_URL=http://192.168.1.100:11434   # IP вашего ПК
FRIDAY_OLLAMA_MODEL=qwen2.5:1.5b
```

Проверка с Pi: `curl http://192.168.1.100:11434/api/tags`. Если ИИ недоступен,
Friday скажет об этом и продолжит работать с обычными командами.

Модель выбирается в `FRIDAY_OLLAMA_MODEL`. На слабом ПК без GPU `qwen2.5:1.5b`
отвечает примерно за 3 с, `qwen3.5:4b` — примерно за 16 с, поэтому по умолчанию
стоит быстрая 1.5B. Для более умных ответов нужен более мощный сервер/GPU.

## Команды

Сначала всегда wake word, например: **«Пятница, …»**.

| Фраза | Действие |
|---|---|
| `пятница, время` / `который час` | Текущее время |
| `пятница, дата` | Сегодняшняя дата и день недели |
| `пятница, ютуб котики` | Открывает YouTube (поиск или главную) |
| `пятница, открой ютуб` | Открывает сайт по названию (ютуб, вк, гитхаб, гугл, яндекс…) |
| `пятница, открой example.com` | Открывает сайт по домену |
| `пятница, запусти калькулятор` | Запускает программу: проводник, блокнот, калькулятор, браузер |
| `пятница, блокнот` | Открывает `data/notes.txt` |
| `пятница, проводник` | Открывает папку проекта |
| `пятница, погода Москва` | Погода через wttr.in |
| `пятница, протокол` | Вкл/выкл запись протокола |
| `пятница, спроси <вопрос>` | Отправляет вопрос в ИИ |
| `пятница, забудь контекст` | Очищает `memory.json` |
| `пятница, запомни, что меня зовут Артём` | Долговременный факт в `facts.json` |
| `пятница, что ты помнишь` | Список фактов |
| `пятница, забудь факты` | Очищает факты |
| `пятница, громче` / `тише` / `громкость 50` | Громкость через ALSA |
| `пятница, выключи звук` | Mute |
| `пятница, таймер на 10 минут` | Таймер |
| `пятница, будильник на 7:30` | Будильник (можно «каждый день») |
| `пятница, таймеры` / `отмени таймер` | Список / отмена |
| `пятница, стоп` | Прервать речь (также «остановись», «хватит»; во время речи можно без «пятница») |
| любая другая фраза | Уходит в ИИ, если он включён |

Во время речи: **«стоп»** или **«пятница, стоп»** — прервать. После этого можно сразу задавать следующий вопрос.

## Диалог и скорость

- **Follow-up**: после ответа 8 секунд (`FRIDAY_FOLLOW_UP_SECONDS`) можно продолжать без «пятница».
- **Стриминг**: Ollama отдаёт ответ кусками, Friday озвучивает каждое готовое предложение, не дожидаясь конца. При прогретой модели первый кусок приходит за ~0.1–0.5 с, полный ответ — за несколько секунд.
- **SAPI без пауз**: на Windows голос Ирины живёт в одном постоянном процессе, поэтому между предложениями нет паузы на повторный запуск PowerShell.
- **Прогрев и `keep_alive`**: при старте Friday будит модель в Ollama и держит её в памяти 24 часа (`FRIDAY_AI_KEEP_ALIVE`), поэтому первый вопрос не ждёт загрузки с диска.
- **Короткий контекст**: в ИИ уходят последние 8 сообщений (`FRIDAY_AI_CONTEXT_MESSAGES`) и не больше 80 токенов ответа (`FRIDAY_AI_NUM_PREDICT`) — это заметно быстрее.
- **Факты**: «запомни…» сохраняются в `facts.json` и подмешиваются в системный промпт ИИ.

## Память и протокол

- `memory.json` — последние сообщения диалога в формате
  `[{"role": "user", "content": "…"}, {"role": "assistant", "content": "…"}]`.
  Обрезается до `FRIDAY_MEMORY_LIMIT`, всегда начинается с реплики пользователя.
- `facts.json` — долговременные факты о пользователе.
- `protocols/protocol-YYYY-MM-DD_HH-MM-SS.md` — протокол разговора, пока включён
  командой «протокол».
- `data/notes.txt` — блокнот.
- Таймеры и будильники живут в памяти процесса и сбрасываются при перезапуске.

## Архитектура

`main.py` связывает компоненты: `audio.VoskListener` отдаёт распознанные фразы,
`audio.has_wake_word`/`is_stop_command` фильтруют их, `commands.CommandRouter`
разбирает команды, `ai.OllamaAI` ходит в Ollama по HTTP (в том числе потоково),
`memory.Memory`/`memory.FactStore` хранят контекст и факты, `timers.TimerManager`
считает таймеры, `volume.VolumeController` управляет громкостью ALSA,
`tts.TTS` озвучивает ответ (SAPI на ПК, RHVoice или espeak-ng на Pi).
Речь можно прервать: пока TTS говорит, микрофон продолжает слушать «стоп»
(Vosk работает в отдельном потоке).

## Диагностика

| Проблема | Что делать |
|---|---|
| `Не найдена Vosk-модель` | Положить `vosk-model-small-ru-0.22` в папку проекта или запустить `install.sh` |
| Ошибка PortAudio/ALSA | `arecord -l`, выбрать устройство, `sudo apt install portaudio19-dev`, закрыть другие программы с микрофоном |
| TTS не найден | Windows: проверить PowerShell; Pi: `sudo apt install espeak-ng` или RHVoice |
| ИИ не отвечает | `curl http://IP_ПК:11434/api/tags`, `OLLAMA_HOST=0.0.0.0`, брандмауэр |
| Сервис не стартует | `journalctl -u friday -n 100`, проверить `.venv` и модель |
| Тормозит на Pi 2 ГБ | Только small-модель Vosk, без локального LLM; закройте лишние сервисы |

Ограничения прототипа: нет GUI, нет локального ИИ на Pi, нет эхоподавления
(при громком динамике микрофон может слышать ассистента).

## Память на Pi

Цель — не больше ~300 МБ на всю связку. RHVoice использует компактные HMM-модели,
espeak-ng ещё легче; Vosk small ru — основной потребитель. ИИ в этот лимит не входит:
Ollama работает на ПК, на Pi остаётся только HTTP-клиент. Проверка на Pi:

```bash
systemctl status friday          # строка Memory
ps -o rss= -p $(pgrep -f main.py) # RSS главного процесса, КБ
```

Если памяти не хватает: уберите RHVoice (останется espeak-ng) или уменьшите
`FRIDAY_BLOCK_SIZE`/лимит памяти диалога.
