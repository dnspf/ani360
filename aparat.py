import base64, json, math, os, subprocess, time, uuid
import requests
from rich.console import Console
from rich.progress import Progress

API = "https://www.aparat.com/api/fa/v1/video/upload"

def cookie_header(raw):
    """کوکی Netscape یا رشته‌ی a=1; b=2 را به مقدار هدر تبدیل می‌کند"""
    raw = raw.strip()
    if "\t" not in raw:
        return raw.removeprefix("Cookie:").strip()
    pairs = {}
    for line in raw.splitlines():
        f = line.removeprefix("#HttpOnly_").split("\t")
        if len(f) == 7 and f[0].lstrip(".").endswith("aparat.com"):
            pairs[f[5]] = f[6].strip()
    if not pairs:
        raise RuntimeError("کوکی آپارات نامعتبر است")
    return "; ".join(f"{k}={v}" for k, v in pairs.items())

def set_thumbnail(web, vid, info):
    """تامبنیل باکیفیت یوتیوب را روی ویدیوی آپارات می‌گذارد"""
    try:
        src = requests.get(info["thumbnail"], timeout=60)
        src.raise_for_status()
        jpg = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-vf",
             "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2",
             "-frames:v", "1", "-q:v", "2", "-f", "mjpeg", "pipe:1"],
            input=src.content, capture_output=True, check=True, timeout=60).stdout
        image = "data:image/jpeg;base64," + base64.b64encode(jpg).decode()
        for attempt in range(3):
            r = web.post(f"https://www.aparat.com/api/fa/v1/video/video/mainpic_upload/videohash/{vid}",
                         json={"image": image}, timeout=120)
            if r.ok:
                print("تامبنیل ارسال شد", flush=True)
                return
            time.sleep(20)
        print(f"تامبنیل ثبت نشد: HTTP {r.status_code}", flush=True)
    except Exception as e:
        print(f"تامبنیل ثبت نشد: {type(e).__name__}", flush=True)

def upload(acc, info, video):
    cfg = json.load(open("aparat.json", encoding="utf-8"))
    web = requests.Session()
    web.headers.update(cfg["headers"])
    web.headers["cookie"] = cookie_header(acc["cookie"])
    if acc.get("authorization"):
        web.headers["authorization"] = acc["authorization"]

    def check(r, step):
        if not r.ok:
            raise RuntimeError(f"{step}: HTTP {r.status_code} {r.text[:250]}")
        return r

    name, base = str(uuid.uuid4()), cfg["base"]
    r = check(web.post(f"{API}/upload_url", timeout=60, json={
        "uploadIds": [name], "upload_base_url": base, "upload_cnt": 1}), "upload_url")
    try:
        d = r.json()["data"][0]
        token, uid = d["token"], d["uploadId"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise RuntimeError("upload_url: پاسخ غیرمنتظره (کوکی را تازه کنید)")

    up = {k: v for k, v in cfg["headers"].items() if k in ("user-agent", "origin", "referer")}
    up["x-token"] = token
    size, chunk = os.path.getsize(video), cfg["chunk"]
    parts = math.ceil(size / chunk)
    common = {"qquuid": name, "qqfilename": name, "qqtotalfilesize": str(size), "qqtotalparts": str(parts)}
    with open(video, "rb") as f, Progress(console=Console()) as bar:
        task = bar.add_task("آپلود", total=size)
        for i in range(parts):
            data = f.read(chunk)
            form = {**common, "qqpartindex": str(i), "qqpartbyteoffset": str(i * chunk),
                    "qqchunksize": str(len(data)), "qqtype": "video/mp4", "qqfilepath": name}
            r = check(requests.post(f"{base}/upload", headers=up, data=form,
                      files={"qqfile": ("blob", data, "video/mp4")}, timeout=600), "upload")
            if not r.json().get("success"):
                raise RuntimeError(f"upload: تکه {i} رد شد")
            bar.update(task, advance=len(data))
            print(f"تکه {i + 1}/{parts} آپلود شد", flush=True)
    check(requests.post(f"{base}/chunksdone", headers=up, timeout=300,
          files={k: (None, v) for k, v in common.items()}), "chunksdone")

    tags = ["انیمه", "انیمیشن", "کارتون"]
    body = {**cfg["body"],
            "video_pass": json.loads(os.getenv("VIDEO_PASS") or "1"),
            "category": str(acc.get("category") or cfg["body"]["category"]),
            "title": info["title"][:100], "descr": (info.get("description") or "")[:2000],
            "tags": cfg["sep"].join(tags), "duration": int(info.get("duration") or 0),
            "thumbnail": None, "upload_base_url": base, "uploadId": uid, "video": name}
    r = check(web.post(f"{API}/upload/uploadId/{uid}", json=body, timeout=120), "publish")
    try:
        vid = r.json()["data"]["uid"]
    except (ValueError, KeyError, TypeError):
        raise RuntimeError("publish: آپارات ویدیو را ثبت نکرد")
    set_thumbnail(web, vid, info)
    return f"https://www.aparat.com/v/{vid}"
