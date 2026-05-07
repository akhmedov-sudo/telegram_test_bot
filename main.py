import html
import json
import os
import random
import string
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DEFAULT_ADMIN_ID = 8539657937
ADMIN_IDS = {
    int(item.strip())
    for item in os.getenv("ADMIN_IDS", str(DEFAULT_ADMIN_ID)).split(",")
    if item.strip().isdigit()
}
API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"

FILES = {
    "tests": DATA_DIR / "tests.json",
    "users": DATA_DIR / "users.json",
    "results": DATA_DIR / "results.json",
    "channels": DATA_DIR / "channels.json",
    "admins": DATA_DIR / "admins.json",
    "states": DATA_DIR / "states.json",
}


def now():
    return datetime.now().isoformat(timespec="seconds")


def read_json(name, default):
    path = FILES[name]
    if not path.exists():
        write_json(name, default)
        return default
    try:
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)
    except json.JSONDecodeError:
        write_json(name, default)
        return default


def write_json(name, data):
    DATA_DIR.mkdir(exist_ok=True)
    with FILES[name].open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def setup_storage():
    DATA_DIR.mkdir(exist_ok=True)
    read_json("tests", {})
    read_json("users", {})
    read_json("results", [])
    read_json("channels", [])
    admins = set(read_json("admins", sorted(ADMIN_IDS)))
    admins.update(ADMIN_IDS)
    admins.add(DEFAULT_ADMIN_ID)
    write_json("admins", sorted(admins))
    read_json("states", {})


def tests():
    return read_json("tests", {})


def users():
    return read_json("users", {})


def results():
    return read_json("results", [])


def channels():
    return read_json("channels", [])


def admins():
    return read_json("admins", sorted(ADMIN_IDS | {DEFAULT_ADMIN_ID}))


def states():
    return read_json("states", {})


def tg(method, payload=None, timeout=35):
    payload = payload or {}
    data = urlencode(payload).encode("utf-8")
    request = urllib.request.Request(f"{API_URL}/{method}", data=data)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        print(f"Telegram HTTP xato: {error.code} {method} -> {body}")
        return {"ok": False, "error_code": error.code, "description": body}
    except urllib.error.URLError as error:
        print(f"Internet/API xatosi: {method} -> {error}")
        return {"ok": False, "description": str(error)}


def send_message(chat_id, text, keyboard=None):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if keyboard:
        payload["reply_markup"] = json.dumps(keyboard, ensure_ascii=False)
    return tg("sendMessage", payload)


def edit_message(chat_id, message_id, text, keyboard=None):
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": "HTML",
    }
    if keyboard:
        payload["reply_markup"] = json.dumps(keyboard, ensure_ascii=False)
    return tg("editMessageText", payload)


def answer_callback(callback_id, text=""):
    payload = {"callback_query_id": callback_id}
    if text:
        payload["text"] = text
    tg("answerCallbackQuery", payload)


def inline(rows):
    return {"inline_keyboard": rows}


def admin_menu():
    return inline([
        [{"text": "Test yaratish", "callback_data": "admin:create"}],
        [{"text": "Testni o'chirish", "callback_data": "admin:delete"}],
        [{"text": "Kanallar", "callback_data": "admin:channels"}],
        [{"text": "O'quvchi statistikasi", "callback_data": "admin:user_stats"}],
        [{"text": "Umumiy statistika", "callback_data": "admin:all_stats"}],
        [{"text": "Adminlar", "callback_data": "admin:admins"}],
    ])


def back_menu():
    return inline([[{"text": "Orqaga", "callback_data": "admin:menu"}]])


def is_admin(user_id):
    return int(user_id) in set(admins())


def set_state(user_id, state, data=None):
    data_map = states()
    data_map[str(user_id)] = {"state": state, "data": data or {}}
    write_json("states", data_map)


def get_state(user_id):
    return states().get(str(user_id))


def clear_state(user_id):
    data_map = states()
    data_map.pop(str(user_id), None)
    write_json("states", data_map)


def save_user(user):
    data = users()
    user_id = str(user["id"])
    old = data.get(user_id, {})
    old.update({
        "id": user["id"],
        "first_name": user.get("first_name", ""),
        "username": user.get("username", ""),
        "last_seen": now(),
    })
    data[user_id] = old
    write_json("users", data)


def saved_user_name(user_id):
    user_data = users().get(str(user_id), {})
    return user_data.get("full_name") or user_data.get("first_name") or user_data.get("username") or "O'quvchi"


