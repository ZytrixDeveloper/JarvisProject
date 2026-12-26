"""Every language Jarvis can both hear (Whisper) and speak (Microsoft's neural voices): its own name, a
greeting, and its voices. The first voice is the usual one, the others step in when it isn't available."""
import re

# code: (name in that language, greeting, voices)
LANGUAGES = {
    "en": ("English", "Hello, how can I help?", "en-GB-RyanNeural en-GB-OliverNeural en-US-AndrewNeural en-US-GuyNeural"),
    "sk": ("Slovenčina", "Dobrý deň, ako vám pomôžem?", "sk-SK-LukasNeural sk-SK-ViktoriaNeural"),
    "cs": ("Čeština", "Dobrý den, jak vám pomohu?", "cs-CZ-AntoninNeural cs-CZ-VlastaNeural"),
    "de": ("Deutsch", "Guten Tag, wie kann ich helfen?", "de-DE-ChristophNeural de-DE-ConradNeural de-AT-JonasNeural de-DE-TanjaNeural"),
    "pl": ("Polski", "Dzień dobry, jak mogę pomóc?", "pl-PL-MarekNeural pl-PL-ZofiaNeural"),
    "hu": ("Magyar", "Jó napot, miben segíthetek?", "hu-HU-TamasNeural hu-HU-NoemiNeural"),
    "fr": ("Français", "Bonjour, comment puis-je aider ?", "fr-FR-YvesNeural fr-FR-HenriNeural fr-CA-AntoineNeural fr-FR-YvetteNeural"),
    "es": ("Español", "Hola, ¿en qué puedo ayudar?", "es-ES-AlvaroNeural es-ES-ElviraNeural es-MX-JorgeNeural"),
    "it": ("Italiano", "Buongiorno, come posso aiutare?", "it-IT-DiegoNeural it-IT-IsabellaNeural"),
    "pt": ("Português", "Olá, como posso ajudar?", "pt-BR-AntonioNeural pt-PT-DuarteNeural pt-PT-RaquelNeural"),
    "nl": ("Nederlands", "Goedendag, hoe kan ik helpen?", "nl-NL-MaartenNeural nl-BE-ArnaudNeural nl-NL-ColetteNeural"),
    "uk": ("Українська", "Добрий день, чим можу допомогти?", "uk-UA-OstapNeural uk-UA-PolinaNeural"),
    "ru": ("Русский", "Здравствуйте, чем могу помочь?", "ru-RU-DmitryNeural ru-RU-SvetlanaNeural"),
    "hr": ("Hrvatski", "Dobar dan, kako mogu pomoći?", "hr-HR-SreckoNeural hr-HR-GabrijelaNeural"),
    "sr": ("Српски", "Добар дан, како могу да помогнем?", "sr-RS-NicholasNeural sr-RS-SophieNeural"),
    "bs": ("Bosanski", "Dobar dan, kako mogu pomoći?", "bs-BA-GoranNeural bs-BA-VesnaNeural"),
    "sl": ("Slovenščina", "Dober dan, kako lahko pomagam?", "sl-SI-RokNeural sl-SI-PetraNeural"),
    "mk": ("Македонски", "Добар ден, како можам да помогнам?", "mk-MK-AleksandarNeural mk-MK-MarijaNeural"),
    "bg": ("Български", "Добър ден, с какво мога да помогна?", "bg-BG-BorislavNeural bg-BG-KalinaNeural"),
    "ro": ("Română", "Bună ziua, cu ce pot ajuta?", "ro-RO-EmilNeural ro-RO-AlinaNeural"),
    "el": ("Ελληνικά", "Γεια σας, πώς μπορώ να βοηθήσω;", "el-GR-NestorasNeural el-GR-AthinaNeural"),
    "sq": ("Shqip", "Mirëdita, si mund të ndihmoj?", "sq-AL-IlirNeural sq-AL-AnilaNeural"),
    "tr": ("Türkçe", "Merhaba, nasıl yardımcı olabilirim?", "tr-TR-AhmetNeural tr-TR-EmelNeural"),
    "sv": ("Svenska", "Hej, hur kan jag hjälpa till?", "sv-SE-MattiasNeural sv-SE-SofieNeural"),
    "no": ("Norsk", "Hei, hvordan kan jeg hjelpe?", "nb-NO-FinnNeural nb-NO-PernilleNeural"),
    "da": ("Dansk", "Hej, hvordan kan jeg hjælpe?", "da-DK-JeppeNeural da-DK-ChristelNeural"),
    "fi": ("Suomi", "Hei, miten voin auttaa?", "fi-FI-HarriNeural fi-FI-NooraNeural"),
    "is": ("Íslenska", "Halló, hvernig get ég aðstoðað?", "is-IS-GunnarNeural is-IS-GudrunNeural"),
    "et": ("Eesti", "Tere, kuidas saan aidata?", "et-EE-KertNeural et-EE-AnuNeural"),
    "lv": ("Latviešu", "Labdien, kā varu palīdzēt?", "lv-LV-NilsNeural lv-LV-EveritaNeural"),
    "lt": ("Lietuvių", "Laba diena, kuo galiu padėti?", "lt-LT-LeonasNeural lt-LT-OnaNeural"),
    "ca": ("Català", "Hola, com puc ajudar?", "ca-ES-EnricNeural ca-ES-JoanaNeural"),
    "gl": ("Galego", "Ola, como podo axudar?", "gl-ES-RoiNeural gl-ES-SabelaNeural"),
    "cy": ("Cymraeg", "Helo, sut alla i helpu?", "cy-GB-AledNeural cy-GB-NiaNeural"),
    "mt": ("Malti", "Bonġu, kif nista' ngħin?", "mt-MT-JosephNeural mt-MT-GraceNeural"),
    "ar": ("العربية", "مرحبا، كيف يمكنني المساعدة؟", "ar-SA-HamedNeural ar-EG-ShakirNeural ar-SA-ZariyahNeural"),
    "he": ("עברית", "שלום, איך אפשר לעזור?", "he-IL-AvriNeural he-IL-HilaNeural"),
    "fa": ("فارسی", "سلام، چطور می‌توانم کمک کنم؟", "fa-IR-FaridNeural fa-IR-DilaraNeural"),
    "ps": ("پښتو", "سلام، څنګه مرسته کولی شم؟", "ps-AF-GulNawazNeural ps-AF-LatifaNeural"),
    "ur": ("اردو", "السلام علیکم، میں کیسے مدد کر سکتا ہوں؟", "ur-PK-AsadNeural ur-IN-SalmanNeural ur-PK-UzmaNeural"),
    "hi": ("हिन्दी", "नमस्ते, मैं कैसे मदद कर सकता हूँ?", "hi-IN-MadhurNeural hi-IN-SwaraNeural"),
    "bn": ("বাংলা", "নমস্কার, আমি কীভাবে সাহায্য করতে পারি?", "bn-BD-PradeepNeural bn-IN-BashkarNeural bn-BD-NabanitaNeural"),
    "gu": ("ગુજરાતી", "નમસ્તે, હું કેવી રીતે મદદ કરી શકું?", "gu-IN-NiranjanNeural gu-IN-DhwaniNeural"),
    "mr": ("मराठी", "नमस्कार, मी कशी मदत करू शकतो?", "mr-IN-ManoharNeural mr-IN-AarohiNeural"),
    "ne": ("नेपाली", "नमस्ते, म कसरी मद्दत गर्न सक्छु?", "ne-NP-SagarNeural ne-NP-HemkalaNeural"),
    "ta": ("தமிழ்", "வணக்கம், நான் எப்படி உதவலாம்?", "ta-IN-ValluvarNeural ta-LK-KumarNeural ta-IN-PallaviNeural"),
    "te": ("తెలుగు", "నమస్కారం, నేను ఎలా సహాయం చేయగలను?", "te-IN-MohanNeural te-IN-ShrutiNeural"),
    "kn": ("ಕನ್ನಡ", "ನಮಸ್ಕಾರ, ನಾನು ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?", "kn-IN-GaganNeural kn-IN-SapnaNeural"),
    "ml": ("മലയാളം", "നമസ്കാരം, ഞാൻ എങ്ങനെ സഹായിക്കണം?", "ml-IN-MidhunNeural ml-IN-SobhanaNeural"),
    "si": ("සිංහල", "ආයුබෝවන්, මට කෙසේ උදව් කළ හැකිද?", "si-LK-SameeraNeural si-LK-ThiliniNeural"),
    "zh": ("中文", "你好，有什么可以帮忙的吗？", "zh-CN-YunxiNeural zh-CN-YunyangNeural zh-CN-XiaoxiaoNeural zh-TW-YunJheNeural"),
    "ja": ("日本語", "こんにちは、何かお手伝いしましょうか。", "ja-JP-KeitaNeural ja-JP-NanamiNeural"),
    "ko": ("한국어", "안녕하세요, 무엇을 도와드릴까요?", "ko-KR-InJoonNeural ko-KR-HyunsuMultilingualNeural ko-KR-SunHiNeural"),
    "vi": ("Tiếng Việt", "Xin chào, tôi có thể giúp gì?", "vi-VN-NamMinhNeural vi-VN-HoaiMyNeural"),
    "th": ("ไทย", "สวัสดีครับ มีอะไรให้ช่วยไหม", "th-TH-NiwatNeural th-TH-PremwadeeNeural"),
    "id": ("Bahasa Indonesia", "Halo, ada yang bisa saya bantu?", "id-ID-ArdiNeural id-ID-GadisNeural"),
    "ms": ("Bahasa Melayu", "Helo, apa yang boleh saya bantu?", "ms-MY-OsmanNeural ms-MY-YasminNeural"),
    "tl": ("Filipino", "Kumusta, paano ako makakatulong?", "fil-PH-AngeloNeural fil-PH-BlessicaNeural"),
    "jw": ("Basa Jawa", "Halo, aku bisa mbantu apa?", "jv-ID-DimasNeural jv-ID-SitiNeural"),
    "su": ("Basa Sunda", "Halo, aya anu tiasa dibantu?", "su-ID-JajangNeural su-ID-TutiNeural"),
    "km": ("ខ្មែរ", "សួស្តី តើខ្ញុំអាចជួយអ្វីបាន?", "km-KH-PisethNeural km-KH-SreymomNeural"),
    "lo": ("ລາວ", "ສະບາຍດີ ຂ້ອຍຊ່ວຍຫຍັງໄດ້ແດ່?", "lo-LA-ChanthavongNeural lo-LA-KeomanyNeural"),
    "my": ("မြန်မာ", "မင်္ဂလာပါ၊ ဘာကူညီပေးရမလဲ။", "my-MM-ThihaNeural my-MM-NilarNeural"),
    "mn": ("Монгол", "Сайн байна уу, юугаар туслах вэ?", "mn-MN-BataaNeural mn-MN-YesuiNeural"),
    "ka": ("ქართული", "გამარჯობა, რით შემიძლია დაგეხმაროთ?", "ka-GE-GiorgiNeural ka-GE-EkaNeural"),
    "az": ("Azərbaycanca", "Salam, necə kömək edə bilərəm?", "az-AZ-BabekNeural az-AZ-BanuNeural"),
    "kk": ("Қазақша", "Сәлеметсіз бе, қалай көмектесе аламын?", "kk-KZ-DauletNeural kk-KZ-AigulNeural"),
    "uz": ("Oʻzbekcha", "Salom, qanday yordam bera olaman?", "uz-UZ-SardorNeural uz-UZ-MadinaNeural"),
    "af": ("Afrikaans", "Hallo, hoe kan ek help?", "af-ZA-WillemNeural af-ZA-AdriNeural"),
    "sw": ("Kiswahili", "Habari, naweza kusaidia vipi?", "sw-KE-RafikiNeural sw-TZ-DaudiNeural sw-KE-ZuriNeural"),
    "so": ("Soomaali", "Salaan, sideen kuu caawin karaa?", "so-SO-MuuseNeural so-SO-UbaxNeural"),
    "am": ("አማርኛ", "ሰላም፣ እንዴት ልርዳዎት?", "am-ET-AmehaNeural am-ET-MekdesNeural"),
}


