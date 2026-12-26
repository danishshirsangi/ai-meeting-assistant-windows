"""Best-effort local Hindi-to-Roman transliteration; preserve existing English."""
import re
import unicodedata

# Common spoken forms use familiar Hinglish spelling, not academic transliteration.
WORDS = {
    "मैं": "main", "मुझे": "mujhe", "मेरा": "mera", "मेरी": "meri", "मेरे": "mere",
    "हम": "hum", "हमें": "humein", "आप": "aap", "आपको": "aapko", "तुम": "tum",
    "यह": "yeh", "वह": "woh", "ये": "ye", "वो": "woh", "क्या": "kya",
    "क्यों": "kyun", "कैसे": "kaise", "कब": "kab", "कहाँ": "kahan",
    "है": "hai", "हैं": "hain", "हूँ": "hoon", "हूं": "hoon", "था": "tha",
    "नहीं": "nahi", "हाँ": "haan", "और": "aur", "में": "mein", "से": "se",
    "के": "ke", "की": "ki", "का": "ka", "को": "ko", "भी": "bhi",
    "तो": "toh", "करना": "karna", "करने": "karne", "करो": "karo",
    "कर": "kar", "रहा": "raha", "रही": "rahi", "रहे": "rahe",
    "समझना": "samajhna", "बताओ": "batao", "चाहिए": "chahiye",
    "चाहता": "chahta", "चाहती": "chahti", "सकते": "sakte", "सकता": "sakta",
    "डेटा": "data", "डाटा": "data", "पाइपलाइन": "pipeline", "क्वेरी": "query",
    "मॉडल": "model", "इंटरव्यू": "interview", "ड्रॉपडाउन": "dropdown",
    "स्क्रॉल": "scroll", "फिक्स": "fix", "एपीआई": "API", "कीज": "keys",
}
CONSONANTS = dict(zip(
    "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह",
    "k kh g gh ng ch chh j jh ny t th d dh n t th d dh n p ph b bh m y r l v sh sh s h".split(),
))
NUKTA = {"क": "q", "ख": "kh", "ग": "gh", "ज": "z", "ड": "r", "ढ": "rh", "फ": "f", "य": "y"}
VOWELS = dict(zip("अआइईउऊऋएऐओऔऑऍ", "a aa i ee u oo ri e ai o au o e".split()))
SIGNS = dict(zip("ािीुूृेैोौॉॅ", "a i i u u ri e ai o au o e".split()))
MARKS = {"ं": "n", "ँ": "n", "ः": "h", "्": "", "़": "", "ऽ": "'", "।": ".", "॥": "."}


def _word(word):
    if word in WORDS:
        return WORDS[word]
    chars = unicodedata.normalize("NFD", word)
    parts = []
    i = 0
    while i < len(chars):
        char = chars[i]
        i += 1
        if char in CONSONANTS:
            sound = CONSONANTS[char]
            if i < len(chars) and chars[i] == "़":
                sound = NUKTA.get(char, sound)
                i += 1
            if i < len(chars) and chars[i] in SIGNS:
                sound += SIGNS[chars[i]]
                i += 1
            elif i < len(chars) and chars[i] == "्":
                i += 1
            elif i < len(chars):
                sound += "a"
            parts.append(sound)
        elif char in VOWELS:
            parts.append(VOWELS[char])
        elif char in MARKS:
            parts.append(MARKS[char])
        elif char.isdecimal():
            parts.append(str(unicodedata.decimal(char)))
        else:
            # Unknown Devanagari marks should not leak into Roman-script prose.
            if not unicodedata.category(char).startswith("M"):
                parts.append(char)
    return "".join(parts)


def romanize_hindi(text):
    """Convert Hindi words locally, without translation or extra API requests."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("।", ".").replace("॥", ".")
    return re.sub(r"[\u0900-\u097f]+", lambda match: _word(match.group()), text)
