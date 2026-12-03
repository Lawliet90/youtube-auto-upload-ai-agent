#!/usr/bin/env python3
"""Agent auto-upload YouTube: awasi satu folder, upload tiap video baru.

Alur per file video baru di folder watch:
    1. Generate metadata (judul, deskripsi, tag) — pakai LLM kalau
       LLM_API_KEY di-set, kalau tidak pakai nama file.
    2. Upload via upload.py (privacy default: private, aman dicek dulu).
    3. Pindah file ke done/ kalau sukses, failed/ kalau gagal.
    4. Catat semua kejadian ke upload_log.jsonl.

Cara pakai (sekali jalan, upload semua yang ada lalu keluar):
    python3 agent.py --watch-dir ./videos --once

Cara pakai (jalan terus, cek folder tiap 5 menit):
    python3 agent.py --watch-dir ./videos --interval 300

LLM metadata (opsional, OpenAI-compatible API):
    LLM_API_KEY=sk-... LLM_BASE_URL=https://api.openai.com/v1 \
    LLM_MODEL=gpt-4o-mini python3 agent.py --watch-dir ./videos --once

    Bisa juga pakai Mistral, Gemini (endpoint OpenAI-compatible), atau
    endpoint lokal. Tanpa API key, agent tetap jalan dengan metadata
    dari nama file.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

try:
    import requests
except ImportError:  # LLM opsional; upload tetap jalan tanpa requests
    requests = None

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
STATE_FILE = "agent_state.json"
LOG_FILE = "upload_log.jsonl"


def log_event(event):
    event["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S+07:00")
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    print(f"[{event['ts']}] {event.get('msg', event)}")


def load_state():
    if os.path.exists(STATE_FILE):
        return json.load(open(STATE_FILE))
    return {"done": [], "failed": []}


def save_state(state):
    json.dump(state, open(STATE_FILE, "w"), indent=2)


def clean_filename_title(path):
    """Judul darurat dari nama file: my-video_final.mp4 -> My Video Final."""
    name = os.path.splitext(os.path.basename(path))[0]
    name = name.replace("_", " ").replace("-", " ").strip()
    return " ".join(w.capitalize() for w in name.split())[:100] or "Untitled"


def generate_metadata_llm(video_path):
    """Minta LLM bikin judul + deskripsi + tag dari nama file.

    Mengembalikan dict {title, description, tags} atau None kalau
    gagal / tidak ada API key. Prompt-nya sengaja pendek dan ketat
    supaya output langsung bisa dipakai.
    """
    api_key = os.environ.get("LLM_API_KEY")
    if not api_key or requests is None:
        return None
    base_url = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")
    model = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    filename = os.path.basename(video_path)
    prompt = (
        "Kamu asisten YouTube. Buatkan metadata video dari nama file ini: "
        f'"{filename}". Balas HANYA JSON valid dengan key: '
        '"title" (maks 100 karakter, menarik, tanpa clickbait bohong), '
        '"description" (2-3 kalimat, bahasa Indonesia santai), '
        '"tags" (array 5-10 string, bahasa Indonesia/Inggris). '
        "Jangan tambah teks di luar JSON."
    )
    try:
        resp = requests.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
            },
            timeout=60,
        )
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"].strip()
        text = text.strip("`").removeprefix("json").strip()
        meta = json.loads(text)
        meta["title"] = meta["title"][:100]
        return meta
    except Exception as e:
        print(f"LLM gagal ({e}), pakai metadata dari nama file.")
        return None


def generate_metadata(video_path):
    """Metadata final: LLM dulu, fallback ke nama file."""
    meta = generate_metadata_llm(video_path)
    if meta:
        return meta
    return {
        "title": clean_filename_title(video_path),
        "description": "",
        "tags": [],
    }


def upload_one(video_path, privacy):
    """Upload satu file via upload.py, kembalikan dict hasil / None."""
    meta = generate_metadata(video_path)
    cmd = [
        sys.executable, "upload.py", video_path,
        "--title", meta["title"],
        "--description", meta.get("description", ""),
        "--tags", ",".join(meta.get("tags", [])),
        "--privacy", privacy,
        "--json",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if result.returncode != 0:
        print(result.stdout[-2000:])
        print(result.stderr[-2000:])
        return None
    # Baris terakhir stdout adalah JSON hasil (--json).
    for line in reversed(result.stdout.strip().splitlines()):
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return None


def process_file(video_path, args, state):
    """Proses satu file: upload, lalu pindah ke done/ atau failed/."""
    base = os.path.dirname(os.path.abspath(video_path))
    done_dir = os.path.join(base, "done")
    failed_dir = os.path.join(base, "failed")
    os.makedirs(done_dir, exist_ok=True)
    os.makedirs(failed_dir, exist_ok=True)

    log_event({"msg": f"Upload: {video_path}", "file": video_path})
    result = upload_one(video_path, args.privacy)
    dest_dir = done_dir if result else failed_dir
    dest = os.path.join(dest_dir, os.path.basename(video_path))
    shutil.move(video_path, dest)
    if result:
        state["done"].append(video_path)
        log_event({
            "msg": f"OK: {result['url']}",
            "file": video_path,
            "video_id": result["video_id"],
            "url": result["url"],
        })
    else:
        state["failed"].append(video_path)
        log_event({"msg": f"GAGAL: {video_path}", "file": video_path})
    save_state(state)


def scan_once(args, state):
    """Satu sapuan: upload semua video baru di watch-dir."""
    found = []
    for name in sorted(os.listdir(args.watch_dir)):
        path = os.path.join(args.watch_dir, name)
        if not os.path.isfile(path):
            continue
        if os.path.splitext(name)[1].lower() not in VIDEO_EXTS:
            continue
        if path in state["done"] or path in state["failed"]:
            continue
        found.append(path)
    for path in found:
        process_file(path, args, state)
    return len(found)


def main():
    parser = argparse.ArgumentParser(
        description="Agent auto-upload YouTube: awasi folder, upload video baru."
    )
    parser.add_argument("--watch-dir", default="./videos",
                        help="Folder yang diawasi (default: ./videos)")
    parser.add_argument("--interval", type=int, default=300,
                        help="Jeda antar sapuan dalam detik (default: 300)")
    parser.add_argument("--once", action="store_true",
                        help="Satu sapuan saja lalu keluar")
    parser.add_argument("--privacy", default="private",
                        choices=["public", "unlisted", "private"],
                        help="Visibilitas video (default: private)")
    args = parser.parse_args()

    os.makedirs(args.watch_dir, exist_ok=True)
    state = load_state()
    log_event({"msg": f"Agent mulai. Watch: {args.watch_dir}, privacy: {args.privacy}"})
    while True:
        n = scan_once(args, state)
        if n:
            log_event({"msg": f"Sapuan selesai: {n} video diproses."})
        if args.once:
            break
        time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