def user_title(user_id):
    name = saved_user_name(user_id)
    return html.escape(str(name))


def save_full_name(user_id, name):
    data = users()
    user_data = data.get(str(user_id), {"id": user_id})
    user_data["full_name"] = name.strip()
    user_data["last_seen"] = now()
    data[str(user_id)] = user_data
    write_json("users", data)


def has_full_name(user_id):
    return bool(users().get(str(user_id), {}).get("full_name", "").strip())


def check_subscription(user_id):
    missing = []
    for channel in channels():
        chat_id = channel.get("chat_id", "").strip()
        if not chat_id:
            continue
        response = tg("getChatMember", {"chat_id": chat_id, "user_id": user_id})
        status = response.get("result", {}).get("status")
        if not response.get("ok") or status in {"left", "kicked"}:
            missing.append(channel)
    return missing


def subscription_keyboard(missing):
    rows = []
    for channel in missing:
        rows.append([{
            "text": channel.get("title", channel.get("chat_id", "Kanal")),
            "url": channel.get("url", "https://t.me/"),
        }])
    rows.append([{"text": "Tekshirish", "callback_data": "check_subs"}])
    return inline(rows)


def generate_code():
    current = tests()
    while True:
        code = "".join(random.choices(string.digits, k=6))
        if code not in current:
            return code


def normalize_answer(answer):
    return answer.strip().casefold()


def is_valid_answer(answer):
    return len(answer) == 1 and answer.isalpha()


def parse_answers(text):
    answers = [normalize_answer(item) for item in text.split("*") if item.strip()]
    if not answers:
        raise ValueError("Javoblar bo'sh.")
    bad = [item for item in answers if not is_valid_answer(item)]
    if bad:
        raise ValueError("Har bir javob bitta harf bo'lishi kerak. Masalan: a*b*d*s")
    return answers


def start_test_keyboard(code):
    return inline([[{"text": "Testni boshlash", "callback_data": f"start:{code}"}]])


def result_text(result):
    lines = [
        f"Natija: <b>{result['correct']}/{result['total']}</b> ({result['percent']}%)",
        f"Noto'g'ri: <b>{result['wrong']}</b>",
        "",
    ]
    for item in result["details"]:
        status = "to'g'ri" if item["is_correct"] else "noto'g'ri"
        lines.append(
            f"{item['question']}-savol -> to'g'ri: <b>{item['correct']}</b>, "
            f"siz: <b>{item['user_answer']}</b> ({status})"
        )
    return "\n".join(lines)


def build_result(code, user, answers):
    test = tests()[code]
    correct = 0
    details = []
    for index, correct_answer in enumerate(test["answers"]):
        user_answer = answers[index] if index < len(answers) else "-"
        ok = user_answer == correct_answer
        correct += 1 if ok else 0
        details.append({
            "question": index + 1,
            "correct": correct_answer,
            "user_answer": user_answer,
            "is_correct": ok,
        })
    total = len(test["answers"])
    return {
        "test_code": code,
        "user_id": user["id"],
        "user_name": saved_user_name(user["id"]),
        "correct": correct,
        "wrong": total - correct,
        "total": total,
        "percent": round(correct * 100 / total, 2),
        "details": details,
        "created_at": now(),
    }


def save_result(result):
    data = results()
    data.append(result)
    write_json("results", data)
    text = (
        f"Yangi test natijasi:\n"
        f"Ism: <b>{html.escape(str(result['user_name']))}</b>\n"
        f"Test kodi: <code>{result['test_code']}</code>\n\n"
        + result_text(result)
    )
    for admin_id in admins():
        send_message(admin_id, text)


def send_question(chat_id, user_id):
    state = get_state(user_id)
    if not state:
        return
    data = state["data"]
    code = data["code"]
    test = tests().get(code)
    if not test:
        clear_state(user_id)
        send_message(chat_id, "Test topilmadi yoki o'chirilgan.")
        return
    current = data["index"] + 1
    total = test["count"]
    send_message(
        chat_id,
        f"<b>{current}/{total}</b>-savol javobini yuboring.\n"
        "Variant sifatida bitta harf yuboring. Masalan: <b>a</b>, <b>b</b>, <b>s</b>, <b>d</b>.",
    )


def handle_start(message):
    user = message["from"]
    chat_id = message["chat"]["id"]
    clear_state(user["id"])
    save_user(user)
    set_state(user["id"], "ask_name")
    send_message(chat_id, "Assalomu alaykum! Iltimos, ism-familyangizni yuboring.")