ENGLISH_NAMES = dict(pair.split(":") for pair in (
    "en:English sk:Slovak cs:Czech de:German pl:Polish hu:Hungarian fr:French es:Spanish it:Italian pt:Portuguese nl:Dutch uk:Ukrainian ru:Russian "
    "hr:Croatian sr:Serbian bs:Bosnian sl:Slovenian mk:Macedonian bg:Bulgarian ro:Romanian el:Greek sq:Albanian tr:Turkish sv:Swedish no:Norwegian "
    "da:Danish fi:Finnish is:Icelandic et:Estonian lv:Latvian lt:Lithuanian ca:Catalan gl:Galician cy:Welsh mt:Maltese ar:Arabic he:Hebrew fa:Persian "
    "ps:Pashto ur:Urdu hi:Hindi bn:Bengali gu:Gujarati mr:Marathi ne:Nepali ta:Tamil te:Telugu kn:Kannada ml:Malayalam si:Sinhala zh:Chinese ja:Japanese "
    "ko:Korean vi:Vietnamese th:Thai id:Indonesian ms:Malay tl:Filipino jw:Javanese su:Sundanese km:Khmer lo:Lao my:Burmese mn:Mongolian ka:Georgian "
    "az:Azerbaijani kk:Kazakh uz:Uzbek af:Afrikaans sw:Swahili so:Somali am:Amharic").split())


