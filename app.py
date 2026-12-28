import asyncio
import json
import re
import subprocess
import tempfile
from pathlib import Path

import edge_tts
import imageio_ffmpeg
import streamlit as st

st.set_page_config(page_title="Awaaz Studio", page_icon="🎙️")


@st.cache_data(ttl=3600)
def saari_awaazein():
    return asyncio.run(edge_tts.list_voices())


async def banao(parts):
    clips = []
    for text, voice, speed, pitch in parts:
        tts = edge_tts.Communicate(text, voice, rate=f"{speed:+d}%", pitch=f"{pitch:+d}Hz")
        data = bytearray()
        async for chunk in tts.stream():
            if chunk["type"] == "audio":
                data.extend(chunk["data"])
        clips.append(bytes(data))
    return clips


def jodo(clips, pause, bg, volume):
    """Dialogues ke beech gap daalo aur background sound milao."""
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error"]
        graph = ""
        for i, clip in enumerate(clips):
            path = folder / f"{i}.mp3"
            path.write_bytes(clip)
            cmd += ["-i", str(path)]
            graph += f"[{i}:a]aresample=44100,apad=pad_dur={pause}[a{i}];"
        n = len(clips)
        graph += "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[talk]"
        out_label = "[talk]"
        if bg:
            path = folder / "bg"
            path.write_bytes(bg)
            cmd += ["-stream_loop", "-1", "-i", str(path)]
            graph += (f";[{n}:a]aresample=44100,volume={volume / 100}[music];"
                      "[talk][music]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[mix]")
            out_label = "[mix]"
        out = folder / "out.mp3"
        cmd += ["-filter_complex", graph, "-map", out_label, "-b:a", "128k", str(out)]
        subprocess.run(cmd, check=True, capture_output=True)
        return out.read_bytes()


# naam: (speed %, pitch Hz)
TYPES = {
    "Normal": (0, 0), "Kahani sunane wala": (-10, -4), "Bachcha": (5, 30),
    "Buzurg": (-20, -10), "Bhoot / chudail": (-25, -20), "Villain": (-10, -16),
    "Hero": (0, -4), "Dara hua": (20, 12), "Gussa": (15, 6),
    "Udaas": (-20, -6), "Khush": (10, 10), "Phone / rahasya": (-15, -10),
}


def type_badlo(n):
    st.session_state[f"s{n}"], st.session_state[f"p{n}"] = TYPES[st.session_state[f"t{n}"]]


def kirdar(n, i):
    """Ek character ki bhasha, awaaz, type, speed aur pitch."""
    state = st.session_state
    voices = saari_awaazein()
    locales = sorted({v["Locale"] for v in voices})
    state.setdefault(f"l{n}", "hi-IN" if "hi-IN" in locales else locales[0])
    state.setdefault(f"s{n}", 0)
    state.setdefault(f"p{n}", 0)
    locale = st.selectbox(f"{n}: bhasha", locales, key=f"l{n}")
    # Hindi ke saath Multilingual awaazein bhi dikhao
    info = {v["ShortName"]: v for v in voices if v["Locale"] == locale
            or (locale == "hi-IN" and "Multilingual" in v["ShortName"])}
    if state.get(f"v{n}") not in info:
        state[f"v{n}"] = list(info)[i % len(info)]
    voice = st.selectbox(
        f"{n}: awaaz", list(info), key=f"v{n}",
        format_func=lambda x: f'{x.split("-", 2)[-1].replace("Neural", "")} ({info[x]["Gender"]}, {info[x]["Locale"]})')
    st.selectbox(f"{n}: awaaz ka type", list(TYPES), key=f"t{n}", on_change=type_badlo, args=(n,))
    speed = st.slider(f"{n}: speed (%)", -50, 50, key=f"s{n}")
    pitch = st.slider(f"{n}: pitch (Hz)", -50, 50, key=f"p{n}")
    return voice, speed, pitch


def chalao(parts):
    st.session_state.pop("audio", None)
    try:
        with st.spinner("Awaaz ban rahi hai..."):
            clips = asyncio.run(banao(parts))
            st.session_state.audio = jodo(clips, pause, bg.getvalue() if bg else None, volume)
    except Exception as e:
        st.error(f"Awaaz nahi ban payi, dobara koshish kijiye. ({e})")


st.title("Awaaz Studio")
try:
    saari_awaazein()
except Exception as e:
    st.error(f"Awaazon ki list nahi aayi. Page refresh kijiye. ({e})")
    st.stop()

saved = st.file_uploader("Saved characters kholiye (optional)", type=["json"])
if saved and st.session_state.get("loaded") != saved.file_id:
    try:
        st.session_state.update(json.loads(saved.getvalue()))
        st.session_state.loaded = saved.file_id
    except ValueError:
        st.error("Yeh characters file padhi nahi ja saki.")

mode = st.radio("Mode", ["Ek awaaz", "Kai awaazein (baatcheet)"], horizontal=True)
pause = st.slider("Dialogue ke beech gap (second)", 0.0, 2.0, 0.4, 0.1)
bg = st.file_uploader("Background music ya sound (optional)", type=["mp3", "wav", "m4a"])
volume = st.slider("Background volume (%)", 0, 100, 15)

if mode == "Ek awaaz":
    setting = kirdar("Awaaz", 0)
    text = st.text_area("Aapka text", height=220, max_chars=10000)
    if st.button("Awaaz banaiye", type="primary"):
        if text.strip():
            chalao([(text, *setting)])
        else:
            st.warning("Pehle kuch text likhiye.")
else:
    script = st.text_area("Har line mein 'Naam: baat' likhiye", height=220, max_chars=10000,
                          value="Ravi: नमस्ते, आप कैसी हैं?\nMeera: मैं ठीक हूँ, धन्यवाद।")
    lines, naam = [], "Speaker"
    for line in script.splitlines():
        line = line.strip()
        match = re.match(r"^([^:]{1,20}):\s*(.*)$", line)
        if match:
            naam, line = match.group(1).strip(), match.group(2)
        if re.search(r"\w", line):
            lines.append((naam, line))
    setting = {}
    for i, n in enumerate(dict.fromkeys(n for n, _ in lines)):
        with st.expander(n):
            setting[n] = kirdar(n, i)
    if setting:
        cast = {f"{k}{n}": st.session_state[f"{k}{n}"] for n in setting for k in "lvtsp"}
        st.download_button("Characters save kijiye", json.dumps(cast), "characters.json")
    if st.button("Baatcheet banaiye", type="primary"):
        if lines:
            chalao([(t, *setting[n]) for n, t in lines])
        else:
            st.warning("Pehle kuch text likhiye.")

if "audio" in st.session_state:
    st.audio(st.session_state.audio, format="audio/mp3")
    st.download_button("MP3 download kijiye", st.session_state.audio, "awaaz.mp3", "audio/mpeg")
