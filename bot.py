"""
Бот-поисковик дешёвых предметов на backpack.tf (версия для GitHub Actions).
Он ТОЛЬКО ищет и пишет в Telegram. Ничего сам не покупает.
Настройки берутся из секретов и переменных GitHub (см. README.md).
Работает RUN_MINUTES минут и завершается; GitHub запускает его снова по расписанию.
"""
import json
import os
import statistics
import time

import requests

API = "https://backpack.tf/api/classifieds/listings/snapshot"
SEEN_FILE = "seen.json"


def env(name, default=""):
    value = os.environ.get(name, "").strip()
    return value if value else default


def load_seen():
    try:
        with open(SEEN_FILE, encoding="utf-8") as f:
            return set(json.load(f))
    except Exception:
        return set()


def save_seen(seen):
    # храним только последние 2000, чтобы файл не рос бесконечно
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(list(seen)[-2000:], f)


def tg_send(token, chat_id, text):
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"},
        timeout=15,
    )
    if not r.ok:
        print("Telegram ошибка:", r.status_code)


def price_in_ref(listing, key_price):
    cur = listing.get("currencies", {})
    return float(cur.get("metal", 0) or 0) + float(cur.get("keys", 0) or 0) * key_price


def get_sell_listings(name, token):
    r = requests.get(
        API, params={"sku": name, "appid": 440, "token": token}, timeout=20
    )
    if r.status_code == 429:
        print("Слишком много запросов, жду минуту...")
        time.sleep(60)
        return []
    if not r.ok:
        print(f"Ошибка backpack.tf для '{name}': {r.status_code}")
        return []
    return [l for l in r.json().get("listings", []) if l.get("intent") == "sell"]


def main():
    bptf_token = env("BPTF_TOKEN")
    tg_token = env("TELEGRAM_TOKEN")
    chat_id = env("TELEGRAM_CHAT_ID")
    if not (bptf_token and tg_token and chat_id):
        print("Не заданы секреты BPTF_TOKEN / TELEGRAM_TOKEN / TELEGRAM_CHAT_ID")
        return

    items = [x.strip() for x in env("ITEMS").splitlines() if x.strip()]
    if not items:
        print("Список предметов ITEMS пуст")
        return

    key_price = float(env("KEY_PRICE_REF", "60"))
    discount = float(env("DISCOUNT_PERCENT", "15")) / 100
    min_profit = float(env("MIN_PROFIT_REF", "0.5"))
    pause_items = float(env("PAUSE_BETWEEN_ITEMS_SEC", "6"))
    pause_cycle = float(env("PAUSE_BETWEEN_CYCLES_SEC", "30"))
    run_minutes = float(env("RUN_MINUTES", "10"))

    seen = load_seen()
    deadline = time.time() + run_minutes * 60
    print(f"Старт. Предметов: {len(items)}, работаю {run_minutes} мин.")

    while time.time() < deadline:
        for name in items:
            if time.time() >= deadline:
                break
            try:
                sells = get_sell_listings(name, bptf_token)
                prices = [price_in_ref(l, key_price) for l in sells]
                prices = [p for p in prices if p > 0]
                if len(prices) < 4:
                    print(f"{name}: мало листингов ({len(prices)}), пропускаю")
                else:
                    normal = statistics.median(prices)
                    for l in sells:
                        p = price_in_ref(l, key_price)
                        lid = str(l.get("id"))
                        if p <= 0 or lid in seen:
                            continue
                        if p <= normal * (1 - discount) and (normal - p) >= min_profit:
                            seen.add(lid)
                            text = (
                                f"Дёшево: {name}\n"
                                f"Цена: {p:.2f} реф\n"
                                f"Обычная: {normal:.2f} реф\n"
                                f"Разница: {normal - p:.2f} реф\n"
                                f"Продавец: https://backpack.tf/u/{l.get('steamid')}"
                            )
                            print(text)
                            tg_send(tg_token, chat_id, text)
                            save_seen(seen)
            except Exception as e:
                print(f"Ошибка на '{name}': {e}")
            time.sleep(pause_items)
        time.sleep(pause_cycle)

    save_seen(seen)
    print("Время вышло, завершаюсь.")


if __name__ == "__main__":
    main()