def voices(lang: str) -> list[str]:
    return LANGUAGES.get(lang, LANGUAGES["en"])[2].split()


# ---------------------------------------------------------------- which language is a text in?

_SCRIPTS = (  # (characters, languages that use them; the first is the guess if nothing else is known)
    ("\u3040-\u30ff", "ja"), ("\uac00-\ud7af", "ko"), ("\u4e00-\u9fff", "zh ja"), ("\u0400-\u04ff", "ru uk bg sr mk kk mn"),
    ("\u0370-\u03ff", "el"), ("\u0590-\u05ff", "he"), ("\u0600-\u06ff", "ar fa ur ps"), ("\u0900-\u097f", "hi mr ne"),
    ("\u0980-\u09ff", "bn"), ("\u0a80-\u0aff", "gu"), ("\u0b80-\u0bff", "ta"), ("\u0c00-\u0c7f", "te"), ("\u0c80-\u0cff", "kn"),
    ("\u0d00-\u0d7f", "ml"), ("\u0d80-\u0dff", "si"), ("\u0e00-\u0e7f", "th"), ("\u0e80-\u0eff", "lo"), ("\u1000-\u109f", "my"),
    ("\u10a0-\u10ff", "ka"), ("\u1200-\u137f", "am"), ("\u1780-\u17ff", "km"))
