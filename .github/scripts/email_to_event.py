import base64
import json
import os
import re
import requests
from datetime import datetime, timezone, timedelta
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url="https://api.deepseek.com",
)

payload = json.loads(os.environ["EVENT_PAYLOAD"])
subject = payload.get("subject", "").replace("[Publish Event]", "").strip()
body = payload.get("body", "") or ""
attachments = payload.get("attachments", [])

print(f"DEBUG Issue Subject: {subject}")
print(f"DEBUG Raw Issue Body:\n{body}\n---")

hkt = timezone(timedelta(hours=8))
now_hkt = datetime.now(hkt)
date_str = now_hkt.strftime("%Y-%m-%d")
timestamp_str = now_hkt.strftime("%Y-%m-%d %H:%M:%S +0800")

slug = re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-") or f"event-{now_hkt.strftime('%H%M')}"
saved_images = []
img_dir = f"img/events/{date_str}-{slug}"

# 1A. Save base64 attachments (if triggered via workflow_dispatch / API)
if attachments:
    os.makedirs(img_dir, exist_ok=True)
    for idx, att in enumerate(attachments, start=1):
        name = att.get("name", f"image-{idx}.jpg")
        ext = os.path.splitext(name)[1].lower() or ".jpg"
        if ext in [".jpg", ".jpeg", ".png", ".webp"]:
            clean_name = f"photo-{idx}{ext}"
            filepath = os.path.join(img_dir, clean_name)
            with open(filepath, "wb") as f:
                f.write(base64.b64decode(att["contentBytes"]))
            saved_images.append(f"/{filepath}")

# 1B. Extract all GitHub-hosted image URLs from the Issue body (web & iOS app formats)
issue_img_urls = re.findall(
    r'https://(?:github\.com/user-attachments/assets|user-images\.githubusercontent\.com|private-user-images\.githubusercontent\.com)/[^\s"\')>]+',
    body,
)
# Deduplicate while preserving order
issue_img_urls = list(dict.fromkeys(issue_img_urls))
print(f"DEBUG Found image URLs: {issue_img_urls}")

if issue_img_urls:
    os.makedirs(img_dir, exist_ok=True)
    gh_token = os.environ.get("GITHUB_TOKEN", "")
    headers = {
        "User-Agent": "QuantsMeetup-Publisher",
        "Accept": "image/*,*/*;q=0.8",
    }
    if gh_token:
        headers["Authorization"] = f"token {gh_token}"

    for idx, url in enumerate(issue_img_urls, start=len(saved_images) + 1):
        try:
            resp = requests.get(url, headers=headers, timeout=20, allow_redirects=True)
            print(f"DEBUG Download {url} -> HTTP {resp.status_code} ({resp.headers.get('Content-Type')})")
            if resp.status_code == 200 and resp.content:
                content_type = resp.headers.get("Content-Type", "").lower()
                ext = ".png" if "png" in content_type else ".webp" if "webp" in content_type else ".jpg"
                clean_name = f"photo-{idx}{ext}"
                filepath = os.path.join(img_dir, clean_name)
                with open(filepath, "wb") as f:
                    f.write(resp.content)
                saved_images.append(f"/{filepath}")
            else:
                print(f"WARNING: Failed to download image (status {resp.status_code})")
        except Exception as e:
            print(f"ERROR downloading {url}: {e}")

# Remove raw GitHub image links from text so DeepSeek only sees clean notes
clean_body = re.sub(r'!\[.*?\]\(https://[^\s)]+\)', '', body)
clean_body = re.sub(r'<img[^>]+>', '', clean_body).strip()

hero_image_block = ""
if saved_images:
    hero_image_block = f"image:\n  path: {saved_images[0]}"

# 2. Format clean Chirpy Markdown via DeepSeek
system_prompt = (
    "You are the editorial assistant for Quants Meetup (www.quantsmeetup.com), "
    "a quantitative finance community across Hong Kong, Singapore, Tokyo, and Sydney. "
    "Output ONLY valid Jekyll Chirpy Markdown starting with --- YAML front matter. "
    "Never wrap your response in ```markdown code fences."
)

user_prompt = f"""
Convert these event notes into a Jekyll Chirpy event post.

Front matter rules (must be exact):
---
title: "{subject}"
date: {timestamp_str}
author: Quants Meetup
{hero_image_block}
---

Body rules:
- Use sharp, institutional language tailored to quantitative portfolio managers, researchers, and developers.
- Organize into clean sections: ## Overview, ## Speakers (if mentioned), ## Event Details (Date, Time, Venue), and ## Registration (link to [https://www.quantsmeetup.com/join-us/](https://www.quantsmeetup.com/join-us/) or any specific registration URL in the notes).
- Local images saved for this post: {saved_images}. If there are 2 or more images in that list, you MUST embed the additional images (from the 2nd image onward) inside a ## Gallery section using standard Markdown `![Event Photo](/img/events/...)` with their exact paths.

Event Title: {subject}
Event Notes:
{clean_body}
"""

response = client.chat.completions.create(
    model="deepseek-chat",
    messages=[
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ],
    temperature=0.3,
)

raw_text = response.choices[0].message.content.strip()
markdown_output = re.sub(r"^```(?:markdown|yaml)?\n|\n```$", "", raw_text)

os.makedirs("_posts", exist_ok=True)
post_path = f"_posts/{date_str}-{slug}.md"
with open(post_path, "w", encoding="utf-8") as f:
    f.write(markdown_output + "\n")

print(f"SUCCESS: Created {post_path} with {len(saved_images)} images: {saved_images}")
