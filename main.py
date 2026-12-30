
import streamlit as st
import streamlit.components.v1 as components
import subprocess
from pathlib import Path
import re
import math
import sys
import os
import shutil
import json
import base64
import urllib.request
import urllib.error
import csv
import io
import zipfile
import tempfile
import hashlib
import unicodedata
from difflib import SequenceMatcher
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
from yt_dlp import YoutubeDL
from urllib.parse import urlparse

st.set_page_config(
    page_title="Shorts Builder",
    page_icon="🎬",
    layout="wide"
)

FFMPEG_PATH = os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg") or "ffmpeg"
FFPROBE_PATH = os.environ.get("FFPROBE_PATH") or shutil.which("ffprobe") or "ffprobe"

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_VISION_MODEL = "qwen2.5vl:7b"
OLLAMA_TEXT_MODEL = "qwen2.5:7b"
WHISPER_MODEL_SIZE = "small"

OUTPUT_FOLDER = Path("outputs").resolve()
DOWNLOAD_FOLDER = OUTPUT_FOLDER / "downloads"

OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)
DOWNLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

# Self-contained draggable peak timeline component. The HTML is generated
# from this file at runtime, so the user only needs to keep main.py.
PEAK_COMPONENT_DIR = OUTPUT_FOLDER / "_peak_timeline_component"
PEAK_COMPONENT_DIR.mkdir(parents=True, exist_ok=True)
PEAK_COMPONENT_HTML = r"""<!doctype html>
<html><head><meta charset="utf-8"><style>
*{box-sizing:border-box}body{margin:0;font-family:Arial,sans-serif;color:var(--text,#222)}
.wrap{padding:10px 8px 8px}.labels{display:flex;justify-content:space-between;font-size:12px;color:#6b7280;margin:0 8px 5px}
.track-wrap{position:relative;height:54px;margin:0 10px 2px;touch-action:none;user-select:none}
.track{position:absolute;left:0;right:0;top:23px;height:8px;border-radius:8px;background:#aeb5bf}
.selected{position:absolute;top:23px;height:8px;background:#2878bd;border-radius:8px;pointer-events:none}
.handle{position:absolute;top:11px;width:18px;height:32px;transform:translateX(-50%);border:2px solid white;border-radius:6px;background:#2878bd;box-shadow:0 1px 5px #555;cursor:ew-resize;z-index:5;touch-action:none}
.handle:after{content:"";position:absolute;left:6px;top:7px;width:2px;height:14px;background:white;border-radius:2px;box-shadow:3px 0 0 white}
.marker{position:absolute;top:0;width:16px;height:51px;transform:translateX(-50%);cursor:ew-resize;touch-action:none;display:flex;align-items:flex-start;justify-content:center;z-index:4}
.marker:before{content:"";width:4px;height:42px;border-radius:3px;background:#e4572e;box-shadow:0 0 0 2px rgba(228,87,46,.14)}
.marker:after{content:"";position:absolute;top:0;width:10px;height:10px;border-radius:50%;background:#e4572e;border:2px solid white;box-shadow:0 1px 4px #555}
.marker.locked{cursor:pointer}.lock-control{display:flex;justify-content:flex-end;margin:0 8px 4px}.lock-control button{font:inherit;font-size:12px;padding:4px 9px;border:1px solid #9ca3af;border-radius:5px;background:transparent;color:inherit;cursor:pointer}.marker.active:before{background:#f0a020}.marker.active:after{background:#f0a020}
.readout{font-size:13px;margin:7px 8px 0;min-height:18px}.help{font-size:12px;color:#6b7280;margin:4px 8px 0}
</style></head><body>
<div class="wrap">
 <div class="lock-control"><button type="button" id="peakLock" aria-pressed="true">🔒 Peaks locked</button></div>
 <div class="labels"><span id="startLabel">START 00:00</span><span id="endLabel">END 00:30</span></div>
 <div class="track-wrap" id="area">
  <div class="track"></div><div class="selected" id="selected"></div>
  <div class="handle" id="startHandle" title="Drag to change START"></div>
  <div class="handle" id="endHandle" title="Drag to change END"></div>
 </div>
 <div class="labels"><span>00:00</span><span id="durationLabel">00:00</span></div>
 <div class="readout" id="readout">Blue handles set START and END. Orange markers show AI peaks.</div>
 <div class="help">Drag the blue handles to select the Short. Click a peak to frame a Short around it. Unlock peaks to drag and adjust them.</div>
</div>
<script>
(function(){
 const area=document.getElementById('area'), selected=document.getElementById('selected');
 const startHandle=document.getElementById('startHandle'), endHandle=document.getElementById('endHandle');
 const readout=document.getElementById('readout'), peakLock=document.getElementById('peakLock');
 let peaksLocked=true;
 function updateLock(){peakLock.textContent=peaksLocked?'🔒 Peaks locked':'🔓 Peaks unlocked';peakLock.setAttribute('aria-pressed',String(peaksLocked));markers.forEach(m=>m.classList.toggle('locked',peaksLocked));}
 peakLock.addEventListener('click',()=>{peaksLocked=!peaksLocked;updateLock();});
 let duration=1, step=.1, preferred=30, start=0, end=1, peaks=[], markers=[];
 let dragging=null, pointerStart=0, moved=false;
 const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
 function fmt(v){v=Math.max(0,Math.round(v));let h=Math.floor(v/3600),m=Math.floor((v%3600)/60),s=v%60;return h?String(h).padStart(2,'0')+':'+String(m).padStart(2,'0')+':'+String(s).padStart(2,'0'):String(m).padStart(2,'0')+':'+String(s).padStart(2,'0');}
 function snap(v){return clamp(Math.round(v/step)*step,0,duration);}
 function position(v){return (clamp(v,0,duration)/duration)*100;}
 function draw(){
  const left=position(start), right=position(end);
  selected.style.left=left+'%';selected.style.width=Math.max(0,right-left)+'%';
  startHandle.style.left=left+'%';endHandle.style.left=right+'%';
  document.getElementById('startLabel').textContent='START '+fmt(start);
  document.getElementById('endLabel').textContent='END '+fmt(end);
  document.getElementById('durationLabel').textContent=fmt(duration);
  peaks.forEach((p,i)=>{if(markers[i]){markers[i].style.left=position(p.peak_time)+'%';markers[i].title='Peak '+(i+1)+' · '+fmt(p.peak_time);}});
 }
 function send(action, peakIndex){
  const payload={start:start,end:end,peaks:peaks.map(p=>{const q={...p};delete q._i;return q;}),action:action||'range',peak_index:peakIndex,event_id:Date.now()+Math.random()};
  window.parent.postMessage({isStreamlitMessage:true,type:'streamlit:setComponentValue',value:payload,dataType:'json'},'*');
 }
 function xTime(clientX){const r=area.getBoundingClientRect();return snap(clamp((clientX-r.left)/r.width,0,1)*duration);}
 function begin(kind,index,e){e.preventDefault();e.stopPropagation();dragging={kind:kind,index:index,locked:kind==='peak'&&peaksLocked};pointerStart=e.clientX;moved=false;try{e.currentTarget.setPointerCapture(e.pointerId);}catch(_){}if(kind==='peak'&&markers[index])markers[index].classList.add('active');}
 function move(e){if(!dragging)return;const t=xTime(e.clientX);if(dragging.locked)return;if(Math.abs(e.clientX-pointerStart)>2)moved=true;
  if(dragging.kind==='start')start=clamp(t,0,Math.max(0,end-step));
  else if(dragging.kind==='end')end=clamp(t,Math.min(duration,start+step),duration);
  else peaks[dragging.index].peak_time=clamp(t,0,duration);
  draw();
  if(dragging.kind==='peak')readout.textContent='Peak '+(dragging.index+1)+' · '+fmt(peaks[dragging.index].peak_time);
  else readout.textContent='Start '+fmt(start)+' · End '+fmt(end)+' · Length '+fmt(end-start);
 }
 function finish(){if(!dragging)return;const d=dragging;dragging=null;if(d.kind==='peak'&&markers[d.index])markers[d.index].classList.remove('active');
  if(d.kind==='peak'&&(d.locked||!moved)){const peak=peaks[d.index].peak_time;const length=Math.min(preferred,duration);start=clamp(peak-length*.30,0,Math.max(0,duration-length));end=Math.min(duration,start+length);draw();readout.textContent='Short range framed around Peak '+(d.index+1)+'.';send('peak_select',d.index);}
  else {readout.textContent='Selection updated · '+fmt(start)+' – '+fmt(end);send(d.kind==='peak'?'peak_move':'range',d.index);}
 }
 function bindHandle(node,kind){node.addEventListener('pointerdown',e=>begin(kind,-1,e));}
 bindHandle(startHandle,'start');bindHandle(endHandle,'end');
 window.addEventListener('pointermove',move);window.addEventListener('pointerup',finish);window.addEventListener('pointercancel',finish);
 function render(args){
  duration=Math.max(.1,Number(args.duration)||1);step=Math.max(.01,Number(args.step)||.1);preferred=Math.max(step,Number(args.preferred_duration)||30);
  start=clamp(Number(args.start)||0,0,duration);end=clamp(Number(args.end)||Math.min(preferred,duration),0,duration);
  if(end<=start)end=Math.min(duration,start+step);
  peaks=Array.isArray(args.peaks)?args.peaks.map((p,i)=>({...p,peak_time:clamp(Number(p.peak_time)||0,0,duration),_i:i})):[];
  area.querySelectorAll('.marker').forEach(n=>n.remove());markers=[];
  peaks.forEach((p,i)=>{const m=document.createElement('div');m.className='marker';m.dataset.index=i;m.addEventListener('pointerdown',e=>begin('peak',i,e));area.appendChild(m);markers.push(m);});
  updateLock();draw();
  if(!peaks.length)readout.textContent='No AI peaks detected yet. Click “Detect Peak Moments” below.';
 }
 window.addEventListener('message',e=>{if(e.data&&e.data.type==='streamlit:render')render(e.data.args||{});});
 window.parent.postMessage({isStreamlitMessage:true,type:'streamlit:componentReady',apiVersion:1},'*');
})();
</script></body></html>"""
(PEAK_COMPONENT_DIR / "index.html").write_text(PEAK_COMPONENT_HTML, encoding="utf-8")
manual_timeline_component = components.declare_component(
    "shorts_builder_manual_timeline", path=str(PEAK_COMPONENT_DIR)
)

# One shared Streamlit row: all three native title elements have identical
# typography and are rendered at the top of their respective columns.
video_col, mode_col, audio_col = st.columns([1.15, 1.45, 1.0], gap="medium")
with video_col:
    st.title("Shorts Builder")
    st.subheader("Automatic and Manual Shorts Creation")
with mode_col:
    st.title("Short Creation Mode")
with audio_col:
    st.title("Audio Settings")


# =========================================================
# SESSION STATE
# =========================================================

DEFAULTS = {
    "prepared_video": None,
    "video_duration": 0.0,
    "safe_name": "",
    "thumbnail_frames": [],
    "manual_clips": [],
    "clip_counter": 0,
    "processing_complete": False,
    "manual_peak_moments": [],
    "manual_peak_preview_index": 0
}

for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value
st.session_state["_shorts_rendered_this_run"] = False


# =========================================================
# GENERAL FUNCTIONS
# =========================================================