_LETTERS = (("[іїєґ]", "uk"), ("[қғәңұү]", "kk"), ("[ѓќѕ]", "mk"), ("[ђћџљњј]", "sr"), ("[өү]", "mn"), ("[ъ]", "bg"), ("[پچژگ]", "fa"), ("[ٹڈڑے]", "ur"),
            ("[ơưđạảấầậắằặẹếềệịọốồộớờợụứừựỳ]", "vi"), ("[ľĺŕ]", "sk"), ("[řěů]", "cs"), ("[łąęśźż]", "pl"), ("[őű]", "hu"), ("ß", "de"), ("[¿¡ñ]", "es"),
            ("[ãõ]", "pt"), ("[ğış]", "tr"), ("[șț]", "ro"), ("[ėųį]", "lt"), ("[āēīļņģķ]", "lv"), ("[þð]", "is"), ("ə", "az"), ("[æø]", "da"))
_WORDS = {
    "en": "the is are what how my you please open play and of to in it do can me", "sk": "je čo ako sa mi prosím otvor pusti zavri mám aké dnes na si som čas vypni zapni kde povedz pripomeň vtip koľko daj deň ďalšia ďalej hraj zdieľaj spusti zastav pozri ukáž ďakujem chcem prečo môžeš",
    "cs": "je co jak se mi prosím otevři pusť zavři mám jaké dnes jsem kde vypni kolik den děkuji chci proč můžeš", "de": "der die das ist was wie mir bitte öffne spiele und ich ein wetter heute mach wo",
    "pl": "jest co jak się mi proszę otwórz włącz zamknij jaka dzisiaj mam gdzie i na", "fr": "le la les est quoi comment moi ouvre joue et je un une temps quel fait il mets",
    "es": "el la los es qué cómo abre pon por favor y un una tiempo hace hoy mi", "it": "il la che è come mi apri metti per favore e un una tempo fa oggi",
    "pt": "o a os é que como abre abra toca por favor e um uma tempo hoje meu você", "nl": "de het is wat hoe mij alsjeblieft open speel en ik een weer vandaag van",
    "hu": "a az mi hogyan kérlek nyisd meg és egy milyen idő ma van", "tr": "bir ve ne nasıl lütfen aç bugün hava çal benim", "sv": "det är vad hur mig öppna spela och jag en vädret idag",
    "ro": "este ce cum îmi te rog deschide și un o vremea azi", "hr": "je što kako mi molim otvori pusti danas vrijeme i", "id": "apa bagaimana saya tolong buka putar dan yang hari ini cuaca",
    "fi": "on mikä miten minun avaa soita ja tänään sää mitä", "no": "det er hva hvordan meg åpne spill og jeg en været i dag hei kan hjelpe hvorfor ikke",
    "da": "det er hvad hvordan mig åbn spil og jeg en vejret i dag"}