def continue_after_name(chat_id, user_id):
    missing = check_subscription(user_id)
    if missing:
        send_message(
            chat_id,
            "Avval majburiy kanallarga obuna bo'ling, keyin Tekshirish tugmasini bosing.",
            subscription_keyboard(missing),
        )
        return
    if is_admin(user_id):
        send_message(chat_id, "Admin panel:", admin_menu())
    else:
        send_message(chat_id, f"Rahmat, <b>{user_title(user_id)}</b>!\nEndi test kodini yuboring.")


def handle_user_code(message):
    chat_id = message["chat"]["id"]
    code = message.get("text", "").strip()
    test = tests().get(code)
    if not test:
        send_message(chat_id, "Bunday test kodi topilmadi. Kodni qayta tekshirib yuboring.")
        return
    send_message(
        chat_id,
        f"Test topildi: <code>{code}</code>\nSavollar soni: <b>{test['count']}</b>",
        start_test_keyboard(code),
    )


def handle_test_answer(message, state):
    user = message["from"]
    chat_id = message["chat"]["id"]
    answer = normalize_answer(message.get("text", ""))
    data = state["data"]
    code = data["code"]
    test = tests().get(code)

    if not test:
        clear_state(user["id"])
        send_message(chat_id, "Test topilmadi yoki o'chirilgan.")
        return

    if not is_valid_answer(answer):
        send_message(chat_id, "Javob bitta harf bo'lishi kerak. Masalan: a yoki s")
        return

    answers = data.get("answers", [])
    answers.append(answer)
    next_index = data["index"] + 1

    if next_index >= test["count"]:
        result = build_result(code, user, answers)
        save_result(result)
        clear_state(user["id"])
        send_message(chat_id, result_text(result))
        return

    set_state(user["id"], "test", {"code": code, "index": next_index, "answers": answers})
    send_question(chat_id, user["id"])


def handle_admin_text(message, state):
    user_id = message["from"]["id"]
    chat_id = message["chat"]["id"]
    text = message.get("text", "").strip()
    name = state["state"]
    data = state.get("data", {})

    if name == "create_count":
        if not text.isdigit() or int(text) <= 0:
            send_message(chat_id, "Savollar sonini raqam bilan yuboring. Masalan: 20")
            return
        set_state(user_id, "create_answers", {"count": int(text)})
        send_message(chat_id, "To'g'ri javoblarni yuboring.\nNamuna: <code>a*b*d*s*f</code>\nHar bir javob bitta harf bo'lsin.")
        return

    if name == "create_answers":
        try:
            answers = parse_answers(text)
        except ValueError as error:
            send_message(chat_id, html.escape(str(error)))
            return
        if len(answers) != data["count"]:
            send_message(chat_id, f"{data['count']} ta javob kerak. Siz {len(answers)} ta yubordingiz.")
            return
        code = generate_code()
        all_tests = tests()
        all_tests[code] = {
            "code": code,
            "count": data["count"],
            "answers": answers,
            "created_by": user_id,
            "created_at": now(),
        }
        write_json("tests", all_tests)
        clear_state(user_id)
        send_message(chat_id, f"Test yaratildi.\nKod: <code>{code}</code>", admin_menu())
        return

    if name == "delete_test":
        code = text
        all_tests = tests()
        if code not in all_tests:
            send_message(chat_id, "Bunday test topilmadi.")
            return
        all_tests.pop(code)
        write_json("tests", all_tests)
        clear_state(user_id)
        send_message(chat_id, f"Test o'chirildi: <code>{code}</code>", admin_menu())
        return

    if name == "add_channel":
        parts = [part.strip() for part in text.split("|")]
        if len(parts) != 3:
            send_message(chat_id, "Format: <code>@kanal | Kanal nomi | https://t.me/kanal</code>")
            return
        data_channels = channels()
        data_channels.append({"chat_id": parts[0], "title": parts[1], "url": parts[2]})
        write_json("channels", data_channels)
        clear_state(user_id)
        send_message(chat_id, "Kanal qo'shildi.", admin_menu())
        return

    if name == "remove_channel":
        data_channels = channels()
        if not text.isdigit() or int(text) < 1 or int(text) > len(data_channels):
            send_message(chat_id, "Kanal raqamini yuboring.")
            return
        removed = data_channels.pop(int(text) - 1)
        write_json("channels", data_channels)
        clear_state(user_id)
        send_message(chat_id, f"Kanal o'chirildi: {html.escape(removed.get('title', 'Kanal'))}", admin_menu())
        return

    if name == "add_admin":
        if not text.isdigit():
            send_message(chat_id, "Admin ID faqat raqam bo'lishi kerak.")
            return
        data_admins = sorted(set(admins() + [int(text)]))
        write_json("admins", data_admins)
        clear_state(user_id)
        send_message(chat_id, "Admin qo'shildi.", admin_menu())
        return

    if name == "remove_admin":
        if not text.isdigit():
            send_message(chat_id, "Admin ID faqat raqam bo'lishi kerak.")
            return
        admin_id = int(text)
        if admin_id == DEFAULT_ADMIN_ID:
            send_message(chat_id, "Asosiy adminni o'chirib bo'lmaydi.")
            return
        data_admins = [item for item in admins() if item != admin_id]
        write_json("admins", data_admins)
        clear_state(user_id)
        send_message(chat_id, "Admin o'chirildi.", admin_menu())


