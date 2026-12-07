"""Точка входа Friday для Visual Studio (StartupFile).

Весь код лежит рядом: main.py, audio.py, commands.py и остальные модули.

Запуск из этой папки:
    python FridayPi.py            # голосовой режим (микрофон)
    python FridayPi.py --text     # текстовый режим без микрофона
    python FridayPi.py --help
"""

from main import main

if __name__ == "__main__":
    exit_code = main()
    if exit_code:
        # Не поднимаем SystemExit: Visual Studio показывает его как исключение.
        print(f"Friday завершилась с кодом {exit_code}. Подробности в логе выше.")