def detect(text: str, known: str = "en") -> str:
    """Language of a typed or written text. `known` is the user's usual language: it wins when it's unclear."""
    low = text.lower()
    letters = len(re.findall(r"[^\W\d_]", low)) or 1
    for chars, langs in _SCRIPTS:
        if len(re.findall(f"[{chars}]", low)) > letters * 0.4 or (langs == "ja" and re.search(f"[{chars}]", low)):
            options = langs.split()
            if known in options and len(options) > 1:
                return known
            guess = "?" if known == "?" and len(options) > 1 else options[0]
            return next((lang for pattern, lang in _LETTERS if lang in options and re.search(pattern, low)), guess)
    words = re.findall(r"[^\W\d_]+", low)
    score = {lang: sum(w in common.split() for w in words) for lang, common in _WORDS.items()}
    for pattern, lang in _LETTERS:
        if re.search(pattern, low):
            score[lang] = score.get(lang, 0) + 2
    best = max(score, key=score.get)
    accents = bool(re.search(r"[^\W\d_a-z]", low))  # English has none, so one known word is proof enough
    if score[best] >= (1 if accents and known == "en" else 2) and score[best] > score.get(known, 0):
        return best
    # Nothing certain: keep the usual language, unless that one isn't written in Latin letters.
    return "en" if any(known in langs.split() for _, langs in _SCRIPTS) else known  # detect(x, "?") -> "?" = no idea


def typed(text: str, usual: str, home: str) -> str:
    """Language of a typed command. Commands are short ("otvor discord"), so one word of the language Windows is
    in (home), or an accent, is enough when nothing in it is English."""
    lang = detect(text, usual)
    if lang != "en" or home == "en" or home not in _WORDS:
        return lang
    words = re.findall(r"[^\W\d_]+", text.lower())
    if any(w in _WORDS["en"].split() for w in words):
        return lang
    foreign = any(len(w) > 2 and w in _WORDS[home].split() for w in words) or re.search(r"[^\W\d_a-z]", text.lower())
    return home if foreign else lang


# Neighbours that sound alike: a short sentence is easily taken for the other one.
_ALIKE = ({"sk", "cs"}, {"hr", "sr", "bs", "sl"}, {"no", "da", "sv"}, {"id", "ms"}, {"es", "gl", "ca"}, {"ru", "uk", "bg"})


