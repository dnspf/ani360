sudo apt install -y ffmpeg python3-venv
curl -fsSL https://deno.land/install.sh | sh   # بعدش ترمینال را دوباره باز کنید
cd ~/OtherProjects/anima
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
nano .env
python app.py
