#!/usr/bin/env python3
"""YouTube -> Aparat (منو در ترمینال، یا --watch برای تلگرام/بله)"""
import glob, hashlib, json, os, re, sys, tempfile
import requests, yt_dlp
from dotenv import load_dotenv
from requests_toolbelt import MultipartEncoder, MultipartEncoderMonitor
from rich.console import Console
from rich.progress import Progress
from rich.prompt import IntPrompt, Prompt
from rich.table import Table

load_dotenv()
con = Console()
API = "https://www.aparat.com/etc/api"
YT = re.compile(r"https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?\S*v=|shorts/|live/)|youtu\.be/)[\w\-?=&%.]+")
BOTS = {"telegram": ("https://api.telegram.org", "TELEGRAM"),
        "bale": ("https://tapi.bale.ai", "BALE")}

def accounts():
    data = json.loads(os.getenv("APARAT_ACCOUNTS") or "[]")
    if not data:
        sys.exit("APARAT_ACCOUNTS تنظیم نشده")
    return data

def get_json(url):
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return r.json()

def download(url, folder):
    opts = {"outtmpl": f"{folder}/%(id)s.%(ext)s", "noplaylist": True,
            "format": "bv*[height<=1080]+ba/b", "format_sort": ["res", "vcodec:h264", "acodec:aac"],
            "merge_output_format": "mp4", "writethumbnail": True,
            "postprocessors": [{"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"}]}
    if os.getenv("YT_COOKIES"):
        opts["cookiefile"] = os.path.join(folder, "cookies.txt")
        with open(opts["cookiefile"], "w") as f:
            f.write(os.environ["YT_COOKIES"])
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=True)
    video = info["requested_downloads"][0]["filepath"]
    thumb = next(iter(glob.glob(f"{folder}/*.jpg")), None)
    return info, video, thumb

def upload(acc, info, video):
    user = acc["user"]
    pw = hashlib.sha1(hashlib.md5(acc["pass"].encode()).hexdigest().encode()).hexdigest()
    login = get_json(f"{API}/login/luser/{user}/lpass/{pw}").get("login", {})
    if not login.get("ltoken"):
        raise RuntimeError("ورود به آپارات ناموفق بود")
    form = get_json(f"{API}/uploadform/luser/{user}/ltoken/{login['ltoken']}")["uploadform"]
    tags = [t.replace("-", " ") for t in (info.get("tags") or [])[:5]]
    tags += ["ویدیو", "یوتیوب", "آموزش"][:max(0, 3 - len(tags))]
    with open(video, "rb") as f, Progress(console=con) as bar:
        enc = MultipartEncoder({
            "frm-id": str(form["frm-id"]),
            "data[title]": info["title"][:100],
            "data[category]": str(acc.get("category", 10)),
            "data[tags]": "-".join(tags),
            "data[descr]": (info.get("description") or "")[:2000],
            "data[comment]": "yes",
            "video": ("video.mp4", f, "video/mp4")})
        task = bar.add_task("آپلود", total=enc.len)
        mon = MultipartEncoderMonitor(enc, lambda m: bar.update(task, completed=m.bytes_read))
        r = requests.post(form["formAction"], data=mon,
                          headers={"Content-Type": mon.content_type}, timeout=(60, 1800))
    res = r.json().get("uploadpost", {})
    if not res.get("uid"):
        raise RuntimeError(f"آپارات آپلود را قبول نکرد: {res.get('text') or res.get('type')}")
    return f"https://www.aparat.com/v/{res['uid']}"

def transfer(url, acc, done=None):
    with tempfile.TemporaryDirectory() as tmp:
        con.print("[cyan]در حال دانلود...[/]")
        info, video, thumb = download(url, tmp)
        link = upload(acc, info, video)
        con.print(f"[green]آپلود شد:[/] {link}")
        if done:
            done(link, thumb)

def safe(e):  # متن خطاهای شبکه توکن دارد
    if isinstance(e, requests.HTTPError) and e.response is not None:
        url = e.response.url
        step = url.split("/")[5] if url.startswith(API) else "other"
        return f"HTTP {e.response.status_code} ({step})"
    return type(e).__name__ if isinstance(e, requests.RequestException) else str(e)[:300]

def watch():
    try:
        state = json.load(open("state.json"))
    except (OSError, ValueError):
        state = {}
    acc = accounts()[int(os.getenv("ACCOUNT_INDEX") or 1) - 1]
    for name, (host, p) in BOTS.items():
        token, chat = os.getenv(f"{p}_TOKEN"), os.getenv(f"{p}_CHAT_ID")
        if not (token and chat):
            continue
        api = f"{host}/bot{token}"
        try:
            ups = get_json(f"{api}/getUpdates?offset={state.get(name, 0)}")["result"]
            for u in ups:
                msg = u.get("channel_post") or u.get("message") or {}
                c = msg.get("chat", {})
                mine = chat in (str(c.get("id")), f"@{c.get('username')}")
                # ذخیره قبل از پردازش، تا ویدیو دوبار آپلود نشود
                state[name] = u["update_id"] + 1
                json.dump(state, open("state.json", "w"))
                if not mine:
                    continue
                def reply(link, thumb):
                    d = {"chat_id": chat, "caption": f"✅ آپلود شد\n{link}"}
                    if thumb:
                        with open(thumb, "rb") as f:
                            requests.post(f"{api}/sendPhoto", data=d, files={"photo": f}, timeout=120)
                    else:
                        requests.post(f"{api}/sendMessage", data={"chat_id": chat, "text": d["caption"]}, timeout=60)
                for url in YT.findall(msg.get("text") or msg.get("caption") or ""):
                    try:
                        transfer(url, acc, reply)
                    except Exception as e:
                        con.print(f"[red]{name}: {safe(e)}[/]")
                        requests.post(f"{api}/sendMessage", data={"chat_id": chat, "text": "❌ انتقال ویدیو ناموفق بود؛ لاگ را ببینید."}, timeout=60)
        except Exception as e:
            con.print(f"[red]{name}: {safe(e)}[/]")

def menu():
    accs = accounts()
    while True:
        t = Table(title="کانال‌های آپارات")
        t.add_column("#"); t.add_column("نام"); t.add_column("کاربر")
        for i, a in enumerate(accs, 1):
            t.add_row(str(i), a.get("name", a["user"]), a["user"])
        con.print(t)
        n = IntPrompt.ask("شماره کانال (0 = خروج)", choices=[str(i) for i in range(len(accs) + 1)])
        if n == 0:
            return
        for url in YT.findall(Prompt.ask("لینک(های) یوتیوب")):
            try:
                transfer(url, accs[n - 1])
            except Exception as e:
                con.print(f"[red]خطا: {safe(e)}[/]")

if __name__ == "__main__":
    watch() if "--watch" in sys.argv else menu()