def windows_language() -> str:
    import ctypes
    import locale
    code = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "en_US")[:2]
    return {"nb": "no", "nn": "no"}.get(code, code)


def settle(heard: str, text: str, home: str) -> str:
    """The ears' guess, corrected: between languages that sound alike, the words decide, and if they
    don't tell, the language Windows is in (home) does."""
    family = next((f for f in _ALIKE if heard in f), None)
    if not family:
        return heard
    written = detect(text, "?")
    if written in family:
        return written
    return home if home in family else heard


# ---------------------------------------------------------------- yes and no

YES = {
    "en": "yes yeah yep yup sure ok okay proceed confirm affirmative|go ahead|do it|please do",
    "sk": "áno ano jasné jasne iste určite súhlasím potvrdzujem hej dobre môžeš|urob to|v poriadku",
    "cs": "ano jo jasně jasne určitě souhlasím potvrzuji dobře můžeš|udělej to|v pořádku",
    "de": "ja jawohl klar sicher gerne bestätigt|mach es|mach das|in ordnung", "pl": "tak jasne pewnie oczywiście potwierdzam dobrze|zrób to",
    "hu": "igen persze rendben mehet", "fr": "oui ouais bien sûr confirme|d'accord|vas-y", "es": "sí si claro vale confirmo adelante|de acuerdo|hazlo",
    "it": "sì si certo confermo procedi|va bene|fallo", "pt": "sim claro confirmo pode", "nl": "ja zeker prima|doe maar",
    "uk": "так добре звичайно підтверджую", "ru": "да конечно хорошо подтверждаю давай", "hr": "da naravno može potvrđujem", "sr": "да da наравно naravno може može",
    "bs": "da naravno može", "sl": "ja da seveda potrjujem", "mk": "да секако може", "bg": "да разбира се добре потвърждавам", "ro": "da sigur desigur confirm",
    "el": "ναι βέβαια εντάξει", "sq": "po sigurisht", "tr": "evet tamam tabii onaylıyorum olur", "sv": "ja japp visst okej absolut", "no": "ja jepp selvfølgelig greit",
    "da": "ja selvfølgelig okay fint", "fi": "kyllä joo juu selvä", "is": "já jú endilega", "et": "jah jaa muidugi", "lv": "jā protams labi", "lt": "taip žinoma gerai",
    "ca": "sí si clar endavant|d'acord", "gl": "si claro adiante", "cy": "ie ydw iawn", "ar": "نعم أجل موافق طبعا حسنا", "he": "כן בטח בסדר אישור", "fa": "بله آره باشه حتما",
    "ur": "ہاں جی|جی ہاں|ٹھیک ہے", "hi": "हाँ हां जी|ठीक है|कर दो", "bn": "হ্যাঁ জি|ঠিক আছে", "mr": "हो होय|ठीक आहे", "ne": "हो हुन्छ", "ta": "ஆம் ஆமாம் சரி", "te": "అవును సరే",
    "gu": "હા|ઠીક છે", "kn": "ಹೌದು ಸರಿ", "ml": "അതെ ശരി", "ko": "네 예 응 좋아 그래 확인", "vi": "vâng có đúng|đồng ý|được rồi", "id": "ya iya oke setuju lanjutkan",
    "ms": "ya ok setuju teruskan", "tl": "oo opo sige", "sw": "ndiyo sawa", "af": "ja goed seker", "ka": "კი დიახ კარგი", "az": "bəli hə oldu", "kk": "иә жарайды", "uz": "ha xo'p mayli", "mn": "тийм за",
    "zh": "是 好 可以 行 确认 確認 对 對", "ja": "はい お願い 了解", "th": "ใช่ ตกลง ได้", "km": "បាទ ចាស", "lo": "ແມ່ນ ຕົກລົງ", "my": "ဟုတ်",
}
NO = {
    "en": "no nope not don't dont cancel stop abort negative wait never|do not",
    "sk": "nie zruš zrušiť stoj počkaj nechcem nerob", "cs": "ne zruš zrušit stop počkej nechci nedělej", "de": "nein nicht abbrechen stopp warte nee",
    "pl": "nie anuluj stój czekaj", "hu": "nem mégse állj várj ne", "fr": "non annule annuler arrête attends pas", "es": "no cancela cancelar para espera",
    "it": "no annulla ferma aspetta non", "pt": "não nao cancela cancelar pare espera", "nl": "nee niet annuleer stop wacht", "uk": "ні скасуй стоп зачекай не",
    "ru": "нет отмена стоп подожди не", "hr": "ne nemoj otkaži stani čekaj", "sr": "не ne немој nemoj стани stani", "bs": "ne nemoj stani", "sl": "ne prekliči stoj počakaj",
    "mk": "не немој стоп", "bg": "не отказ спри недей чакай", "ro": "nu anulează stai oprește", "el": "όχι μη μην ακύρωση στοπ", "sq": "jo mos ndalo", "tr": "hayır yok iptal dur olmaz bekle",
    "sv": "nej inte avbryt stopp vänta", "no": "nei ikke avbryt stopp vent", "da": "nej ikke annuller stop vent", "fi": "ei älä peruuta seis odota", "is": "nei ekki hætta bíddu",
    "et": "ei ära tühista oota", "lv": "nē ne atcelt pagaidi", "lt": "ne atšaukti palauk stok", "ca": "no cancel·la atura espera", "gl": "non cancela para espera", "cy": "na nac nage peidiwch",
    "ar": "لا كلا إلغاء توقف انتظر", "he": "לא בטל עצור חכה", "fa": "نه خیر لغو صبر نکن", "ur": "نہیں مت رکو", "hi": "नहीं मत रुको नही", "bn": "না থামো", "mr": "नाही नको थांबा", "ne": "होइन हुँदैन नगर",
    "ta": "இல்லை வேண்டாம் நிறுத்து", "te": "కాదు వద్దు లేదు", "gu": "ના નહીં", "kn": "ಇಲ್ಲ ಬೇಡ", "ml": "അല്ല വേണ്ട ഇല്ല", "ko": "아니 아니요 아니오 취소 안돼 싫어 잠깐|안 돼|하지 마", "vi": "không đừng hủy dừng khoan",
    "id": "tidak jangan batal bukan tunggu nggak", "ms": "tidak jangan batal tunggu tak", "tl": "hindi huwag ayoko", "sw": "hapana usifanye acha", "af": "nee nie kanselleer wag", "ka": "არა გაუქმება",
    "az": "yox xeyr ləğv dayan", "kk": "жоқ тоқта", "uz": "yo'q bekor to'xta", "mn": "үгүй болохгүй битгий",
    "zh": "不 别 別 取消 停 否", "ja": "いいえ いや だめ ダメ やめ キャンセル 待って ない 結構", "th": "ไม่ อย่า ยกเลิก หยุด", "km": "ទេ កុំ", "lo": "ບໍ່ ຢ່າ", "my": "မ",
}
_NO_SPACES = {"zh", "ja", "th", "km", "lo", "my"}  # written without spaces: look inside the text
_NO_MEANS_YES = {"sk", "cs", "pl"}  # "no" is a casual "well, yeah" there, so alone it proves nothing


def _has(words: str, text: str, inside: bool) -> bool:
    singles, *phrases = words.split("|")
    wanted = singles.split() + phrases
    return any(w in text if inside else re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text) for w in wanted if w)


def understand_yes_no(text: str, lang: str = "en"):
    """True, False, or None when it isn't clear. A "no" anywhere wins, to be on the safe side."""
    text = text.lower().replace("\u2019", "'")
    inside = lang in _NO_SPACES
    english_no = NO["en"].split(" ", 1)[1] if lang in _NO_MEANS_YES else NO["en"]
    if _has(english_no, text, False) or _has(NO.get(lang, ""), text, inside):
        return False
    if _has(YES["en"], text, False) or _has(YES.get(lang, ""), text, inside):
        return True
    return None
