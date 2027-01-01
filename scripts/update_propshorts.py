import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path


CHANNEL_HANDLE = "@Thewaypropindia"
SHARED_VIDEO_ID = "pmDqLPpS6Ew"
ATOM_NAMESPACE = "{http://www.w3.org/2005/Atom}"
YOUTUBE_NAMESPACE = "{http://www.youtube.com/xml/schemas/2015}"
OUTPUT_PATH = Path("propshorts/videos.json")


def fetch(url, accept):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0", "Accept": accept},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


def resolve_channel_id():
    handle = urllib.parse.quote(CHANNEL_HANDLE.lstrip("@"), safe="")
    page = fetch(f"https://www.youtube.com/@{handle}", "text/html").decode(
        "utf-8", errors="replace"
    )
    match = re.search(r'"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"', page)
    if not match:
        match = re.search(
            r'<meta[^>]+itemprop=["\']channelId["\'][^>]+content=["\']'
            r'(UC[A-Za-z0-9_-]{22})["\']',
            page,
        )
    if not match:
        raise RuntimeError(f"Could not find a channel ID for {CHANNEL_HANDLE}")
    return match.group(1)


def get_videos(channel_id):
    feed_url = "https://www.youtube.com/feeds/videos.xml?" + urllib.parse.urlencode(
        {"channel_id": channel_id}
    )
    feed = ET.fromstring(fetch(feed_url, "application/atom+xml"))
    videos = []
    seen_ids = set()
    for entry in feed.findall(f"{ATOM_NAMESPACE}entry"):
        video_id = entry.findtext(f"{YOUTUBE_NAMESPACE}videoId")
        title = entry.findtext(f"{ATOM_NAMESPACE}title")
        published = entry.findtext(f"{ATOM_NAMESPACE}published")
        if not video_id or not title or video_id in seen_ids:
            continue
        seen_ids.add(video_id)
        videos.append(
            {
                "video_id": video_id,
                "title": title,
                "published": published or "",
                "video_url": f"https://www.youtube.com/watch?v={video_id}",
            }
        )

    if SHARED_VIDEO_ID not in seen_ids:
        videos.append(
            {
                "video_id": SHARED_VIDEO_ID,
                "title": "The Way Prop India Reel",
                "published": "",
                "video_url": f"https://www.youtube.com/shorts/{SHARED_VIDEO_ID}",
            }
        )
    return videos


def main():
    channel_id = resolve_channel_id()
    playlist_id = "UU" + channel_id[2:]
    data = {
        "channel_handle": CHANNEL_HANDLE,
        "channel_id": channel_id,
        "playlist_url": (
            "https://www.youtube.com/embed/videoseries?"
            + urllib.parse.urlencode({"list": playlist_id})
        ),
        "videos": get_videos(channel_id),
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