def run_command(command, cwd=None):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd
    )

    if result.returncode != 0:
        error_details = (
            (result.stderr or "") + "\n" +
            (result.stdout or "")
        ).strip()

        raise RuntimeError(
            error_details[-10000:] or
            f"Command failed with exit code {result.returncode}"
        )

    return result


def call_ollama(model, prompt, images=None, timeout=600):
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.2,
            "num_predict": 3000,
            "num_ctx": 8192
        }
    }

    if images:
        payload["images"] = images

    request_data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        OLLAMA_URL,
        data=request_data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout
        ) as response:
            result = json.loads(
                response.read().decode("utf-8")
            )

    except urllib.error.HTTPError as error:
        details = error.read().decode(
            "utf-8",
            errors="replace"
        )
        raise RuntimeError(
            f"Ollama HTTP error {error.code}: {details}"
        )

    except urllib.error.URLError as error:
        raise RuntimeError(
            "Could not connect to Ollama. "
            "Make sure Ollama is running. " + str(error)
        )

    generated_text = result.get("response", "").strip()

    try:
        return json.loads(generated_text)
    except json.JSONDecodeError:
        raise RuntimeError(
            "AI returned invalid JSON:\n" + generated_text
        )


def check_ollama_models():
    request = urllib.request.Request(
        "http://localhost:11434/api/tags",
        method="GET"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=15
        ) as response:
            result = json.loads(
                response.read().decode("utf-8")
            )
    except Exception as error:
        raise RuntimeError(
            "Ollama is not responding. Open Ollama and try again.\n"
            + str(error)
        )

    installed_models = {
        model.get("name", "")
        for model in result.get("models", [])
    }

    missing = [
        model for model in [
            OLLAMA_VISION_MODEL,
            OLLAMA_TEXT_MODEL
        ]
        if model not in installed_models
    ]

    if missing:
        raise RuntimeError(
            "Missing Ollama models:\n" + "\n".join(missing)
        )


def get_video_duration(video_path):
    result = run_command([
        FFPROBE_PATH,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(Path(video_path).resolve())
    ])

    return float(result.stdout.strip())


def download_youtube_video(
    url,
    download_quality="Best Available (max 1080p)"
):
    parsed_url = urlparse(url.strip())
    hostname = (parsed_url.hostname or "").lower()

    allowed_domains = {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
        "www.youtube-nocookie.com"
    }

    if parsed_url.scheme not in ("http", "https"):
        raise RuntimeError("Please enter a valid YouTube URL.")

    if hostname not in allowed_domains:
        raise RuntimeError("Please enter a YouTube video URL.")

    quality_heights = {
        "1080p": 1080,
        "720p": 720,
        "480p": 480,
        "360p": 360,
    }
    if (
        download_quality != "Best Available (max 1080p)"
        and download_quality not in quality_heights
    ):
        raise RuntimeError(
            f"Unsupported YouTube download quality: {download_quality}"
        )

    def usable_format(item):
        return (
            item.get("format_id") is not None
            and bool(item.get("url"))
            and not item.get("has_drm", False)
        )

    def has_video(item):
        return item.get("vcodec") not in (None, "none")

    def has_audio(item):
        return item.get("acodec") not in (None, "none")

    def numeric(item, key):
        try:
            return float(item.get(key) or 0)
        except (TypeError, ValueError):
            return 0.0

    def video_rank(item):
        # Prefer compatible MP4/AVC streams when quality is otherwise similar.
        ext_preference = 1 if item.get("ext") == "mp4" else 0
        codec = str(item.get("vcodec") or "").lower()
        avc_preference = 1 if codec.startswith("avc1") else 0
        return (
            numeric(item, "height"),
            numeric(item, "fps"),
            numeric(item, "tbr"),
            avc_preference,
            ext_preference,
        )

    def audio_rank(item):
        return (
            numeric(item, "abr"),
            numeric(item, "asr"),
            numeric(item, "tbr"),
            1 if item.get("ext") == "m4a" else 0,
        )

    ydl_options = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "remote_components": ["ejs:github"],
        "ffmpeg_location": str(Path(FFMPEG_PATH).resolve().parent),
        "outtmpl": str(
            DOWNLOAD_FOLDER / "%(title).100B [%(id)s].%(ext)s"
        ),
        "merge_output_format": "mp4",
        "overwrites": True,
    }

    try:
        # Extract once, then pass this exact extracted result to yt-dlp's
        # download processor. This avoids a second YouTube extraction that
        # can return a different format table for the same video.
        with YoutubeDL(ydl_options) as ydl:
            try:
                video_info = ydl.extract_info(
                    url.strip(),
                    download=False
                )
            except Exception as error:
                raise RuntimeError(str(error)) from error

            if not isinstance(video_info, dict):
                raise RuntimeError(
                    "YouTube did not return usable video information."
                )

            formats = [
                item for item in (video_info.get("formats") or [])
                if usable_format(item)
            ]

            video_formats = [
                item for item in formats
                if has_video(item)
                and item.get("height")
                and int(item["height"]) <= 1080
            ]

            available_heights = sorted(
                {
                    int(item["height"])
                    for item in video_formats
                },
                reverse=True
            )

            if download_quality == "Best Available (max 1080p)":
                target_height = (
                    max(available_heights)
                    if available_heights
                    else None
                )
            else:
                target_height = quality_heights[download_quality]

            if (
                target_height is None
                or target_height not in available_heights
            ):
                available_text = (
                    ", ".join(
                        f"{height}p" for height in available_heights
                    )
                    if available_heights
                    else "No downloadable video formats up to 1080p were found"
                )
                requested_text = (
                    "Best Available (max 1080p)"
                    if download_quality == "Best Available (max 1080p)"
                    else download_quality
                )
                raise RuntimeError(
                    f"The selected quality ({requested_text}) is not available "
                    f"for this video. Downloadable resolutions up to 1080p: "
                    f"{available_text}. Choose one of the available resolutions."
                )

            target_video_only = [
                item for item in video_formats
                if int(item["height"]) == target_height
                and not has_audio(item)
            ]
            target_progressive = [
                item for item in video_formats
                if int(item["height"]) == target_height
                and has_audio(item)
            ]
            audio_only_formats = [
                item for item in formats
                if has_audio(item) and not has_video(item)
            ]

            selected_video = (
                max(target_video_only, key=video_rank)
                if target_video_only
                else None
            )
            selected_audio = (
                max(audio_only_formats, key=audio_rank)
                if audio_only_formats
                else None
            )
            selected_progressive = (
                max(target_progressive, key=video_rank)
                if target_progressive
                else None
            )

            if selected_video is not None and selected_audio is not None:
                format_selector = (
                    f"{selected_video['format_id']}+"
                    f"{selected_audio['format_id']}"
                )
            elif selected_progressive is not None:
                format_selector = str(
                    selected_progressive["format_id"]
                )
            else:
                raise RuntimeError(
                    f"YouTube exposed {target_height}p video, but did not expose "
                    "a usable audio/video combination at that resolution. "
                    "The app will not silently download a lower resolution."
                )

            # Select the exact formats found in this same extraction result.
            # No second URL extraction and no fallback to a lower resolution.
            ydl.params["format"] = format_selector
            ydl.params["merge_output_format"] = "mp4"
            # YoutubeDL compiles and caches the format selector during
            # initialization. Updating params alone does not replace it.
            ydl.format_selector = ydl.build_format_selector(format_selector)

            try:
                downloaded_info = ydl.process_ie_result(
                    video_info,
                    download=True
                )
            except Exception as error:
                details = str(error)
                lowered = details.lower()
                if (
                    "requested format is not available" in lowered
                    or "format is not available" in lowered
                ):
                    raise RuntimeError(
                        "yt-dlp found the selected formats during extraction, "
                        "but could not download those exact formats in the same "
                        "session. No lower resolution was selected. "
                        f"Selected format IDs: {format_selector}. "
                        f"Details: {details}"
                    ) from error
                raise RuntimeError(details) from error

            # yt-dlp updates filepath after merging/post-processing. Check
            # the returned info and requested-download records first.
            possible_paths = []
            if isinstance(downloaded_info, dict):
                for key in ("filepath", "_filename"):
                    value = downloaded_info.get(key)
                    if value:
                        possible_paths.append(Path(value))

                for requested in downloaded_info.get(
                    "requested_downloads", []
                ):
                    if isinstance(requested, dict):
                        for key in ("filepath", "_filename"):
                            value = requested.get(key)
                            if value:
                                possible_paths.append(Path(value))

            video_id = str(video_info.get("id") or "").strip()
            if video_id:
                possible_paths.extend(
                    path for path in DOWNLOAD_FOLDER.iterdir()
                    if path.is_file() and f"[{video_id}]" in path.name
                )

            for possible_path in possible_paths:
                try:
                    resolved_path = possible_path.expanduser().resolve()
                    if resolved_path.is_file():
                        return resolved_path
                except (OSError, RuntimeError):
                    continue

            raise RuntimeError(
                "yt-dlp completed the download but the final video file "
                "could not be located in the downloads folder."
            )

    except Exception as exc:
        error_details = str(exc)
        lowered_error = error_details.lower()

        if (
            "sign in to confirm" in lowered_error
            or "not a bot" in lowered_error
        ):
            extra_help = (
                "\n\nYouTube requires authentication or rejected this request. "
                "This public version does not access browser sessions. "
                "Use a video file you have permission to process."
            )
        elif (
            "requested format is not available" in lowered_error
            or "no video formats found" in lowered_error
        ):
            extra_help = (
                "\n\nThe requested resolution was not silently changed. "
                "The diagnostic above includes the selected format IDs."
            )
        else:
            extra_help = ""

        raise RuntimeError(
            f"YouTube download failed for quality '{download_quality}':\n"
            + error_details[-10000:]
            + extra_help
        ) from exc



def safe_filename(value):
    return re.sub(r"[^a-zA-Z0-9_-]", "_", value)


def format_time(seconds):
    """Format seconds as MM:SS.s (or HH:MM:SS.s for long videos)."""
    total_tenths = max(0, int(round(float(seconds) * 10)))
    whole_seconds, tenths = divmod(total_tenths, 10)
    minutes, seconds_part = divmod(whole_seconds, 60)
    hours, minutes = divmod(minutes, 60)

    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds_part:02d}.{tenths}"
    return f"{minutes:02d}:{seconds_part:02d}.{tenths}"


def parse_time(value):
    """Convert MM:SS.s or HH:MM:SS.s to seconds."""
    parts = str(value).strip().split(":")
    if len(parts) == 2:
        minutes = int(parts[0])
        seconds = float(parts[1])
        return minutes * 60 + seconds
    if len(parts) == 3:
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds = float(parts[2])
        return hours * 3600 + minutes * 60 + seconds
    raise ValueError(f"Invalid time value: {value}")


def build_time_options(duration):
    """Create readable time labels for Streamlit's dual-handle range slider."""
    duration = max(0.0, float(duration))

    # Keep the slider responsive on long videos while retaining 0.1s precision
    # for the shorter videos normally used to create Shorts.
    if duration <= 15 * 60:
        step_tenths = 1       # 0.1 second
    elif duration <= 60 * 60:
        step_tenths = 5       # 0.5 second
    else:
        step_tenths = 10      # 1 second

    final_tenths = int(round(duration * 10))
    values = list(range(0, final_tenths + 1, step_tenths))
    if not values or values[-1] != final_tenths:
        values.append(final_tenths)

    return [format_time(value / 10) for value in values], step_tenths / 10


