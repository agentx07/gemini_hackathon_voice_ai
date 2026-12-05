"""One spoken reply for every browser. Chrome, Edge, and Firefox just play the audio."""

import asyncio

import edge_tts

VOICES = {
    "en": "en-IN-NeerjaNeural",
    "hi": "hi-IN-SwaraNeural",
    "ta": "ta-IN-PallaviNeural",
    "te": "te-IN-ShrutiNeural",
    "kn": "kn-IN-SapnaNeural",
    "ml": "ml-IN-SobhanaNeural",
    "gu": "gu-IN-DhwaniNeural",
    "mr": "mr-IN-AarohiNeural",
    "bn": "bn-IN-TanishaaNeural",
    "as": "as-IN-YashicaNeural",
    "pa": "pa-IN-VaaniNeural",
    "or": "or-IN-SubhasiniNeural",
    "ur": "ur-IN-GulNeural",
    "ne": "ne-NP-HemkalaNeural",
}


def voice_for(language: str) -> str:
    code = (language or "en").lower().split("-")[0]
    return VOICES.get(code, VOICES["en"])


async def _mp3(text: str, voice: str) -> bytes:
    communicate = edge_tts.Communicate(text, voice, rate="-8%")
    parts: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            parts.append(chunk["data"])
    return b"".join(parts)


def synthesize(text: str, language: str) -> bytes:
    spoken = " ".join(text.split())[:700]
    if not spoken:
        return b""
    voice = voice_for(language)

    async def run() -> bytes:
        try:
            audio = await _mp3(spoken, voice)
        except Exception:
            if voice == VOICES["en"]:
                raise
            audio = await _mp3(spoken, VOICES["en"])
        return audio

    return asyncio.run(run())