def tests_list_text():
    all_tests = tests()
    if not all_tests:
        return "Testlar yo'q."
    return "\n".join(f"- <code>{code}</code> ({item['count']} ta)" for code, item in all_tests.items())


def channels_list_text():
    data_channels = channels()
    if not data_channels:
        return "Kanallar yo'q."
    return "\n".join(
        f"{index}. {html.escape(item.get('title', 'Kanal'))} ({html.escape(item.get('chat_id', ''))})"
        for index, item in enumerate(data_channels, start=1)
    )


def stats_summary():
    data = results()
    if not data:
        return "Hali natija yo'q."
    total_attempts = len(data)
    total_users = len({item["user_id"] for item in data})
    avg = round(sum(item["percent"] for item in data) / total_attempts, 2)
    return (
        "Umumiy statistika:\n"
        f"Urinishlar: <b>{total_attempts}</b>\n"
        f"O'quvchilar: <b>{total_users}</b>\n"
        f"O'rtacha: <b>{avg}%</b>"
    )


def last_results_text():
    data = results()[-10:]
    if not data:
        return "Hali natija yo'q."
    lines = []
    for item in data:
        lines.append(
            f"{html.escape(str(item.get('user_name', 'Oquvchi')))} | "
            f"{item['test_code']} | {item['correct']}/{item['total']} ({item['percent']}%)"
        )
    return "Oxirgi natijalar:\n" + "\n".join(lines)


def handle_callback(callback):
    user_id = callback["from"]["id"]
    chat_id = callback["message"]["chat"]["id"]
    message_id = callback["message"]["message_id"]
    data = callback.get("data", "")
    answer_callback(callback["id"])

    if data == "check_subs":
        if not has_full_name(user_id):
            set_state(user_id, "ask_name")
            edit_message(chat_id, message_id, "Obunani tekshirishdan oldin ism-familyangizni yuboring.")
            return
        missing = check_subscription(user_id)
        if missing:
            edit_message(chat_id, message_id, "Hali hamma kanalga obuna bo'linmagan.", subscription_keyboard(missing))
        elif is_admin(user_id):
            edit_message(chat_id, message_id, "Obuna tasdiqlandi. Admin panel:", admin_menu())
        else:
            edit_message(chat_id, message_id, "Obuna tasdiqlandi. Test kodini yuboring.")
        return

    if data.startswith("start:"):
        if not has_full_name(user_id):
            set_state(user_id, "ask_name")
            edit_message(chat_id, message_id, "Testni boshlashdan oldin ism-familyangizni yuboring.")
            return
        code = data.split(":", 1)[1]
        test = tests().get(code)
        if not test:
            edit_message(chat_id, message_id, "Test topilmadi yoki o'chirilgan.")
            return
        missing = check_subscription(user_id)
        if missing:
            edit_message(chat_id, message_id, "Avval majburiy kanallarga obuna bo'ling.", subscription_keyboard(missing))
            return
        set_state(user_id, "test", {"code": code, "index": 0, "answers": []})
        edit_message(chat_id, message_id, f"Test boshlandi: <code>{code}</code>")
        send_question(chat_id, user_id)
        return

    if not is_admin(user_id):
        send_message(chat_id, "Bu bo'lim faqat adminlar uchun.")
        return

    if data == "admin:menu":
        clear_state(user_id)
        edit_message(chat_id, message_id, "Admin panel:", admin_menu())
    elif data == "admin:create":
        set_state(user_id, "create_count")
        edit_message(chat_id, message_id, "Savollar sonini yuboring. Masalan: 20", back_menu())
    elif data == "admin:delete":
        set_state(user_id, "delete_test")
        edit_message(chat_id, message_id, "O'chiriladigan test kodini yuboring:\n\n" + tests_list_text(), back_menu())
    elif data == "admin:channels":
        keyboard = inline([
            [{"text": "Kanal qo'shish", "callback_data": "admin:add_channel"}],
            [{"text": "Kanal o'chirish", "callback_data": "admin:remove_channel"}],
            [{"text": "Orqaga", "callback_data": "admin:menu"}],
        ])
        edit_message(chat_id, message_id, "Kanallar:\n" + channels_list_text(), keyboard)
    elif data == "admin:add_channel":
        set_state(user_id, "add_channel")
        edit_message(chat_id, message_id, "Format:\n<code>@kanal | Kanal nomi | https://t.me/kanal</code>", back_menu())
    elif data == "admin:remove_channel":
        set_state(user_id, "remove_channel")
        edit_message(chat_id, message_id, "O'chiriladigan kanal raqamini yuboring:\n\n" + channels_list_text(), back_menu())
    elif data == "admin:user_stats":
        edit_message(chat_id, message_id, last_results_text(), back_menu())
    elif data == "admin:all_stats":
        edit_message(chat_id, message_id, stats_summary(), back_menu())
    elif data == "admin:admins":
        text = "Adminlar:\n" + "\n".join(f"- <code>{item}</code>" for item in admins())
        keyboard = inline([
            [{"text": "Admin qo'shish", "callback_data": "admin:add_admin"}],
            [{"text": "Admin o'chirish", "callback_data": "admin:remove_admin"}],
            [{"text": "Orqaga", "callback_data": "admin:menu"}],
        ])
        edit_message(chat_id, message_id, text, keyboard)
    elif data == "admin:add_admin":
        set_state(user_id, "add_admin")
        edit_message(chat_id, message_id, "Yangi admin ID yuboring.", back_menu())
    elif data == "admin:remove_admin":
        set_state(user_id, "remove_admin")
        edit_message(chat_id, message_id, "O'chiriladigan admin ID yuboring.", back_menu())