def snap_time(seconds, step):
    """Snap a time to the active timeline resolution."""
    seconds = max(0.0, float(seconds))
    if step <= 0:
        return seconds
    return round(round(seconds / step) * step, 1)


# =========================================================
# VIDEO THUMBNAILS FOR MANUAL MODE
# =========================================================

def extract_timeline_thumbnails(video_path, duration, output_folder):
    thumbnail_folder = output_folder / "timeline_thumbnails"
    thumbnail_folder.mkdir(parents=True, exist_ok=True)

    for old_file in thumbnail_folder.glob("*.jpg"):
        old_file.unlink()

    # Keep the timeline reasonably sized for long videos.
    interval = max(3.0, duration / 60.0)

    timestamps = []
    current = 0.0

    while current < duration:
        timestamps.append(round(current, 2))
        current += interval

    if not timestamps:
        timestamps = [0.0]

    progress = st.progress(0)
    frames = []

    for index, timestamp in enumerate(timestamps):
        output_path = thumbnail_folder / f"thumb_{index:04}.jpg"

        run_command([
            FFMPEG_PATH,
            "-y",
            "-ss", str(timestamp),
            "-i", str(Path(video_path).resolve()),
            "-frames:v", "1",
            "-vf", "scale=320:-2",
            "-q:v", "5",
            str(output_path)
        ])

        if output_path.exists():
            frames.append({
                "time": timestamp,
                "path": output_path
            })

        progress.progress((index + 1) / len(timestamps))

    return frames


# =========================================================
# VIDEO FRAME ANALYSIS
# =========================================================

def extract_video_frames(video_path, duration, output_folder):
    frame_folder = output_folder / "analysis_frames"
    frame_folder.mkdir(parents=True, exist_ok=True)

    for old_frame in frame_folder.glob("frame_*.jpg"):
        old_frame.unlink()

    interval = max(2.0, min(3.0, duration / 100.0))
    frame_rate = 1.0 / interval

    command = [
        FFMPEG_PATH,
        "-y",
        "-i", str(Path(video_path).resolve()),
        "-vf", f"fps={frame_rate:.8f},scale=768:-2",
        "-q:v", "4",
        str(frame_folder / "frame_%05d.jpg")
    ]

    run_command(command)

    frame_paths = sorted(frame_folder.glob("frame_*.jpg"))

    if not frame_paths:
        raise RuntimeError("FFmpeg could not extract video frames.")

    return [
        {
            "path": path,
            "time": round(index * interval, 2)
        }
        for index, path in enumerate(frame_paths)
    ]




def analyze_frame_batch(frames):
    images = []
    timestamps = []

    for frame in frames:
        with open(frame["path"], "rb") as image_file:
            images.append(
                base64.b64encode(
                    image_file.read()
                ).decode("utf-8")
            )

        timestamps.append(round(frame["time"], 2))

    prompt = f"""
    You are a peak-moment detector, not a video identity or metadata analyst.
    You receive {len(frames)} chronological frames at timestamps {json.dumps(timestamps)}.
    For each frame describe ONLY the visible action, change, reaction or possible payoff
    that can help find a compelling Short. Do not identify the work, source, creator,
    people, clothing, place, brand, logos, subtitles or genre. Do not guess unseen
    movement, dialogue, audio or intent. Ordinary/static frames get low scores.
    A score of 7-10 requires specific visible evidence of an engaging change or payoff.
    Use 1-3 ordinary, 4-5 mild, 6 noticeable, 7 strong, 8 very strong, 9 exceptional, 10 outstanding.
    Return JSON only, exactly {len(frames)} entries in order:
    {{"frames":[{{"description":"brief visible action only","highlight_score":1,
    "event_type":"ordinary or action/reaction/reveal etc.",
    "event_evidence":"specific peak-relevant visual evidence or none"}}]}}
    """

    try:
        result = call_ollama(
            OLLAMA_VISION_MODEL,
            prompt,
            images=images,
            timeout=600
        )

        analyzed = result.get("frames", [])

        if not isinstance(analyzed, list) or len(analyzed) != len(frames):
            raise RuntimeError("Incomplete visual frame response.")

        output = []

        for index, item in enumerate(analyzed):
            description = str(item.get("description", "")).strip()

            if not description:
                raise RuntimeError("Missing frame description.")

            try:
                score = int(item.get("highlight_score", 1))
            except (TypeError, ValueError):
                score = 1

            output.append({
                "time": timestamps[index],
                "description": description,
                "highlight_score": max(1, min(10, score)),
                "event_type": str(item.get("event_type", "other")),
                "event_evidence": str(item.get("event_evidence", "")),
                "on_screen_text": [
                    str(value).strip() for value in item.get("on_screen_text", [])
                    if str(value).strip()
                ][:8] if isinstance(item.get("on_screen_text", []), list) else [],
                "visible_identifiers": [
                    str(value).strip() for value in item.get("visible_identifiers", [])
                    if str(value).strip()
                ][:8] if isinstance(item.get("visible_identifiers", []), list) else []
            })

        return output

    except Exception as error:
        if len(frames) == 1:
            raise RuntimeError(
                f"Vision analysis failed at {timestamps[0]}s: {error}"
            )

        st.warning(
            "Retrying an incomplete visual batch frame by frame."
        )

        output = []
        for frame in frames:
            output.extend(analyze_frame_batch([frame]))

        return output


def analyze_video_frames(frames):
    all_analysis = []
    batch_size = 2

    progress = st.progress(0)
    status = st.empty()

    total_batches = math.ceil(len(frames) / batch_size)

    for batch_index in range(total_batches):
        batch = frames[
            batch_index * batch_size:
            (batch_index + 1) * batch_size
        ]

        status.write(
            f"Visual analysis: batch {batch_index + 1} of {total_batches}"
        )

        all_analysis.extend(analyze_frame_batch(batch))
        progress.progress((batch_index + 1) / total_batches)

    status.success("Visual analysis completed.")
    return all_analysis


# =========================================================
# AUDIO TRANSCRIPTION (optional faster-whisper dependency)
# =========================================================

@st.cache_resource(show_spinner=False)
def load_whisper_model():
    """Load one local Whisper model and reuse it across Streamlit reruns."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "Speech transcription is unavailable because faster-whisper is not installed. "
            "Install it with: python -m pip install faster-whisper"
        ) from exc

    return WhisperModel(
        WHISPER_MODEL_SIZE,
        device="cpu",
        compute_type="int8"
    )


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def transcribe_video_audio(video_path, output_folder):
    """Transcribe speech with timestamps; cache by file content, never filename."""
    video_path = Path(video_path).resolve()
    fingerprint = file_sha256(video_path)
    cache_folder = Path(output_folder) / "audio_transcripts"
    cache_folder.mkdir(parents=True, exist_ok=True)
    cache_path = cache_folder / f"{fingerprint}.json"

    if cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and isinstance(cached.get("segments"), list):
                cached["cache_hit"] = True
                return cached
        except (OSError, json.JSONDecodeError):
            pass

    audio_path = cache_folder / f"{fingerprint}.wav"
    if not audio_path.is_file():
        try:
            run_command([
                FFMPEG_PATH, "-y", "-i", str(video_path),
                "-vn", "-ac", "1", "-ar", "16000",
                "-c:a", "pcm_s16le", str(audio_path)
            ])
        except Exception as exc:
            message = str(exc).lower()
            if "does not contain any stream" in message or "matches no streams" in message or "output file is empty" in message:
                return {
                    "status": "no_audio", "language": "", "segments": [],
                    "text": "", "cache_hit": False
                }
            raise RuntimeError(f"Could not extract audio for transcription: {exc}") from exc

    if not audio_path.is_file() or audio_path.stat().st_size < 1024:
        return {
            "status": "no_audio", "language": "", "segments": [],
            "text": "", "cache_hit": False
        }

    model = load_whisper_model()
    segments_iter, info = model.transcribe(
        str(audio_path),
        beam_size=5,
        vad_filter=True,
        word_timestamps=False
    )

    segments = []
    text_parts = []
    for segment in segments_iter:
        spoken = str(segment.text or "").strip()
        no_speech_probability = float(getattr(segment, "no_speech_prob", 0.0) or 0.0)
        average_log_probability = float(getattr(segment, "avg_logprob", 0.0) or 0.0)
        if not spoken or no_speech_probability > 0.65 or average_log_probability < -1.0:
            continue
        item = {
            "start": round(float(segment.start), 2),
            "end": round(float(segment.end), 2),
            "text": spoken[:1200],
            "no_speech_probability": round(no_speech_probability, 3)
        }
        segments.append(item)
        text_parts.append(spoken)

    result = {
        "status": "success",
        "language": str(getattr(info, "language", "") or "unknown"),
        "language_probability": round(float(getattr(info, "language_probability", 0.0) or 0.0), 3),
        "segments": segments,
        "text": " ".join(text_parts)[:50000],
        "cache_hit": False
    }
    cache_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    return result


def transcript_for_range(transcript, start, duration, max_chars=9000):
    """Return only transcript segments that overlap a selected Short."""
    if not isinstance(transcript, dict):
        return {"status": "unavailable", "language": "", "segments": [], "text": ""}
    clip_start = float(start)
    clip_end = clip_start + float(duration)
    segments = [
        item for item in transcript.get("segments", [])
        if float(item.get("end", 0)) >= clip_start
        and float(item.get("start", 0)) <= clip_end
    ]
    relative = [
        {
            "start": round(max(0.0, float(item["start"]) - clip_start), 2),
            "end": round(max(0.0, min(float(duration), float(item["end"]) - clip_start)), 2),
            "text": str(item.get("text", ""))
        }
        for item in segments
    ]
    spoken = " ".join(item["text"] for item in relative)
    return {
        "status": transcript.get("status", "unavailable"),
        "language": transcript.get("language", ""),
        "segments": relative,
        "text": spoken[:max_chars]
    }


# =========================================================
# AUTOMATIC PEAK DETECTION
# =========================================================

def detect_peak_moments(video_analysis, duration, clip_length, audio_context=None):
    """Analyze overlapping chronological context windows before merging events."""
    if not video_analysis:
        raise RuntimeError("No visual analysis is available.")
    window_seconds = 90.0
    overlap_seconds = max(15.0, min(30.0, float(clip_length)))
    step = window_seconds - overlap_seconds
    all_moments = []
    seen_windows = set()
    start = 0.0
    while start < float(duration):
        end = min(float(duration), start + window_seconds)
        frames = [f for f in video_analysis if start <= float(f.get("time", 0)) < end]
        if frames:
            signature = tuple(float(f.get("time", 0)) for f in frames)
            if signature not in seen_windows:
                seen_windows.add(signature)
                segments = [seg for seg in (audio_context or {}).get("segments", [])
                            if float(seg.get("end", 0)) >= start and float(seg.get("start", 0)) < end]
                local_audio = {"status": (audio_context or {}).get("status", "unavailable"),
                               "language": (audio_context or {}).get("language", ""),
                               "segments": segments,
                               "text": " ".join(str(seg.get("text", "")) for seg in segments)}
                _, moments = _detect_peak_moments_window(frames, duration, clip_length, local_audio)
                all_moments.extend(moments)
        if end >= float(duration):
            break
        start += step
    # Merge duplicate overlap detections, retaining the highest-scoring evidence.
    merged = []
    for moment in sorted(all_moments, key=lambda m: m.get("importance_score", 0), reverse=True):
        if not any(abs(float(moment["peak_time"]) - float(other["peak_time"])) < 5.0 for other in merged):
            merged.append(moment)
    merged.sort(key=lambda m: float(m["peak_time"]))
    # Reuse the existing selection logic without another model call.
    return _select_context_moments(video_analysis, duration, clip_length, merged)


def _detect_peak_moments_window(video_analysis, duration, clip_length, audio_context=None):
    if not video_analysis:
        raise RuntimeError("No visual analysis is available.")

    timeline = [
        {
            "time": frame["time"],
            "description": frame["description"],
            "highlight_score": frame["highlight_score"],
            "event_type": frame.get("event_type", "other"),
            "event_evidence": frame.get("event_evidence", ""),
            "on_screen_text": frame.get("on_screen_text", []),
            "visible_identifiers": frame.get("visible_identifiers", [])
        }
        for frame in video_analysis
    ]

    prompt = f"""
