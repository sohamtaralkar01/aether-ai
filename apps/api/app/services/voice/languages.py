"""100-language catalog for Gemini Live multilingual voice sessions.

Notes:
- Auto-detect (`auto`) lets Gemini Live detect the spoken language and code-switching dynamically.
- English (`en`), Hindi (`hi`), and Hinglish (`hi-en`) have been live-tested with a real mic.
  Additional languages rely on Gemini Live's native multilingual support and have not been
  individually live-tested in this repository.
"""

from typing import TypedDict


class VoiceLanguage(TypedDict):
    code: str
    name: str
    native_name: str


SUPPORTED_VOICE_LANGUAGES: list[VoiceLanguage] = [
    {"code": "auto", "name": "Auto-detect (100 languages)", "native_name": "Auto"},
    {"code": "en", "name": "English", "native_name": "English"},
    {"code": "hi", "name": "Hindi", "native_name": "हिन्दी"},
    {"code": "hi-en", "name": "Hinglish", "native_name": "Hinglish"},
    {"code": "mr", "name": "Marathi", "native_name": "मराठी"},
    {"code": "bn", "name": "Bengali", "native_name": "বাংলা"},
    {"code": "ta", "name": "Tamil", "native_name": "தமிழ்"},
    {"code": "te", "name": "Telugu", "native_name": "తెలుగు"},
    {"code": "gu", "name": "Gujarati", "native_name": "ગુજરાતી"},
    {"code": "kn", "name": "Kannada", "native_name": "ಕನ್ನಡ"},
    {"code": "ml", "name": "Malayalam", "native_name": "മലയാളം"},
    {"code": "pa", "name": "Punjabi", "native_name": "ਪੰਜਾਬੀ"},
    {"code": "or", "name": "Odia", "native_name": "ଓଡ଼ିଆ"},
    {"code": "as", "name": "Assamese", "native_name": "অসমীয়া"},
    {"code": "ur", "name": "Urdu", "native_name": "اردو"},
    {"code": "ne", "name": "Nepali", "native_name": "नेपाली"},
    {"code": "si", "name": "Sinhala", "native_name": "සිංහල"},
    {"code": "sa", "name": "Sanskrit", "native_name": "संस्कृतम्"},
    {"code": "sd", "name": "Sindhi", "native_name": "سنڌي"},
    {"code": "kok", "name": "Konkani", "native_name": "कोंकणी"},
    {"code": "mai", "name": "Maithili", "native_name": "मैथिली"},
    {"code": "ks", "name": "Kashmiri", "native_name": "कॉशुर"},
    {"code": "es", "name": "Spanish", "native_name": "Español"},
    {"code": "fr", "name": "French", "native_name": "Français"},
    {"code": "de", "name": "German", "native_name": "Deutsch"},
    {"code": "it", "name": "Italian", "native_name": "Italiano"},
    {"code": "pt", "name": "Portuguese", "native_name": "Português"},
    {"code": "ru", "name": "Russian", "native_name": "Русский"},
    {"code": "zh", "name": "Chinese (Mandarin)", "native_name": "中文"},
    {"code": "yue", "name": "Cantonese", "native_name": "粵語"},
    {"code": "ja", "name": "Japanese", "native_name": "日本語"},
    {"code": "ko", "name": "Korean", "native_name": "한국어"},
    {"code": "ar", "name": "Arabic", "native_name": "العربية"},
    {"code": "tr", "name": "Turkish", "native_name": "Türkçe"},
    {"code": "fa", "name": "Persian (Farsi)", "native_name": "فارسی"},
    {"code": "he", "name": "Hebrew", "native_name": "עברית"},
    {"code": "nl", "name": "Dutch", "native_name": "Nederlands"},
    {"code": "pl", "name": "Polish", "native_name": "Polski"},
    {"code": "uk", "name": "Ukrainian", "native_name": "Українська"},
    {"code": "cs", "name": "Czech", "native_name": "Čeština"},
    {"code": "sk", "name": "Slovak", "native_name": "Slovenčina"},
    {"code": "hu", "name": "Hungarian", "native_name": "Magyar"},
    {"code": "ro", "name": "Romanian", "native_name": "Română"},
    {"code": "bg", "name": "Bulgarian", "native_name": "Български"},
    {"code": "hr", "name": "Croatian", "native_name": "Hrvatski"},
    {"code": "sr", "name": "Serbian", "native_name": "Српски"},
    {"code": "sl", "name": "Slovenian", "native_name": "Slovenščina"},
    {"code": "el", "name": "Greek", "native_name": "Ελληνικά"},
    {"code": "sv", "name": "Swedish", "native_name": "Svenska"},
    {"code": "da", "name": "Danish", "native_name": "Dansk"},
    {"code": "no", "name": "Norwegian", "native_name": "Norsk"},
    {"code": "fi", "name": "Finnish", "native_name": "Suomi"},
    {"code": "is", "name": "Icelandic", "native_name": "Íslenska"},
    {"code": "ca", "name": "Catalan", "native_name": "Català"},
    {"code": "eu", "name": "Basque", "native_name": "Euskara"},
    {"code": "gl", "name": "Galician", "native_name": "Galego"},
    {"code": "ga", "name": "Irish", "native_name": "Gaeilge"},
    {"code": "cy", "name": "Welsh", "native_name": "Cymraeg"},
    {"code": "mt", "name": "Maltese", "native_name": "Malti"},
    {"code": "et", "name": "Estonian", "native_name": "Eesti"},
    {"code": "lv", "name": "Latvian", "native_name": "Latviešu"},
    {"code": "lt", "name": "Lithuanian", "native_name": "Lietuvių"},
    {"code": "sq", "name": "Albanian", "native_name": "Shqip"},
    {"code": "mk", "name": "Macedonian", "native_name": "Македонски"},
    {"code": "bs", "name": "Bosnian", "native_name": "Bosanski"},
    {"code": "vi", "name": "Vietnamese", "native_name": "Tiếng Việt"},
    {"code": "th", "name": "Thai", "native_name": "ไทย"},
    {"code": "id", "name": "Indonesian", "native_name": "Bahasa Indonesia"},
    {"code": "ms", "name": "Malay", "native_name": "Bahasa Melayu"},
    {"code": "tl", "name": "Filipino (Tagalog)", "native_name": "Filipino"},
    {"code": "my", "name": "Burmese", "native_name": "မြန်မာ"},
    {"code": "km", "name": "Khmer", "native_name": "ខ្មែរ"},
    {"code": "lo", "name": "Lao", "native_name": "ລາວ"},
    {"code": "mn", "name": "Mongolian", "native_name": "Монгол"},
    {"code": "ka", "name": "Georgian", "native_name": "ქართული"},
    {"code": "hy", "name": "Armenian", "native_name": "Հայերեն"},
    {"code": "az", "name": "Azerbaijani", "native_name": "Azərbaycan"},
    {"code": "kk", "name": "Kazakh", "native_name": "Қазақ"},
    {"code": "uz", "name": "Uzbek", "native_name": "Oʻzbek"},
    {"code": "ky", "name": "Kyrgyz", "native_name": "Кыргызча"},
    {"code": "tg", "name": "Tajik", "native_name": "Тоҷикӣ"},
    {"code": "ps", "name": "Pashto", "native_name": "پښتو"},
    {"code": "sw", "name": "Swahili", "native_name": "Kiswahili"},
    {"code": "am", "name": "Amharic", "native_name": "አማርኛ"},
    {"code": "ha", "name": "Hausa", "native_name": "Hausa"},
    {"code": "yo", "name": "Yoruba", "native_name": "Yorùbá"},
    {"code": "ig", "name": "Igbo", "native_name": "Igbo"},
    {"code": "zu", "name": "Zulu", "native_name": "isiZulu"},
    {"code": "xh", "name": "Xhosa", "native_name": "isiXhosa"},
    {"code": "af", "name": "Afrikaans", "native_name": "Afrikaans"},
    {"code": "so", "name": "Somali", "native_name": "Soomaali"},
    {"code": "rw", "name": "Kinyarwanda", "native_name": "Ikinyarwanda"},
    {"code": "mg", "name": "Malagasy", "native_name": "Malagasy"},
    {"code": "sn", "name": "Shona", "native_name": "chiShona"},
    {"code": "eo", "name": "Esperanto", "native_name": "Esperanto"},
    {"code": "la", "name": "Latin", "native_name": "Latina"},
    {"code": "ht", "name": "Haitian Creole", "native_name": "Kreyòl Ayisyen"},
    {"code": "haw", "name": "Hawaiian", "native_name": "ʻŌlelo Hawaiʻi"},
    {"code": "mi", "name": "Maori", "native_name": "Te Reo Māori"},
    {"code": "sm", "name": "Samoan", "native_name": "Gagana Sāmoa"},
    {"code": "ceb", "name": "Cebuano", "native_name": "Sinugboanon"},
]

LANGUAGE_BY_CODE: dict[str, VoiceLanguage] = {lang["code"]: lang for lang in SUPPORTED_VOICE_LANGUAGES}


def resolve_voice_language(raw_code: str | None) -> VoiceLanguage:
    code = (raw_code or "auto").strip().lower()
    return LANGUAGE_BY_CODE.get(code, LANGUAGE_BY_CODE["auto"])
