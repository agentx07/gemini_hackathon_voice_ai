"""Spoken day words and the language of one clip. No network. These are the failures seen in a real chat."""

import pytest

from app.understand import days_from_words, language_from_clip


@pytest.mark.parametrize(
    "text,days",
    [
        ("ondu dina", 1),  # Kannada: the day never changed from 2 in the real chat
        ("char din me", 4),  # Hindi, romanised: the reply stayed on 2 days
        ("एक दिन में चाहिए", 1),
        ("दो दिन में चाहिए", 2),
        ("चार दिन में", 4),
        ("ಎರಡು ದಿನ", 2),
        ("ಒಂದು ದಿನದಲ್ಲಿ", 1),
        ("நான்கு நாள்", 4),
        ("రెండు రోజులు", 2),
        ("want it in one day", 1),
        ("in four days please", 4),
        ("2 din", 2),
        ("don divas", 2),
        ("be divas", 2),
        ("I do not want it", None),  # "do" is an English word, and there is no day word
        ("be careful with the rice", None),
        ("four times a day", None),  # "four" is not next to "day"
        ("", None),
    ],
)
def test_day_words(text, days):
    assert days_from_words(text) == days


@pytest.mark.parametrize(
    "transcript,model,session,want",
    [
        ("char din me", "en", "kn", "hi"),  # was Kannada, because the session was Kannada
        ("one in one day", "en", "hi", "en"),  # switched to English: follow it
        ("want it in one day", "en", "hi", "en"),
        ("ondu dina", "kn", "hi", "kn"),  # switched to Kannada: follow it
        ("char din me", "hi", "kn", "hi"),
        ("दो दिन में चाहिए", "hi", "kn", "hi"),
        ("ಎರಡು ದಿನ", "kn", "hi", "kn"),
        ("எனக்கு அரிசி வேணும்", "ta", "hi", "ta"),
        ("मुझे 2 kg rice चाहिए", "hi", "en", "hi"),
        ("மகன் 2 kg rice", "ta", "kn", "ta"),
        ("tandul pahije", "mr", "hi", "mr"),
        ("2 kg rice please", "en", "kn", "en"),  # English clip in a Kannada session is English
        ("ok", "en", "kn", "kn"),  # a lone agreement word that belongs to no language keeps the conversation's
        ("yes", "en", "hi", "hi"),
        ("haan", "en", "kn", "hi"),  # haan is a Hindi word, so a Hindi reply
        ("haan", "hi", "kn", "hi"),  # but if the model heard Hindi, it is Hindi
    ],
)
def test_language_follows_the_latest_clip(transcript, model, session, want):
    assert language_from_clip(transcript, model, session) == want


@pytest.mark.parametrize(
    "transcript,model,session,want",
    [
        ("इन टू डेज़", "en", "hi", "en"),  # English heard, but written in Devanagari: it was answered in Hindi
        ("इन दो दिनों में", "en", "hi", "en"),
        ("मुझे दो किलो चावल दो दिन में चाहिए", "en", "hi", "en"),
        ("हाँ", "en", "kn", "hi"),  # a lone Hindi yes is Hindi
        ("दो दिन में चाहिए", "hi", "kn", "hi"),
        ("दोन दिवसात", "mr", "hi", "mr"),
    ],
)
def test_model_language_beats_the_script_it_wrote(transcript, model, session, want):
    assert language_from_clip(transcript, model, session) == want