def handle_message(message):
    user = message["from"]
    user_id = user["id"]
    chat_id = message["chat"]["id"]
    text = message.get("text", "").strip()
    save_user(user)

    if text in {"/start", "start"}:
        handle_start(message)
        return

    if text in {"/cancel", "bekor"}:
        clear_state(user_id)
        send_message(chat_id, "Bekor qilindi.")
        return

    state = get_state(user_id)
    if state and state["state"] == "ask_name":
        if len(text) < 2 or text.startswith("/"):
            send_message(chat_id, "Iltimos, ismingizni matn ko'rinishida yuboring.")
            return
        save_full_name(user_id, text)
        clear_state(user_id)
        continue_after_name(chat_id, user_id)
        return

    if state and state["state"] == "test":
        handle_test_answer(message, state)
        return

    if state and is_admin(user_id):
        handle_admin_text(message, state)
        return

    if not has_full_name(user_id):
        set_state(user_id, "ask_name")
        send_message(chat_id, "Avval ism-familyangizni yuboring.")
        return

    missing = check_subscription(user_id)
    if missing:
        send_message(chat_id, "Avval majburiy kanallarga obuna bo'ling.", subscription_keyboard(missing))
        return

    handle_user_code(message)


def handle_update(update):
    if "message" in update and "text" in update["message"]:
        handle_message(update["message"])
    elif "callback_query" in update:
        handle_callback(update["callback_query"])


def delete_webhook():
    response = tg("deleteWebhook", {"drop_pending_updates": "false"})
    if response.get("ok"):
        print("Webhook o'chirildi, polling tayyor.")
    else:
        print("Webhook o'chirishda xato. Tokenni tekshiring.")


def polling():
    offset = 0
    print("Bot polling rejimida ishlayapti...")
    while True:
        response = tg("getUpdates", {"offset": offset, "timeout": 25}, timeout=40)
        if not response.get("ok"):
            description = response.get("description", "")
            if "Conflict" in description or "409" in str(response.get("error_code")):
                print("409 Conflict: bot boshqa joyda ham ishga tushgan. Eski terminal/serverni o'chiring.")
            time.sleep(3)
            continue
        for update in response.get("result", []):
            offset = update["update_id"] + 1
            try:
                handle_update(update)
            except Exception as error:
                print("Update ishlashida xato:", error)


def main():
    if not BOT_TOKEN:
        raise SystemExit("BOT_TOKEN topilmadi.")
    setup_storage()
    delete_webhook()
    polling()


if __name__ == "__main__":
    main()
