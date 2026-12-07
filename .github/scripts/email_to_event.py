import base64
import json
import os
import re
from datetime import datetime, timezone, timedelta
from google import genai

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

payload = json.loads(os.environ["EVENT_PAYLOAD"])
subject = payload.get("subject", "").replace("[Publish Event]", "").strip()
body = payload.get("body", "")
attachments = payload.get("attachments", [])

hkt = timezone(timedelta(hours=8))
now_hkt = datetime.now(hkt)
date_str = now_hkt.strftime("%Y-%m-%d")
timestamp_str = now_hkt.strftime("%Y-%m-%d %H:%M:%S +0800")

slug = re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-") or f"event-{now_hkt.strftime('%H%M')}"
saved_images = []

# 1. Save any email attachments under img/events/
if attachments:
    img_dir = f"img/events/{date_str}-{slug}"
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

hero_image_block = ""
if saved_images:
    hero_image_block = f"image:\n  path: {saved_images[0]}"

# 2. Format clean Chirpy Markdown via Gemini
prompt = f"""
Convert this email into a Jekyll Chirpy event post for Quants Meetup (www.quantsmeetup.com).
Output ONLY valid Markdown starting with --- YAML front matter. No ```markdown fences.

Front matter rules:
---
title: "{subject}"
date: {timestamp_str}
author: Quants Meetup
{hero_image_block}
---

Body rules:
- Use sharp, institutional language tailored to quantitative portfolio managers, researchers, and developers in Asia.
- Organize into clean sections: ## Overview, ## Speakers (if mentioned), ## Event Details (Date, Time, Venue), and ## Registration (link to [https://www.quantsmeetup.com/join-us/](https://www.quantsmeetup.com/join-us/) or any specific registration URL in the email).
- If multiple images exist ({saved_images}), embed the remaining images neatly in a ## Gallery or speaker section using their exact /img/events/... paths.

Email Subject: {subject}
Email Content:
{body}
"""

response = client.models.generate_content(
    model="gemini-2.5-flash",
    contents=prompt,
)

markdown_output = re.sub(r"^```(?:markdown|yaml)?\n|\n```$", "", response.text.strip())

os.makedirs("_posts", exist_ok=True)
post_path = f"_posts/{date_str}-{slug}.md"
with open(post_path, "w", encoding="utf-8") as f:
    f.write(markdown_output + "\n")

print(f"Created {post_path} with {len(saved_images)} images under /img/events/.")