You are an expert viral YouTube Shorts editor.

Original video duration: {duration:.2f} seconds.
Desired Short duration: {clip_length:.2f} seconds.

This is one chronological context window, not the entire source. Read ALL frames and dialogue in order before scoring. First infer what happens, what changes, setup, escalation and payoff. Treat repeated shots of the same interaction as one event, not independent peaks. Compare reactions to preceding speech and actions. Do not score gestures, laughter or facial expressions alone. If speech is missing, do not infer dialogue or intent; judge only visible changes. Distinguish direct evidence from uncertain interpretation. For dialogue-heavy content prioritize meaningful exchanges, unexpected responses and complete payoffs over generic conversation. For other content adapt to what is actually visible. A strong moment must have a specific reason grounded in this window. Absolute timestamps must remain unchanged.

Visual timeline:
{json.dumps(timeline, ensure_ascii=False)}

Timestamped speech transcript (may be empty or unavailable):
{json.dumps(audio_context or {}, ensure_ascii=False)}
Use speech only when it is present in the supplied transcript. Spoken context,
questions, reactions, punchlines and meaningful statements can help rank a
moment. Never invent dialogue, sounds or speakers.

Identify the strongest moments that could become
independent, engaging YouTube Shorts.

Do not divide the video into equal sections.
Do not select weak events just to increase the count.
Prefer fewer excellent Shorts over many mediocre Shorts.

Possible valuable events include:

- Confrontations and fights.
- Attacks and defensive actions.
- Emotional or surprising reactions.
- Unexpected discoveries.
- Major reveals.
- Funny situations.
- Suspenseful situations.
- Dramatic decisions.
- Impressive skills.
- Accidents or impacts.
- Transformations.
- Distinctive character interactions.
- Visually unusual events.
- Meaningful sudden changes.
- Interesting narrative turning points.

An event does not need violence to be valuable.

Evaluate each event using:

1. Importance: how meaningful the event is.
2. Hook potential: how likely the moment is to
   attract attention immediately.
3. Curiosity: how much the viewer wants to know
   what happens next.
4. Payoff: whether the event provides a satisfying
   or memorable visual moment.

Scoring:
1-3: ordinary or uninteresting.
4-5: mildly interesting.
6: noticeable event.
7: strong highlight.
8: very strong highlight.
9: exceptional highlight.
10: outstanding highlight.

Rules:

- Return only events with importance_score >= 7.
- Use exact timestamps from the supplied timeline.
- Return individual events, not complete Shorts.
- Events may be close together.
- Do not reject events because their eventual
  Shorts might overlap.
- Do not invent audio, dialogue or unseen actions.
- Use the supplied transcript as additional evidence, not as proof of unseen visuals.
- Base visual claims only on visible evidence.
- Return at most 12 distinct events.

Return JSON only:

{{
  "peak_moments": [
    {{
      "peak_time": 42.0,
      "importance_score": 9,
      "hook_score": 9,
      "curiosity_score": 8,
      "payoff_score": 9,
      "event_type": "dramatic reveal",
      "evidence": "Specific visible evidence",
      "reason": "Why viewers would watch this"
    }}
  ]
}}

If no strong events exist:

{{"peak_moments": []}}
"""

    result = call_ollama(
        OLLAMA_TEXT_MODEL,
        prompt,
        timeout=600
    )

    moments = result.get("peak_moments", [])

    if not isinstance(moments, list):
        raise RuntimeError("Invalid peak moments response.")

    return _select_context_moments(video_analysis, duration, clip_length, moments)


def _select_context_moments(video_analysis, duration, clip_length, moments):
    available_times = [
        frame["time"] for frame in video_analysis
    ]

    def safe_score(value, default=1):
        try:
            return max(1, min(10, int(value)))
        except (TypeError, ValueError):
            return default

    valid = []

    for item in moments:
        if not isinstance(item, dict):
            continue

        try:
            peak_time = float(item.get("peak_time"))
        except (TypeError, ValueError):
            continue

        if not math.isfinite(peak_time):
            continue

        if not 0 <= peak_time <= duration:
            continue

        importance = safe_score(
            item.get("importance_score", 0),
            default=0
        )

        if importance < 7:
            continue

        nearest = min(
            available_times,
            key=lambda value: abs(value - peak_time)
        )

        if abs(nearest - peak_time) > 0.1:
            continue

        hook = safe_score(
            item.get("hook_score"),
            importance
        )

        curiosity = safe_score(
            item.get("curiosity_score"),
            importance
        )

        payoff = safe_score(
            item.get("payoff_score"),
            importance
        )

        event_score = (
            importance * 0.35
            + hook * 0.30
            + curiosity * 0.15
            + payoff * 0.20
        )

        valid.append({
            "peak_time": nearest,
            "importance_score": importance,
            "hook_score": hook,
            "curiosity_score": curiosity,
            "payoff_score": payoff,
            "event_score": round(event_score, 2),
            "event_type": str(
                item.get("event_type", "other")
            ),
            "evidence": str(
                item.get("evidence", "")
            ),
            "reason": str(
                item.get("reason", "")
            )
        })

    valid.sort(
        key=lambda item: item["event_score"],
        reverse=True
    )

    # Remove duplicate detections of the same event.
    unique = []

    for moment in valid:
        if not any(
            abs(
                moment["peak_time"] - old["peak_time"]
            ) < 3.0
            for old in unique
        ):
            unique.append(moment)

    unique = unique[:12]

    if not unique:
        return [], []

    actual_length = min(
        float(clip_length),
        float(duration)
    )

    if actual_length <= 0:
        return [], unique

    max_start = max(
        0.0,
        float(duration) - actual_length
    )

    candidates = []

    for index, moment in enumerate(unique, start=1):
        peak = moment["peak_time"]

        # Test multiple placements of the same peak.
        # The event can appear early, near the middle,
        # or later in the Short.
        positions = [0.15, 0.25, 0.35, 0.50, 0.65, 0.80]

        starts = set()

        for position in positions:
            start = peak - actual_length * position
            start = max(0.0, min(start, max_start))
            starts.add(round(start, 3))

        for start in sorted(starts):
            end = min(
                float(duration),
                start + actual_length
            )

            local_frames = [
                frame for frame in video_analysis
                if start <= frame["time"] <= end
            ]

            if local_frames:
                average_score = sum(
                    safe_score(
                        frame.get("highlight_score")
                    )
                    for frame in local_frames
                ) / len(local_frames)
            else:
                average_score = moment["importance_score"]

            relative_peak = (
                peak - start
            ) / actual_length

            # Prefer an early peak, but preserve some
            # context before the event.
            hook_placement = max(
                0.0,
                10.0 - abs(relative_peak - 0.30) * 12
            )

            # Reward windows containing interesting
            # surrounding visual material.
            window_score = (
                moment["event_score"] * 0.75
                + average_score * 0.15
                + hook_placement * 0.10
            )

            candidates.append({
                "candidate_id": index,
                "start": start,
                "end": end,
                "duration": end - start,
                "peak_time": peak,
                "importance_score":
                    moment["importance_score"],
                "hook_score":
                    moment["hook_score"],
                "curiosity_score":
                    moment["curiosity_score"],
                "payoff_score":
                    moment["payoff_score"],
                "event_score":
                    moment["event_score"],
                "average_score":
                    round(average_score, 2),
                "window_score":
                    round(window_score, 3),
                "event_type":
                    moment["event_type"],
                "evidence":
                    moment["evidence"],
                "reason":
                    moment["reason"]
            })

    # Weighted interval scheduling with event identity.
    # Select the highest total quality without
    # overlapping clips or repeating the same event.

    candidates.sort(
        key=lambda item: (
            item["end"],
            item["start"]
        )
    )

    from functools import lru_cache

    previous = []

    for i, candidate in enumerate(candidates):
        compatible = -1

        for j in range(i - 1, -1, -1):
            if (
                candidates[j]["end"]
                <= candidate["start"] + 0.001
            ):
                compatible = j
                break

        previous.append(compatible)

    @lru_cache(maxsize=None)
    def solve(index, used_events):
        if index < 0:
            return 0.0, ()

        skip_score, skip_items = solve(
            index - 1,
            used_events
        )

        candidate = candidates[index]
        event_id = candidate["candidate_id"]

        if used_events & (1 << event_id):
            return skip_score, skip_items

        take_score, take_items = solve(
            previous[index],
            used_events | (1 << event_id)
        )

        take_score += candidate["window_score"]

        if take_score > skip_score:
            return (
                take_score,
                take_items + (index,)
            )

        return skip_score, skip_items

    _, selected_indices = solve(
        len(candidates) - 1,
        0
    )

    selected = [
        candidates[index]
        for index in selected_indices
    ]

    selected.sort(
        key=lambda item: item["start"]
    )

    clips = []

    for candidate in selected:
        reason = candidate["reason"] or (
            f"Detected {candidate['event_type']} "
            f"at {candidate['peak_time']:.1f}s. "
            f"Evidence: {candidate['evidence']}"
        )

        clips.append({
            "start": candidate["start"],
            "duration": candidate["duration"],
            "reason": reason,
            "candidate_id":
                candidate["candidate_id"],
            "peak_score":
                candidate["importance_score"],
            "peak_time":
                candidate["peak_time"],
            "importance_score":
                candidate["importance_score"],
            "hook_score":
                candidate["hook_score"],
            "curiosity_score":
                candidate["curiosity_score"],
            "payoff_score":
                candidate["payoff_score"],
            "event_score":
                candidate["event_score"],
            "average_score":
                candidate["average_score"],
            "window_score":
                candidate["window_score"],
            "event_type":
                candidate["event_type"],
            "evidence":
                candidate["evidence"]
        })

    return clips, unique




# =========================================================
# KEYWORD-ONLY ONLINE RESEARCH AND METADATA
# =========================================================

def keyword_terms(raw):
    """Accept comma/newline/semicolon separated phrases in any language."""
    if not str(raw or "").strip():
        raise RuntimeError("Enter your Keywords before analyzing the video.")
    result, seen = [], set()
    for term in re.split(r"[,;،؛\n]+", str(raw)):
        term = " ".join(term.split()).strip(" #\t")
        if not term:
            continue
        key = unicodedata.normalize("NFKC", term).casefold()
        if key not in seen:
            seen.add(key)
            result.append(term[:160])
    if not result:
        raise RuntimeError("Enter at least one usable keyword.")
    if len(result) > 200:
        raise RuntimeError("Use up to 200 keyword phrases.")
    return result


def metadata_text_key(value):
    value = unicodedata.normalize("NFKC", str(value)).casefold()
    return " ".join(re.findall(r"[^\W_]+", value, flags=re.UNICODE))


def metadata_title_duplicate(title, previous):
    key = metadata_text_key(title)
    words = set(key.split())
    if not key:
        return True
    for old in previous:
        old_key = metadata_text_key(old)
        old_words = set(old_key.split())
        if key == old_key or SequenceMatcher(None, key, old_key).ratio() >= .82:
            return True
        if words and old_words and len(words & old_words) / max(len(words), len(old_words)) >= .80:
            return True
    return False


def _search_request(url, timeout=12):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; ShortsBuilder/1.0)",
        "Accept": "application/json, application/rss+xml, application/xml, text/xml, */*"
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(1_000_000)


def research_keywords(raw):
    """Fetch real public search results and suggestions; no volume claims."""
    terms = keyword_terms(raw)
    # Distribute queries across the list rather than using only the first entries.
    anchors = [terms[round(i * (len(terms)-1) / 4)] for i in range(min(5, len(terms)))]
    queries = [term + " shorts" for term in anchors]
    results, suggestions, errors = [], [], []
    def fetch_query(query):
        local_results, local_suggestions, local_errors = [], [], []
        try:
            url = "https://www.bing.com/search?" + urlencode({"q": query, "format": "rss"})
            root = ET.fromstring(_search_request(url))
            for item in root.findall(".//item")[:6]:
                title = " ".join((item.findtext("title") or "").split())
                description = " ".join((item.findtext("description") or "").split())
                link = (item.findtext("link") or "").strip()
                if title:
                    local_results.append({"query": query, "title": title[:250],
                                    "snippet": description[:400], "url": link[:500]})
        except Exception as exc:
            local_errors.append(f"Bing search ({query}): {exc}")
        try:
            url = "https://suggestqueries.google.com/complete/search?" + urlencode({
                "client": "firefox", "ds": "yt", "q": query
            })
            data = json.loads(_search_request(url).decode("utf-8"))
            if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
                for value in data[1][:8]:
                    if isinstance(value, str) and value.strip():
                        local_suggestions.append({"query": query, "text": value.strip()[:200]})
        except Exception as exc:
            local_errors.append(f"YouTube suggestions ({query}): {exc}")
        return local_results, local_suggestions, local_errors
    with ThreadPoolExecutor(max_workers=5) as pool:
        for found, suggested, failures in pool.map(fetch_query, queries):
            results.extend(found)
            suggestions.extend(suggested)
            errors.extend(failures)
    # Deduplicate without treating provider order as measured popularity.
    def dedupe(items, key):
        out, seen = [], set()
        for item in items:
            k = metadata_text_key(item.get(key, ""))
            if k and k not in seen:
                seen.add(k)
                out.append(item)
        return out
    results = dedupe(results, "title")
    suggestions = dedupe(suggestions, "text")
    if not results and not suggestions:
        raise RuntimeError(
            "Online keyword research returned no usable results. Check internet access and retry. "
            + " | ".join(errors[:4])
        )
    return {"keywords": terms, "queries": queries, "results": results,
            "suggestions": suggestions, "errors": errors}


def _clean_hashtags(values):
    if not isinstance(values, list):
        values = re.split(r"[\s,،;]+", str(values or ""))
    out, seen = [], set()
    for value in values:
        value = str(value).strip().lstrip("#")
        value = re.sub(r"[^\w]", "", value, flags=re.UNICODE)
        key = metadata_text_key(value)
        if value and key not in seen and len(value) <= 60:
            seen.add(key)
            out.append("#" + value)
    return out[:8]


def generate_keyword_metadata_batch(research, clip_numbers, previous_titles=None):
    """Generate a separate title, description and hashtags for each Short."""
    previous = list(previous_titles or [])
    accepted = {}
    pending = list(clip_numbers)
    for attempt in range(3):
        if not pending:
            break
        prompt = f"""
