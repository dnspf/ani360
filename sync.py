import json, os, re
import requests
from bs4 import BeautifulSoup
from app import YT, accounts, safe, transfer

TAG, LIMIT, MAX_FAILS = "#آپلود_شد", 3, 3
token, chat = os.environ["TELEGRAM_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
api = f"https://api.telegram.org/bot{token}"

def call(method, **data):
    r = requests.post(f"{api}/{method}", json=data, timeout=60).json()
    if not r.get("ok"):
        raise RuntimeError(f"{method}: {r.get('description')}")
    return r["result"]

def history(channel):
    posts, before = {}, None
    while True:
        r = requests.get(f"https://t.me/s/{channel}", params={"before": before} if before else {}, timeout=60)
        r.raise_for_status()
        ids = []
        for m in BeautifulSoup(r.text, "html.parser").select(".tgme_widget_message[data-post]"):
            mid = int(m["data-post"].split("/")[1])
            ids.append(mid)
            box = m.select_one(".tgme_widget_message_text.js-message_text")
            if not box:
                continue
            links = " ".join(a.get("href", "") for a in box.select("a"))
            for br in box.select("br"):
                br.replace_with("\n")
            media = m.select_one(".tgme_widget_message_photo_wrap, .tgme_widget_message_video_player, .tgme_widget_message_document_wrap")
            posts[mid] = (box.get_text(), links, bool(media))
        if not ids or min(ids) <= 1 or (before and min(ids) >= before):
            return sorted(posts.items())
        before = min(ids)

def main():
    channel = call("getChat", chat_id=chat).get("username")
    if not channel:
        raise SystemExit("کانال عمومی نیست؛ تاریخچه‌اش قابل خواندن نیست")
    try:
        state = json.load(open("state.json"))
    except (OSError, ValueError):
        state = {}
    done, fails = state.setdefault("done", {}), state.setdefault("fails", {})
    acc = accounts()[int(os.getenv("ACCOUNT_INDEX") or 1) - 1]
    save = lambda: json.dump(state, open("state.json", "w"))
    posts, count = history(channel), 0
    print(f"{len(posts)} پیام متنی خوانده شد")

    for mid, (text, links, media) in posts:
        if TAG in text:
            continue
        ids = list(dict.fromkeys(
            m[1] for u in YT.findall(f"{text} {links}")
            if (m := re.search(r"(?:v=|youtu\.be/|shorts/|live/)([\w-]{11})", u))))
        if not ids:
            continue
        for vid in ids:
            if vid in done or fails.get(vid, 0) >= MAX_FAILS or count >= LIMIT:
                continue
            count += 1
            try:
                transfer(f"https://www.youtube.com/watch?v={vid}", acc,
                         lambda link, thumb: done.update({vid: link}))
            except Exception as e:
                fails[vid] = fails.get(vid, 0) + 1
                print(f"پیام {mid}: {safe(e)}")
            save()
        if all(v in done for v in ids):
            new = f"{text}\n\n{TAG}\n" + "\n".join(done[v] for v in ids)
            try:
                if media:
                    call("editMessageCaption", chat_id=chat, message_id=mid, caption=new)
                else:
                    call("editMessageText", chat_id=chat, message_id=mid, text=new)
            except Exception as e:
                print(f"تگ پیام {mid} ثبت نشد: {safe(e)}")
    save()

if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as e:
        raise SystemExit(safe(e))