You are a multilingual YouTube Shorts metadata editor.
USER KEYWORDS (sole topic authority, not video content):
{json.dumps(research['keywords'], ensure_ascii=False)}
REAL PUBLIC WEB SEARCH RESULTS (snippets, not popularity measurements):
{json.dumps(research['results'], ensure_ascii=False)}
REAL YOUTUBE AUTOCOMPLETE SUGGESTIONS (not search volumes):
{json.dumps(research['suggestions'], ensure_ascii=False)}
Generate metadata for Short numbers {json.dumps(pending)}.
Use the language(s) of the user's keywords. Select only a few relevant phrases,
prefer terms supported by the research where appropriate, do not copy all keywords.
Each Short needs a genuinely different title angle and wording, not the same title
with a synonym or a number. Do not assume any clip-specific scene, event, person,
source, or fact not provided in the keywords. Do not claim actual popularity,
search volume, ranking, or that you watched the video. Titles <= 100 characters,
descriptions <= 500 characters, 3-8 relevant hashtags, each hashtag a single token.
No fabricated names, quotes, facts, clickbait promises, or unrelated tags.
Already used titles (avoid similar wording and angles):
{json.dumps(previous, ensure_ascii=False)}
Return JSON only:
{{"items":[{{"short_number":1,"title":"...","description":"...","hashtags":["#..."]}}]}}
Return exactly one item for each requested Short number.
"""
        try:
            response = call_ollama(OLLAMA_TEXT_MODEL, prompt, timeout=600)
        except Exception:
            if attempt == 2:
                break
            continue
        items = response.get("items", []) if isinstance(response, dict) else []
        if not isinstance(items, list):
            items = []
        by_number = {}
        for item in items:
            if isinstance(item, dict):
                try:
                    number = int(item.get("short_number"))
                except (TypeError, ValueError):
                    continue
                if number in pending and number not in by_number:
                    by_number[number] = item
        next_pending = []
        for number in pending:
            item = by_number.get(number, {})
            title = " ".join(str(item.get("title") or "").split())
            description = str(item.get("description") or "").strip()
            tags = _clean_hashtags(item.get("hashtags"))
            if (not title or len(title) > 100 or not description or
                    len(description) > 500 or len(tags) < 3 or metadata_title_duplicate(title, previous)):
                next_pending.append(number)
                continue
            accepted[number] = {"title": title, "description": description, "hashtags": tags,
                                "review_status": "Distinct title checked; keyword-based online research"}
            previous.append(title)
        pending = next_pending
    # Keep every valid result even if one or more Shorts remain invalid after
    # retries. Returning partial successes prevents one bad item from erasing
    # the other seven successful items in the same batch.
    return accepted, pending


def generate_all_keyword_metadata(raw, count):
    research = research_keywords(raw)
    all_metadata, previous, batch_errors = {}, [], {}
    for start in range(1, count + 1, 8):
        numbers = list(range(start, min(count + 1, start + 8)))
        try:
            batch, pending = generate_keyword_metadata_batch(research, numbers, previous)
            all_metadata.update(batch)
            previous.extend(batch[number]["title"] for number in numbers if number in batch)
            for number in pending:
                batch_errors[number] = (
                    "No valid, distinct title/description/hashtags were returned after retries."
                )
        except Exception as error:
            # Research/model errors affect this batch, but do not discard
            # metadata already generated for earlier batches.
            for number in numbers:
                if number not in all_metadata:
                    batch_errors[number] = str(error)
    research["metadata_errors"] = batch_errors
    return all_metadata, research


# =========================================================
# VIDEO RENDERING
# =========================================================

def create_vertical_clips(
    video_path,
    output_folder,
    selected_clips,
    keep_audio
):
    video_path = Path(video_path).resolve()
    output_folder = Path(output_folder).resolve()
    output_folder.mkdir(parents=True, exist_ok=True)

    clips = []
    progress = st.progress(0)

    for index, selected in enumerate(selected_clips):
        start = float(selected["start"])
        duration = float(selected["duration"])

        output_path = output_folder / f"short_{index + 1:03}.mp4"

        video_filter = (
            "[0:v]split=2[bg][fg];"
            "[bg]scale=1080:1920:"
            "force_original_aspect_ratio=increase:flags=lanczos,"
            "crop=1080:1920,"
            "boxblur=30:10[background];"
            "[fg]scale=1080:1920:"
            "force_original_aspect_ratio=decrease:flags=lanczos[foreground];"
            "[background][foreground]"
            "overlay=(W-w)/2:(H-h)/2,"
            "setsar=1[out]"
        )

        command = [
            FFMPEG_PATH,
            "-y",
            "-ss", str(start),
            "-i", str(video_path),
            "-t", str(duration),
            "-filter_complex", video_filter,
            "-map", "[out]"
        ]

        if keep_audio:
            command.extend([
                "-map", "0:a?",
                "-c:a", "aac",
                "-b:a", "192k"
            ])
        else:
            command.append("-an")

        command.extend([
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(output_path)
        ])

        run_command(command, cwd=str(output_folder))

        clips.append({
            "path": output_path,
            "start": start,
            "duration": duration,
            "reason": selected.get("reason", ""),
            "candidate_id": selected.get("candidate_id"),
            "average_score": selected.get("average_score"),
            "peak_score": selected.get("peak_score"),
            "peak_time": selected.get("peak_time"),
            "importance_score": selected.get("importance_score"),
            "event_type": selected.get("event_type"),
            "evidence": selected.get("evidence")
        })

        progress.progress((index + 1) / len(selected_clips))

    return clips


# =========================================================
# EXPORT
# =========================================================

def create_metadata_csv(rows):
    output = io.StringIO(newline="")

    fieldnames = [
        "Source Video",
        "Short Number",
        "Short File",
        "Start Time (seconds)",
        "Duration (seconds)",
        "Title",
        "Description",
        "Hashtags",
        "Selection Reason",
        "Metadata Status",
        "Metadata Error"
    ]

    writer = csv.DictWriter(
        output,
        fieldnames=fieldnames,
        extrasaction="ignore"
    )

    writer.writeheader()
    writer.writerows(rows)

    return output.getvalue().encode("utf-8-sig")


def create_results_zip(clips, metadata_rows, safe_name):
    buffer = io.BytesIO()

    with zipfile.ZipFile(
        buffer,
        "w",
        compression=zipfile.ZIP_DEFLATED
    ) as archive:

        for clip in clips:
            path = Path(clip["path"])

            if not path.is_file():
                raise RuntimeError(
                    f"Missing Short: {path.name}"
                )

            archive.write(
                path,
                arcname=f"{safe_name}/Shorts/{path.name}"
            )

        archive.writestr(
            f"{safe_name}/Metadata/shorts_metadata.csv",
            create_metadata_csv(metadata_rows)
        )

    return buffer.getvalue()



# =========================================================
# YOUTUBE DIRECT UPLOAD (Desktop OAuth; explicit user action only)
# =========================================================
YOUTUBE_SCOPE = 'https://www.googleapis.com/auth/youtube.upload'
YT_TOKEN = OUTPUT_FOLDER / '.youtube_upload_token.json'
YT_JOURNAL = OUTPUT_FOLDER / '.youtube_upload_journal.json'

def youtube_dependencies():
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError as exc:
        raise RuntimeError('Install dependencies: python -m pip install google-api-python-client google-auth-oauthlib google-auth-httplib2') from exc
    return InstalledAppFlow, Credentials, Request, build, MediaFileUpload

def youtube_secret():
    path = Path(os.environ.get('YOUTUBE_CLIENT_SECRET', 'client_secret.json')).resolve()
    if not path.is_file():
        raise RuntimeError(f'Missing Desktop OAuth file: {path}')
    return path

def youtube_credentials(interactive=False):
    Flow, Credentials, Request, _, _ = youtube_dependencies()
    creds = None
    if YT_TOKEN.is_file():
        try:
            creds = Credentials.from_authorized_user_file(str(YT_TOKEN), [YOUTUBE_SCOPE])
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
        except Exception:
            if not interactive:
                raise RuntimeError('YouTube authorization expired. Click Connect to YouTube again.')
            creds = None
    if not creds or not creds.valid:
        if not interactive:
            raise RuntimeError('Click Connect to YouTube first.')
        flow = Flow.from_client_secrets_file(str(youtube_secret()), [YOUTUBE_SCOPE])
        creds = flow.run_local_server(host='localhost', port=8765, open_browser=True, timeout_seconds=180)
    YT_TOKEN.write_text(creds.to_json(), encoding='utf-8')
    return creds

def youtube_fingerprint(path):
    import hashlib
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()

def youtube_journal():
    if not YT_JOURNAL.exists():
        return {}
    data = json.loads(YT_JOURNAL.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise RuntimeError('Invalid upload journal. No upload attempted.')
    return data

def youtube_save_journal(data):
    temp = YT_JOURNAL.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(YT_JOURNAL)

def youtube_upload(path, fingerprint, short_number):
    """Upload exactly one selected Short as Private, with a temporary editable title."""
    _, _, _, build, MediaFileUpload = youtube_dependencies()
    service = build('youtube', 'v3', credentials=youtube_credentials(), cache_discovery=False)
    # The YouTube upload API requires a title. This is a temporary placeholder;
    # the user replaces it, the description and hashtags in YouTube Studio.
    temporary_title = f'Short {int(short_number)} - Edit details in YouTube Studio'
    body = {
        'snippet': {'title': temporary_title[:100], 'description': '', 'categoryId': '22'},
        'status': {'privacyStatus': 'private', 'selfDeclaredMadeForKids': False}
    }
    media = MediaFileUpload(str(path), mimetype='video/mp4', chunksize=8 * 1024 * 1024, resumable=True)
    request = service.videos().insert(part='snippet,status', body=body, media_body=media)
    journal = youtube_journal()
    # Write ahead: an interrupted request is never silently retried.
    journal[fingerprint] = {'status': 'uncertain', 'file': Path(path).name, 'short_number': int(short_number)}
    youtube_save_journal(journal)
    progress = st.progress(0, text='Uploading one Short to YouTube as Private...')
    response = None
    while response is None:
        status, response = request.next_chunk(num_retries=3)
        if status:
            progress.progress(min(100, int(status.progress() * 100)), text=f'Uploading: {int(status.progress() * 100)}%')
    video_id = response.get('id')
    if not video_id:
        raise RuntimeError('YouTube returned no video ID; check YouTube Studio before retrying.')
    watch_url = 'https://www.youtube.com/watch?v=' + video_id
    studio_url = 'https://studio.youtube.com/video/' + video_id + '/edit'
    journal[fingerprint] = {
        'status': 'success', 'url': watch_url, 'studio_url': studio_url,
        'video_id': video_id, 'file': Path(path).name, 'short_number': int(short_number)
    }
    youtube_save_journal(journal)
    progress.progress(100, text='Upload complete — open YouTube Studio to finish the details')
    return studio_url


def render_youtube_results():
    results = st.session_state.get('youtube_ready_results')
    if not results:
        return
    st.divider()
    st.subheader('Upload All Shorts to YouTube')
    st.caption('One click uploads every Short that has not already been uploaded. All uploads are Private. You add titles, descriptions and hashtags later in YouTube Studio.')
    if st.button('Connect to YouTube', key='yt_connect'):
        try:
            youtube_credentials(interactive=True)
            st.session_state['yt_connected'] = True
            st.success('YouTube authorization completed.')
        except Exception as exc:
            st.error(f'Authorization failed: {exc}')

    try:
        journal = youtube_journal()
    except Exception as exc:
        st.error(f'Upload journal error: {exc}')
        return

    # Preflight every file before starting, so a missing file cannot leave an
    # avoidable half-uploaded batch.
    prepared = []
    for i, item in enumerate(results):
        path = Path(item['path'])
        short_number = int(item.get('short_number', i + 1))
        if not path.is_file():
            st.error(f'Short {short_number} is missing: {path}')
            return
        try:
            fingerprint = youtube_fingerprint(path)
        except OSError as exc:
            st.error(f'Cannot read Short {short_number}: {exc}')
            return
        prepared.append((path, fingerprint, short_number))

    completed = [entry for entry in prepared if journal.get(entry[1], {}).get('status') == 'success']
    uncertain = [entry for entry in prepared if journal.get(entry[1]) and journal[entry[1]].get('status') != 'success']
    pending = [entry for entry in prepared if not journal.get(entry[1])]

    if completed:
        st.success(f'{len(completed)} of {len(prepared)} Shorts are already uploaded as Private.')
    if uncertain:
        st.warning('At least one previous upload has an uncertain result. Check YouTube Studio before retrying; retrying blindly could create duplicates.')
        if st.button('I checked YouTube Studio — allow retry of uncertain Shorts', key='yt_allow_uncertain_batch'):
            for _, fingerprint, _ in uncertain:
                journal.pop(fingerprint, None)
            youtube_save_journal(journal)
            st.rerun()
        return

    if not pending:
        st.info('All Shorts in this batch have already been uploaded.')
    elif st.button(f'Upload all {len(pending)} remaining Shorts as Private', key='yt_upload_all', type='primary', use_container_width=True):
        try:
            # Each successful item is journaled immediately. If a later upload
            # fails, the next run safely skips the already completed uploads.
            for position, (path, fingerprint, short_number) in enumerate(pending, start=1):
                st.markdown(f'**Uploading Short {short_number} ({position}/{len(pending)})**')
                youtube_upload(path, fingerprint, short_number)
            st.success(f'All {len(pending)} Shorts uploaded to YouTube as Private. Open YouTube Studio to add details and publish them when ready.')
            st.link_button('Open YouTube Studio', 'https://studio.youtube.com/', use_container_width=True)
        except Exception as exc:
            st.error(f'Batch upload stopped: {exc}. Shorts already uploaded successfully have been saved and will be skipped next time.')
        st.rerun()

    # List uploaded Shorts with their own Studio links; no individual upload buttons.
    refreshed_journal = youtube_journal()
    uploaded_links = []
    for path, fingerprint, short_number in prepared:
        record = refreshed_journal.get(fingerprint, {})
        if record.get('status') == 'success':
            studio_url = record.get('studio_url') or (
                f"https://studio.youtube.com/video/{record['video_id']}/edit" if record.get('video_id') else None
            )
            if studio_url:
                uploaded_links.append((short_number, studio_url))
    for short_number, studio_url in uploaded_links:
        st.markdown(f'[Open Short {short_number} in YouTube Studio]({studio_url})')

# =========================================================
# COMMON PROCESSING: RENDER + METADATA + EXPORT
# =========================================================

def process_selected_clips(
    input_path,
    safe_name,
    selected_clips,
    keep_audio,
    video_analysis=None,
    audio_transcript=None
):
    st.session_state.pop("youtube_ready_results", None)
    st.session_state.pop("shorts_result_bundle", None)
    st.session_state["_shorts_rendered_this_run"] = True
    if not selected_clips:
        st.warning("No clips have been selected.")
        return

    output_folder = (
        OUTPUT_FOLDER / f"{safe_name}_shorts"
    ).resolve()

    output_folder.mkdir(parents=True, exist_ok=True)

    with st.spinner("Creating vertical Shorts..."):
        clips = create_vertical_clips(
            input_path,
            output_folder,
            selected_clips,
            keep_audio
        )

    st.success(f"Successfully created {len(clips)} Shorts.")
    st.caption(
        "Audio setting: " +
        ("Keep Audio" if keep_audio else "Remove Audio")
    )

    st.subheader("Your Shorts")
    st.caption("Compact preview grid · four Shorts per row")
    metadata_rows = []
    input_path = Path(input_path)

    # Keyword research creates optional suggestions only. It never blocks
    # uploading a Short and is never sent as metadata to YouTube automatically.
    keyword_metadata = {}
    research = None
    metadata_generation_error = ""
    try:
        with st.spinner("Researching your keywords and preparing optional suggestions..."):
            keyword_metadata, research = generate_all_keyword_metadata(metadata_keywords, len(clips))
        if keyword_metadata:
            st.success(f"Prepared optional keyword-based suggestions for {len(keyword_metadata)} Shorts.")
        if research.get("errors"):
            st.caption("Some online research sources were unavailable; available results were used.")
    except Exception as error:
        metadata_generation_error = str(error)
        st.warning("Keyword suggestions could not be prepared. Your Shorts are ready and can still be uploaded to YouTube.")

    for row_start in range(0, len(clips), 4):
        row_clips = clips[row_start:row_start + 4]
        result_columns = st.columns(4, gap="small")
        for offset, (column, clip) in enumerate(zip(result_columns, row_clips)):
            index = row_start + offset + 1
            clip_path = Path(clip["path"])
            suggestion = keyword_metadata.get(index, {})
            with column:
                st.markdown(f"**Short {index}**")
                st.caption(f"{format_time(clip['start'])} · {format_time(clip['duration'])}")
                st.video(str(clip_path))
                with open(clip_path, "rb") as file:
                    st.download_button("Download", data=file.read(), file_name=clip_path.name,
                                       mime="video/mp4", key=f"download_video_{index}")
                if clip.get("reason"):
                    with st.expander("Selection details"):
                        st.write(clip["reason"])
                with st.expander("Keyword suggestions — copy manually to YouTube Studio"):
                    if suggestion:
                        st.markdown("**Suggested title**")
                        st.code(suggestion.get("title", ""), language=None)
                        st.markdown("**Suggested description**")
                        st.code(suggestion.get("description", ""), language=None)
                        st.markdown("**Suggested hashtags**")
                        st.code(" ".join(suggestion.get("hashtags", [])), language=None)
                    else:
                        st.caption("Suggestions unavailable. This does not affect upload.")

            metadata_rows.append({
                "Source Video": input_path.name,
                "Short Number": index,
                "Short File": str(clip_path.resolve()),
                "Start Time (seconds)": round(clip["start"], 2),
                "Duration (seconds)": round(clip["duration"], 2),
                "Title": suggestion.get("title", ""),
                "Description": suggestion.get("description", ""),
                "Hashtags": " ".join(suggestion.get("hashtags", [])),
                "Selection Reason": clip.get("reason", ""),
                "Metadata Status": "Suggestions" if suggestion else "Not generated",
                "Metadata Error": (research.get("metadata_errors", {}).get(index, "") if research else metadata_generation_error)
            })

    st.session_state.shorts_result_bundle = {"clips": clips, "rows": metadata_rows, "safe_name": safe_name}
    st.session_state.youtube_ready_results = [
        {"path": str(Path(clip["path"]).resolve()), "short_number": index}
        for index, clip in enumerate(clips, start=1)
    ]
    st.divider()
    st.subheader("Export Keyword Suggestions")
    st.caption("Optional suggestions to copy manually in YouTube Studio. The app does not apply them automatically.")
    st.download_button("Download Keyword Suggestions CSV", create_metadata_csv(metadata_rows),
                       file_name=f"{safe_name}_keyword_suggestions.csv", mime="text/csv",
                       key="download_metadata_csv")
    st.divider()
    st.subheader("Download Complete Results")
    with st.spinner("Preparing ZIP archive..."):
        zip_data = create_results_zip(clips, metadata_rows, safe_name)
    st.download_button("Download All as ZIP", data=zip_data,
                       file_name=f"{safe_name}_shorts_results.zip", mime="application/zip",
                       key="download_all_shorts_zip")

def render_saved_shorts_results():
    bundle = st.session_state.get("shorts_result_bundle")
    if not bundle or st.session_state.get("_shorts_rendered_this_run"):
        return
    clips, rows, safe_name = bundle["clips"], bundle["rows"], bundle["safe_name"]
    st.divider()
    st.subheader("Your Shorts and Keyword Suggestions")
    for start in range(0, len(rows), 4):
        columns = st.columns(4, gap="small")
        for column, row in zip(columns, rows[start:start+4]):
            with column:
                index = row["Short Number"]
                path = Path(row["Short File"])
                st.markdown(f"**Short {index}**")
                if path.is_file():
                    st.video(str(path))
                    st.download_button("Download", path.read_bytes(), file_name=path.name,
                                       mime="video/mp4", key=f"saved_video_{index}")
                else:
                    st.error("Short file is missing.")
                with st.expander("Keyword suggestions — copy manually to YouTube Studio"):
                    if row.get("Title") or row.get("Description") or row.get("Hashtags"):
                        st.markdown("**Suggested title**")
                        st.code(row.get("Title", ""), language=None)
                        st.markdown("**Suggested description**")
                        st.code(row.get("Description", ""), language=None)
                        st.markdown("**Suggested hashtags**")
                        st.code(row.get("Hashtags", ""), language=None)
                    else:
                        st.caption("Suggestions unavailable. You can still upload this Short and enter all details manually in YouTube Studio.")
    st.divider()
    st.subheader("Export Keyword Suggestions")
    st.download_button("Download Metadata CSV", create_metadata_csv(rows),
                       file_name=f"{safe_name}_shorts_metadata.csv", mime="text/csv",
                       key="saved_metadata_csv")
    st.subheader("Download Complete Results")
    try:
        archive = create_results_zip(clips, rows, safe_name)
        st.download_button("Download All as ZIP", archive,
                           file_name=f"{safe_name}_shorts_results.zip", mime="application/zip",
                           key="saved_results_zip")
    except Exception as error:
        st.warning(f"ZIP unavailable: {error}")


# =========================================================
# VIDEO SOURCE, CREATION MODE AND AUDIO SETTINGS
# =========================================================

with video_col:
    st.subheader("Choose Your Video")

    source_choice = st.radio(
        "Video source:",
        ["Upload Video", "YouTube URL"],
        horizontal=True,
        key="video_source_choice"
    )

    uploaded_video = None
    youtube_url = ""

    if source_choice == "Upload Video":
        uploaded_video = st.file_uploader(
            "Select video",
            type=["mp4", "mov", "avi", "mkv"],
            key="source_video_uploader"
        )
    else:
        youtube_url = st.text_input(
            "YouTube URL",
            placeholder="https://www.youtube.com/watch?v=...",
            key="source_youtube_url"
        )
        download_quality = st.selectbox(
            "Download Quality:",
            [
                "Best Available (max 1080p)",
                "1080p",
                "720p",
                "480p",
                "360p"
            ],
            index=0,
            help="Best Available selects the highest available quality up to 1080p. A specific resolution will fail clearly if that exact resolution is unavailable.",
            key="youtube_download_quality"
        )


with mode_col:
    creation_mode = st.radio(
        "Who should select the Shorts?",
        ["Automatic - AI selects highlights", "Manual - I select the clips"],
        horizontal=False,
        key="short_creation_mode"
    )

    st.markdown("**Preferred Short Duration**")
    duration_options = [
        "15 seconds",
        "20 seconds",
        "30 seconds",
        "45 seconds",
        "60 seconds",
        "90 seconds",
        "Custom"
    ]

    duration_choice = st.selectbox(
        "Duration:",
        duration_options,
        index=2,
        key="preferred_short_duration"
    )

    if duration_choice == "Custom":
        custom_duration = st.number_input(
            "Custom duration in seconds",
            min_value=5,
            max_value=600,
            value=30,
            step=5
        )
        preferred_duration = float(custom_duration)
    else:
        preferred_duration = float(
            duration_choice.replace(" seconds", "")
        )

with audio_col:
    audio_choice = st.radio(
        "Original audio:",
        ["Keep Audio", "Remove Audio"],
        horizontal=False,
        key="audio_setting_choice"
    )

    keep_audio = audio_choice == "Keep Audio"


# =========================================================
# PREPARE VIDEO
# =========================================================

keyword_left, keyword_center, keyword_right = st.columns([1, 6, 1])
with keyword_center:
    st.markdown("**Keywords / الكلمات المفتاحية**")
    metadata_keywords = st.text_area(
        "Keywords",
        key="metadata_keywords_input",
        placeholder="اكتب كلماتك المفتاحية هنا، بالعربية أو الإنجليزية، وافصل بينها بفواصل أو أسطر جديدة...",
        height=130,
        label_visibility="collapsed",
        help="اكتب موضوعك بنفسك. تُستخدم هذه الكلمات للبحث عبر الإنترنت واقتراح عناوين وأوصاف وهاشتاقات تنسخها يدوياً إلى YouTube Studio."
    )
    st.caption("Keywords → online research → optional title, description and hashtag suggestions. You enter and publish everything yourself in YouTube Studio.")

prepare_left, prepare_center, prepare_right = st.columns([1, 1, 1])
with prepare_center:
    st.caption("Step 1 — Prepare Video")
    if st.button(
        "Prepare Video",
        type="primary",
        key="prepare_video_button"
    ):
        try:
            if not Path(FFMPEG_PATH).exists():
                raise RuntimeError("FFmpeg executable was not found.")

            if not Path(FFPROBE_PATH).exists():
                raise RuntimeError("FFprobe executable was not found.")

            if source_choice == "Upload Video" and not uploaded_video:
                raise RuntimeError("Please choose a video first.")

            if source_choice == "YouTube URL" and not youtube_url.strip():
                raise RuntimeError("Please enter a YouTube URL first.")

            if source_choice == "Upload Video":
                safe_name = safe_filename(
                    Path(uploaded_video.name).stem
                )

                input_path = OUTPUT_FOLDER / (
                    f"input_{safe_name}"
                    f"{Path(uploaded_video.name).suffix}"
                )

                with st.spinner("Saving uploaded video..."):
                    with open(input_path, "wb") as file:
                        file.write(uploaded_video.getbuffer())

                input_path = input_path.resolve()

            else:
                with st.spinner(f"Downloading YouTube video in {download_quality} quality..."):
                    input_path = download_youtube_video(
                        youtube_url,
                        download_quality=download_quality
                    )

                safe_name = safe_filename(input_path.stem)

                st.success("YouTube video downloaded successfully.")

            duration = get_video_duration(input_path)

            if duration <= 0:
                raise RuntimeError("Could not determine video duration.")

            output_folder = OUTPUT_FOLDER / f"{safe_name}_shorts"
            output_folder.mkdir(parents=True, exist_ok=True)

            st.session_state.pop("youtube_ready_results", None)
            st.session_state.pop("shorts_result_bundle", None)
            st.session_state.prepared_video = str(input_path)
            st.session_state.source_audio_transcript = None
            st.session_state.video_duration = duration
            st.session_state.safe_name = safe_name
            st.session_state.manual_clips = []
            st.session_state.clip_counter = 0
            st.session_state.manual_peak_moments = []
            st.session_state.manual_peak_preview_index = 0
            st.session_state.processing_complete = False
            st.session_state.preview_time_input = 0.0

            # Manual selection uses one draggable dual-handle range slider.
            st.session_state.thumbnail_frames = []
            st.session_state.manual_selection_stage = "idle"
            st.session_state.manual_start_draft = None
            st.session_state.manual_timeline_position = 0.0
            st.session_state.manual_range_slider = (
                0.0, min(float(preferred_duration), float(duration))
            )

            st.success(
                f"Video prepared successfully. Duration: {duration:.1f} seconds."
            )

        except Exception as error:
            st.error("Video preparation failed.")
            st.code(str(error))


# =========================================================
# SHOW PREPARED VIDEO
# =========================================================

if st.session_state.prepared_video:
    input_path = Path(st.session_state.prepared_video)
    duration = float(st.session_state.video_duration)
    safe_name = st.session_state.safe_name

    if "preview_time_input" not in st.session_state:
        st.session_state.preview_time_input = 0.0

    def jump_to_thumbnail(timestamp):
        st.session_state.preview_time_input = float(timestamp)
        st.session_state.preview_time_label = format_time(timestamp)

    def update_preview_from_label():
        st.session_state.preview_time_input = parse_time(
            st.session_state.preview_time_label
        )

    def preview_clip_start(clip_id):
        clip = next(
            (
                item for item in st.session_state.manual_clips
                if item["id"] == clip_id
            ),
            None
        )
        if clip:
            st.session_state.preview_time_input = float(clip["start"])
            st.session_state.preview_time_label = format_time(clip["start"])

    # =====================================================
    # AUTOMATIC MODE
    # No manual timeline, thumbnails or range-selection UI here.
    # =====================================================

    if creation_mode == "Automatic - AI selects highlights":
        st.divider()
        st.subheader("Automatic Shorts Creation")
        st.caption(f"Prepared video duration: {format_time(duration)}")
        st.write(
            f"Target duration: {preferred_duration:.0f} seconds per Short."
        )

        if st.button(
            "Analyze Video and Create Shorts",
            type="primary",
            use_container_width=True
        ):
            try:
                keyword_terms(metadata_keywords)
                st.session_state.pop("youtube_ready_results", None)
                st.session_state.pop("shorts_result_bundle", None)
                with st.spinner(
                    "Extracting video frames for event detection..."
                ):
                    frames = extract_video_frames(
                        input_path,
                        duration,
                        OUTPUT_FOLDER / f"{safe_name}_shorts"
                    )

                st.write(
                    f"Extracted {len(frames)} frames for event detection."
                )

                with st.spinner(
                    "Analyzing visual events across the video..."
                ):
                    video_analysis = analyze_video_frames(frames)

                st.success("Visual event analysis completed.")

                audio_transcript = None
                try:
                    with st.spinner("Transcribing speech and dialogue across the video..."):
                        audio_transcript = transcribe_video_audio(
                            input_path,
                            OUTPUT_FOLDER / f"{safe_name}_shorts"
                        )
                    if audio_transcript.get("status") == "success":
                        st.success(
                            f"Speech transcription completed ({audio_transcript.get('language', 'unknown')})."
                        )
                    elif audio_transcript.get("status") == "no_audio":
                        st.info("No audio track was found in this video.")
                except Exception as audio_error:
                    audio_transcript = {
                        "status": "unavailable", "language": "", "segments": [],
                        "text": "", "error": str(audio_error)
                    }
                    st.warning(
                        "Speech transcription unavailable; continuing with visual analysis only. "
                        f"{audio_error}"
                    )

                with st.spinner(
                    "Detecting peak moments using visual events and available speech context..."
                ):
                    selected_clips, detected_moments = detect_peak_moments(
                        video_analysis,
                        duration,
                        preferred_duration,
                        audio_transcript
                    )

                if not selected_clips:
                    st.warning(
                        "No sufficiently strong visual peak moments were detected."
                    )

                    st.stop()

                st.success(
                    f"Detected {len(detected_moments)} distinct moments "
                    f"and selected {len(selected_clips)} Shorts."
                )

                with st.expander("View detected peak moments"):
                    for moment in detected_moments:
                        st.markdown(
                            f"**Peak: {format_time(moment['peak_time'])} — "
                            f"{moment['importance_score']}/10**"
                        )
                        st.write(moment["event_type"])
                        st.write(moment["evidence"])
                        st.caption(moment["reason"])

                st.subheader("Selected Shorts")

                for index, clip in enumerate(selected_clips, start=1):
                    clip_end = clip["start"] + clip["duration"]
                    st.markdown(
                        f"**Short {index}: "
                        f"{format_time(clip['start'])} – "
                        f"{format_time(clip_end)}**"
                    )
                    st.write(clip["reason"])

                process_selected_clips(
                    input_path,
                    safe_name,
                    selected_clips,
                    keep_audio,
                    video_analysis=video_analysis,
                    audio_transcript=audio_transcript
                )

            except Exception as error:
                st.error("Automatic processing failed.")
                st.code(str(error))

    # =====================================================
    # MANUAL MODE
    # Compact two-column editor with a dual-handle range slider.
    # =====================================================

    else:
        st.divider()
        st.subheader("Manual Shorts Selection")
        st.caption(
            f"Video duration: {format_time(duration)} | "
            "Drag both ends of the timeline to select a clip."
        )

        st.markdown("**AI Peak Moments**")
        st.caption("Detect the strongest moments, then move their markers directly on one shared timeline.")
        if st.button("Detect Peak Moments", key="detect_manual_peak_moments", use_container_width=True):
            try:
                with st.spinner("Extracting frames and detecting peak moments with AI..."):
                    peak_frames = extract_video_frames(
                        input_path,
                        duration,
                        OUTPUT_FOLDER / f"{safe_name}_shorts"
                    )
                    peak_analysis = analyze_video_frames(peak_frames)
                    try:
                        peak_audio = transcribe_video_audio(
                            input_path,
                            OUTPUT_FOLDER / f"{safe_name}_shorts"
                        )
                    except Exception as audio_error:
                        peak_audio = {
                            "status": "unavailable", "language": "",
                            "segments": [], "text": ""
                        }
                        st.warning(
                            "Speech analysis unavailable; detecting peaks visually. "
                            f"{audio_error}"
                        )
                    _, detected_peaks = detect_peak_moments(
                        peak_analysis,
                        duration,
                        preferred_duration,
                        peak_audio
                    )
                st.session_state.manual_peak_moments = [
                    {**peak, "original_peak_time": float(peak["peak_time"]),
                     "edited_peak_time": float(peak["peak_time"])}
                    for peak in detected_peaks
                ]
                st.session_state.manual_peak_preview_index = 0
                st.success(f"Detected {len(detected_peaks)} peak moment(s).")
            except Exception as error:
                st.error("Peak detection failed.")
                st.code(str(error))

        current_peaks = st.session_state.manual_peak_moments
        if current_peaks:
            peak_labels = [
                f"Peak {i + 1} · {format_time(float(p.get('edited_peak_time', p.get('peak_time', 0))))} · {p.get('event_type', 'event')}"
                for i, p in enumerate(current_peaks)
            ]
            selected_peak_index = st.selectbox(
                "Preview a Peak",
                options=list(range(len(current_peaks))),
                format_func=lambda i: peak_labels[i],
                key="manual_peak_preview_index"
            )
            selected_peak = current_peaks[selected_peak_index]
            selected_peak_time = float(selected_peak.get("edited_peak_time", selected_peak.get("peak_time", 0)))
            st.video(str(input_path), start_time=max(0, int(selected_peak_time - 3)), end_time=min(int(duration), max(int(selected_peak_time - 3) + 1, int(selected_peak_time + 5))))
            st.caption(
                f"AI original: {format_time(float(selected_peak.get('original_peak_time', selected_peak_time)))}  |  "
                f"Current position: {format_time(selected_peak_time)}  |  "
                f"Importance: {selected_peak.get('importance_score', '—')}/10  |  "
                f"{selected_peak.get('event_type', 'Event')}"
            )
            if selected_peak.get("evidence"):
                st.write(selected_peak["evidence"])
        else:
            st.info("No peak markers yet. Click Detect Peak Moments to add them to the selection timeline.")

        _, timeline_step = build_time_options(duration)
        slider_step = min(float(timeline_step), float(duration))
        if slider_step <= 0:
            slider_step = 0.1

        # Keep a valid range when the video is first prepared or changed.
        default_end = min(float(preferred_duration), float(duration))
        if default_end <= 0:
            default_end = float(duration)
        if "manual_range_slider" not in st.session_state:
            st.session_state.manual_range_slider = (0.0, default_end)

        # The left column is the compact original-video reference.
        # The right column contains the selection timeline and live preview.
        source_col, editor_col = st.columns([0.9, 1.45], gap="medium")

        with source_col:
            st.markdown("**Original Video**")
            st.video(str(input_path))
            st.caption(f"Full video · {format_time(duration)}")

        with editor_col:
            st.markdown("**Select Your Short**")
            component_peaks = [
                {
                    **peak,
                    "peak_time": float(peak.get("edited_peak_time", peak.get("peak_time", 0)))
                }
                for peak in st.session_state.manual_peak_moments
            ]
            current_range = tuple(st.session_state.manual_range_slider)
            timeline_state = manual_timeline_component(
                duration=float(duration),
                peaks=component_peaks,
                start=float(current_range[0]),
                end=float(current_range[1]),
                step=float(slider_step),
                preferred_duration=float(preferred_duration),
                default={
                    "start": float(current_range[0]),
                    "end": float(current_range[1]),
                    "peaks": component_peaks
                },
                key=f"manual_timeline_{safe_name}",
                height=180
            )

            # Apply only new component interactions; the event ID prevents
            # an old component value from overwriting fresh session state.
            if isinstance(timeline_state, dict):
                event_id = timeline_state.get("event_id")
                if event_id is not None and event_id != st.session_state.get("manual_timeline_last_event"):
                    try:
                        new_start = max(0.0, min(float(duration), float(timeline_state.get("start", current_range[0]))))
                        new_end = max(0.0, min(float(duration), float(timeline_state.get("end", current_range[1]))))
                        if new_end <= new_start:
                            new_end = min(float(duration), new_start + float(slider_step))
                        st.session_state.manual_range_slider = (new_start, new_end)
                    except (TypeError, ValueError):
                        pass

                    returned_peaks = timeline_state.get("peaks")
                    if isinstance(returned_peaks, list) and len(returned_peaks) == len(st.session_state.manual_peak_moments):
                        for peak_index, returned_peak in enumerate(returned_peaks):
                            try:
                                adjusted = max(0.0, min(float(duration), float(returned_peak.get("peak_time", st.session_state.manual_peak_moments[peak_index].get("edited_peak_time", 0)))))
                            except (TypeError, ValueError, AttributeError):
                                continue
                            st.session_state.manual_peak_moments[peak_index]["edited_peak_time"] = round(adjusted, 1)
                            st.session_state.manual_peak_moments[peak_index]["peak_time"] = round(adjusted, 1)

                    st.session_state.manual_timeline_last_event = event_id

            selected_range = tuple(st.session_state.manual_range_slider)

            # Snap to the timeline resolution, then clamp to the exact video
            # duration. Rounding the final slider position must never create
            # an end time a fraction beyond the source video.
            start_time = min(
                duration,
                max(0.0, snap_time(selected_range[0], slider_step))
            )
            end_time = min(
                duration,
                max(0.0, snap_time(selected_range[1], slider_step))
            )
            clip_duration = max(0.0, end_time - start_time)

            time_col_a, time_col_b, time_col_c = st.columns(3)
            with time_col_a:
                st.metric("Start", format_time(start_time))
            with time_col_b:
                st.metric("End", format_time(end_time))
            with time_col_c:
                st.metric("Length", format_time(clip_duration))

            st.markdown("**Selected Range Preview**")
            st.video(
                str(input_path),
                start_time=int(start_time),
                end_time=max(int(start_time) + 1, int(end_time))
            )

            if st.button(
                "Confirm Short",
                type="primary",
                disabled=(end_time <= start_time),
                key="confirm_manual_range"
            ):
                st.session_state.clip_counter += 1
                st.session_state.manual_clips.append({
                    "id": st.session_state.clip_counter,
                    "start": round(start_time, 2),
                    "end": round(end_time, 2)
                })
                st.rerun()

        if st.session_state.manual_clips:
            st.divider()
            st.markdown("**Confirmed Shorts**")

            total_selected = 0.0
            invalid_selection_reasons = []

            for index, clip in enumerate(st.session_state.manual_clips):
                clip_duration = float(clip["end"]) - float(clip["start"])
                total_selected += max(0.0, clip_duration)

                item_col, remove_col = st.columns([5, 1])
                with item_col:
                    st.markdown(
                        f"**Short {index + 1}**  ·  "
                        f"{format_time(clip['start'])} – "
                        f"{format_time(clip['end'])}  ·  "
                        f"{format_time(max(0.0, clip_duration))}"
                    )

                with remove_col:
                    if st.button(
                        "Remove",
                        key=f"remove_manual_{clip['id']}"
                    ):
                        st.session_state.manual_clips.pop(index)
                        st.rerun()

                if clip_duration <= 0:
                    invalid_selection_reasons.append(
                        f"Short {index + 1}: end must be after start."
                    )
                elif float(clip["start"]) < 0:
                    invalid_selection_reasons.append(
                        f"Short {index + 1}: start is before the video."
                    )
                elif float(clip["end"]) > duration + 0.05:
                    invalid_selection_reasons.append(
                        f"Short {index + 1}: end is beyond the video duration."
                    )

            st.caption(
                f"{len(st.session_state.manual_clips)} Shorts confirmed  ·  "
                f"Total duration: {format_time(total_selected)}"
            )

            if invalid_selection_reasons:
                for reason in invalid_selection_reasons:
                    st.warning(reason)

            # Keep the action clickable whenever at least one Short is
            # confirmed. Invalid ranges are reported after the click rather
            # than silently leaving the user with a disabled button.
            if st.button(
                "Create My Selected Shorts",
                type="primary",
                disabled=(len(st.session_state.manual_clips) == 0),
                key="create_confirmed_manual_shorts"
            ):
                try:
                    keyword_terms(metadata_keywords)
                    selected_clips = []

                    for index, clip in enumerate(st.session_state.manual_clips, start=1):
                        start = min(duration, max(0.0, float(clip["start"])))
                        end = min(duration, max(0.0, float(clip["end"])))

                        if end <= start:
                            raise RuntimeError(
                                f"Short {index} has an invalid range: "
                                f"{format_time(start)} – {format_time(end)}."
                            )

                        selected_clips.append({
                            "start": round(start, 2),
                            "duration": round(end - start, 2),
                            "reason": "Manually selected by user."
                        })

                    with st.spinner(
                        f"Starting creation of {len(selected_clips)} selected Short(s)..."
                    ):
                        process_selected_clips(
                            input_path,
                            safe_name,
                            selected_clips,
                            keep_audio
                        )

                except Exception as error:
                    st.error("Manual processing failed.")
                    st.code(str(error))
        else:
            st.info(
                "Move both handles to set the start and end, then click "
                "Confirm Short. You can confirm multiple Shorts before creating them."
            )


render_saved_shorts_results()
render_youtube_results()
