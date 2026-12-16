"""Произношение для синтеза речи: латиница и аббревиатуры -> как читать по-русски, ударения.

Встроенный словарь + свои замены из бота (/say). Ударение в замене — заглавной гласной
внутри слова: «замОк» -> «замо́к» (знак ударения U+0301).
"""

from __future__ import annotations

import re

DEFAULT: dict[str, str] = {
    # свой канал: «KinoMir360» голос читал как «киномех триста шестой ган»
    "KinoMir360": "КиномИр триста шестьдесят",
    "KinoMir 360": "КиномИр триста шестьдесят",
    "Kinomir360": "КиномИр триста шестьдесят",
    "КиноМир360": "КиномИр триста шестьдесят",
    "Киномир360": "КиномИр триста шестьдесят",
    # «КиноМир» с заглавной М голос читал как два слова с паузой («Кино… Мир»), конец ролика тянулся
    "КиноМир": "КиномИр",
    "VKino": "Вэ Кино",
    # кинотеатры и форматы
    "IMAX": "Аймакс",
    "Dolby": "Долби",
    "3D": "три дэ",
    "4K": "четыре кей",
    "CGI": "си джи ай",
    "VFX": "ви эф экс",
    "Blu-ray": "блю-рэй",
    # студии
    "Warner Bros.": "Уорнер Бразерс",
    "Warner Bros": "Уорнер Бразерс",
    "Disney": "Дисней",
    "Pixar": "Пиксар",
    "Marvel": "Марвел",
    "DC": "Ди Си",
    "Universal": "Юниверсал",
    "Paramount": "Парамаунт",
    "Lionsgate": "Лайонсгейт",
    "Sony": "Сони",
    "A24": "Эй двадцать четыре",
    "DreamWorks": "Дримворкс",
    "Legendary": "Леджендари",
    # сервисы
    "Netflix": "НЕтфликс",
    "HBO Max": "Эйч Би О Макс",
    "HBO": "Эйч Би О",
    "Apple TV+": "Эппл Ти Ви плюс",
    "Apple TV": "Эппл Ти Ви",
    "Amazon": "АмазОн",  # голос ставил ударение на первую «А»
    "Amazon Prime Video": "АмазОн Прайм Видео",
    "Amazon Prime": "АмазОн Прайм",
    "Амазон": "АмазОн",
    "Амазона": "АмазОна",
    "Амазоне": "АмазОне",
    "Амазоном": "АмазОном",
    "Амазону": "АмазОну",
    "Prime Video": "Прайм Видео",
    "Hulu": "Хулу",
    "Okko": "Окко",
    "Kion": "Кион",
    "Wink": "Винк",
    "Start": "Старт",
    "YouTube": "Ютуб",
    "TikTok": "Тик Ток",
    # издания и сайты из новостей кино: «The» в названиях газет по-русски не читают
    "The New York Times": "Нью-Йорк Таймс",
    "New York Times": "Нью-Йорк Таймс",
    "The Times": "Таймс",
    "The Guardian": "Гардиан",
    "The Hollywood Reporter": "Голливуд Репортер",
    "Hollywood Reporter": "Голливуд Репортер",
    "The Wrap": "Рэп",
    "TheWrap": "Рэп",
    "Variety": "Вэрайети",
    "Deadline": "Дедлайн",
    "Entertainment Weekly": "Энтертейнмент Уикли",
    "Vanity Fair": "Вэнити Фэйр",
    "Total Film": "Тотал Филм",
    "Collider": "Коллайдер",
    "Screen Rant": "Скрин Рэнт",
    "IGN": "Ай Джи Эн",
    "Rotten Tomatoes": "Роттен Томейтоуз",
    "Box Office Mojo": "Бокс Офис Моджо",
    "Bloomberg": "Блумберг",
    "Reuters": "Рейтер",
    "Leavesden": "Ливсден",
    # имена: ударение — заглавной гласной
    "Бортич": "БОртич",
    "Готэм": "ГОтэм",
    "Клэйфейс": "КлейфЕйс",
    "Клейфейс": "КлейфЕйс",
    "Clayface": "КлейфЕйс",
    "Готэма": "ГОтэма",
    "Готэме": "ГОтэме",
    "Глиноликий": "ГлинолИкий",
    "Глиноликого": "ГлинолИкого",
    "Глиноликому": "ГлинолИкому",
    "Хогвартс": "ХОгвартс",
    "Хогвартса": "ХОгвартса",
    "Хогвартсе": "ХОгвартсе",
    "Айсмен": "АйсмЕн",
    "Айсмена": "АйсмЕна",
    "Айсменом": "АйсмЕном",
    "Ксавьер": "КсавьЕр",
    "Ксавьера": "КсавьЕра",
    "Снейп": "СнЕйп",
    "Снейпа": "СнЕйпа",
    "Джуманджи": "ДжумАнджи",
    "Финчер": "ФИнчер",
    "Финчера": "ФИнчера",
    "Тарантино": "ТарантИно",
    # выпуск 8 ноября 2026: голос говорил «в среду́» вместо «в сре́ду», фамилию режиссёра — то «Лельо», то
    # «Леллио», город из «Очень странных дел» — «Хаукенс»
    "среду": "срЕду",
    # «О'Коннор» (Джош О'Коннор): апостроф теряется, голос читал «а Конор» — одно слово с ударением на «о»
    "О'Коннор": "ОкОннор",
    "О’Коннор": "ОкОннор",
    "О Коннор": "ОкОннор",
    "О'Коннора": "ОкОннора",
    "О’Коннора": "ОкОннора",
    "О Коннора": "ОкОннора",
    "О'Коннору": "ОкОннору",
    "О’Коннору": "ОкОннору",
    "О Коннору": "ОкОннору",
    "О'Коннором": "ОкОннором",
    "О’Коннором": "ОкОннором",
    "О Коннором": "ОкОннором",
    "О'Конноре": "ОкОнноре",
    "О’Конноре": "ОкОнноре",
    "О Конноре": "ОкОнноре",
    "Лелио": "ЛЕлио",
    "Лельо": "ЛЕлио",
    "Хоукинс": "ХОукинс",
    "Хоукинса": "ХОукинса",
    "Хоукинсе": "ХОукинсе",
    "Хокинс": "ХОукинс",
    "Хокинса": "ХОукинса",
    "Хокинсе": "ХОукинсе",
    # выпуск 4 ноября 2026: слова, которые голос прочёл неверно или по-английски
    "Оскар": "О́скар",
    "Оскара": "О́скара",
    "Оскаре": "О́скаре",
    "Оскаров": "О́скаров",
    "Роттен Томатос": "Роттен ТомЕйтоуз",
    "Роттен Томейтоуз": "Роттен ТомЕйтоуз",
    "Ti West": "Тай УЭст",
    "Тай Уэст": "Тай УЭст",
    "Тая Уэста": "Тая УЭста",
    "Pearl": "Пёрл",
    "кайдзю": "кАйдзю",
    "Ракун-Сити": "РАккун-СИти",
    "Раккун-Сити": "РАккун-СИти",
    "Кадзуо": "КАдзуо",
    "Исигуро": "ИсигУро",
    "Такаси": "ТакАси",
    "Ямадзаки": "ЯмадзАки",
    # автор: «Сте́йтем», ударение на первый слог; «Стэйтем» и «Statham» — так же
    "Statham": "СтЕйтем",
    "Стэйтем": "СтЕйтем",
    "Стэйтема": "СтЕйтема",
    "Стэйтему": "СтЕйтему",
    "Стэйтемом": "СтЕйтемом",
    "Стейтем": "СтЕйтем",
    "Стейтема": "СтЕйтема",
    "Стейтему": "СтЕйтему",
    "Стейтемом": "СтЕйтемом",
    "Стэтхэм": "СтЕйтем",
    "Стэтхэма": "СтЕйтема",
    "Вайтити": "ВайтИти",
    "Макконахи": "МаккОнахи",
    "Маконахи": "МаккОнахи",
    "Креггер": "КрЕггер",
    "Креггера": "КрЕггера",
    "Крегер": "КрЕггер",
    "Крегера": "КрЕггера",
    "Догфайт": "ДОгфайт",
    "Эбенезер": "ЭбенИзер",
    "Эбенезера": "ЭбенИзера",
    "Клафлин": "КлАфлин",
    "Ридли": "РИдли",
    "Вудрофф": "ВУдрофф",
    "Вудрофа": "ВУдрофа",
    "Интерстеллар": "ИнтерстЕллар",
    "Интерстеллара": "ИнтерстЕллара",
    "Годзилла": "ГодзИлла",
    "Годзиллы": "ГодзИллы",
    "Годзилле": "ГодзИлле",
    "Годзиллу": "ГодзИллу",
    "Джоджо": "ДжОджо",
    "Уолл-стрит": "УОлл-стрИт",
    "обитель": "обИтель",
    "обители": "обИтели",
    "хоррор": "хОррор",
    "хоррора": "хОррора",
    "хорроров": "хОрроров",
    "франшиза": "франшИза",
    "франшизы": "франшИзы",
    "франшизе": "франшИзе",
    "трейлер": "трЕйлер",
    "трейлера": "трЕйлера",
    "уик-энд": "уик-э́нд",
    # выпуск 4 ноября, перемонтаж: разбор озвучки
    "Мэтью": "МЭттью",
    "Мэттью": "МЭттью",
    "Мэйтью": "МЭттью",
    "Райзборо": "РАйзборо",
    "Райсборо": "РАйзборо",
    "Андреа": "АндрЕа",
    "Крэггер": "КрЭггер",
    "Крэггера": "КрЭггера",
    "кобура": "кобурА",
    "кобуре": "кобурЕ",
    "кобуры": "кобурЫ",
    "кобуру": "кобурУ",
    "забирать": "забирАть",
    "забирает": "забирАет",
    "забирают": "забирАют",
    "забирал": "забирАл",
    "забирала": "забирАла",
    "наизусть": "наизУсть",
    "блокбастер": "блокбАстер",
    "Диккенс": "ДИккенс",
    "Диккенса": "ДИккенса",
    "Маккеллен": "МаккЕллен",
    "Гринт": "ГрИнт",
    "Майкл": "МАйкл",
    "Майкла": "МАйкла",
    "Marvel Studios": "Марвел Стьюдиос",
    # премии и прочее
    "IMDb": "Ай Эм Ди Би",
    "BAFTA": "БАФТА",
    "Emmy": "Эмми",
    "Oscar": "Оскар",
    "Comic-Con": "Комик-Кон",
    "CinemaCon": "СинемаКон",
    "D23": "Ди двадцать три",
}

# «Дюна»: имена и народы во всех падежах (выпуск-пересказ 7 ноября — «фременов» звучало с ударением на конце)
for _stem, _stressed, _ends in [
    ("фремен", "фрЕмен", ["ы", "ов", "ам", "ами", "ах", ""]),
    ("фримен", "фрИмен", ["ы", "ов", "ам", "ами", "ах", ""]),
    ("Атрейдес", "АтрЕйдес", ["", "а", "у", "ом", "е", "ы", "ов", "ам", "ами"]),
    ("Харконнен", "ХаркОннен", ["", "а", "у", "ом", "е", "ы", "ов", "ам", "ами"]),
    ("Арракис", "АррАкис", ["", "а", "у", "ом", "е"]),
    ("Аракис", "АрАкис", ["", "а", "у", "ом", "е"]),
    ("Ирулан", "ИрулАн", [""]),
    ("Чани", "ЧАни", [""]),
    ("Джессик", "ДжЕссик", ["а", "и", "е", "у", "ой"]),
    ("Фейд-Раут", "Фейд-РАут", ["а", "ы", "е", "у", "ой"]),
    ("Стилгар", "СтИлгар", ["", "а", "у", "ом", "е"]),
    ("Шаи-Хулуд", "Шаи-ХулУд", ["", "а", "у", "ом", "е"]),
]:
    for _end in _ends:
        DEFAULT.setdefault(_stem + _end, _stressed + _end)

STRESS = "́"
VOWELS = "АЕЁИОУЫЭЮЯ"

CUSTOM: dict[str, str] = {}  # свои замены, бот подгружает их из базы перед сборкой


def mark_stress(text: str) -> str:
    """«замОк» -> «замо́к», «ТЕнцинг» -> «Те́нцинг»: заглавная гласная внутри слова — ударная.

    Аббревиатуры (БАФТА) не трогаем: там за заглавной идёт заглавная.
    """
    def repl(m: re.Match[str]) -> str:
        before = text[m.start() - 1] if m.start() else ""
        after = text[m.end()] if m.end() < len(text) else ""
        stressed = before.islower() or (before.isalpha() and after.islower())
        return m.group(1).lower() + STRESS if stressed else m.group(1)

    return re.sub(rf"(?<=[а-яёА-ЯЁ])([{VOWELS}])", repl, text)


def _keep_case(original: str, spoken: str) -> str:
    """Слово с заглавной в начале предложения остаётся с заглавной."""
    if original[:1].isupper() and spoken[:1].islower():
        return spoken[:1].upper() + spoken[1:]
    return spoken


def dictionary_stressed() -> set[str]:
    """Слова со знаком ударения из словаря (встроенного и своего /say) — их ударение голос получает всегда, даже
    когда ударения от ИИ выключены (режим off): иначе «/say алая = АлАя» ничего не меняло."""
    out: set[str] = set()
    for value in list(DEFAULT.values()) + list(CUSTOM.values()):
        for word in re.findall(rf"[\w{STRESS}-]+", mark_stress(value)):
            if STRESS in word:
                out.add(word.lower())
    return out


def keep_dictionary_stress(text: str) -> str:
    """Убрать знаки ударения, кроме слов из словаря."""
    keep = dictionary_stressed()
    return re.sub(rf"[\w{STRESS}-]+", lambda m: m.group(0) if m.group(0).lower() in keep
                  else m.group(0).replace(STRESS, ""), text)


STRESS_STYLES = {"caps": "заглавная ударная гласная (алАя)", "plus": "плюс перед ударной (ал+ая)",
                 "acute": "знак ударения (ала́я)"}


def render_stress(text: str, style: str) -> str:
    """Как отдать ударение голосу. Знак U+0301 голос ElevenLabs через Lumean, похоже, не слушает — пробуем
    заглавную ударную гласную («алАя») или «+» перед ней («ал+ая»), что сработает — выбирает автор (/stress)."""
    if style == "caps":
        return re.sub(rf"([{VOWELS}{VOWELS.lower()}]){STRESS}", lambda m: m.group(1).upper(), text)
    if style == "plus":
        return re.sub(rf"([{VOWELS}{VOWELS.lower()}]){STRESS}", r"+\1", text)
    return text


def parse_pairs(text: str) -> list[tuple[str, str]]:
    """/say: пары «слово = как читать». Каждая строка — пара; несколько пар в одной строке
    («Средиземье = средИземье Кольца власти = кОльца влАсти») делим так: в значении столько слов, сколько в
    слове слева (произношение того же слова), остальное — следующее слово. Раньше вся строка после первого «=»
    становилась одним значением, и голос зачитывал весь список."""
    pairs: list[tuple[str, str]] = []
    for line in re.split(r"[|\n\r]+", text):
        line = re.sub(r"^\s*/say(?:@\w+)?\s+", "", line.strip(), flags=re.IGNORECASE)
        parts = [x.strip() for x in line.split("=")]
        if len(parts) < 2:
            continue
        key = parts[0]
        for seg in parts[1:-1]:
            words = seg.split()
            n = max(1, len(key.split()))
            value, nxt = " ".join(words[:n]), " ".join(words[n:])
            if key and value:
                pairs.append((key, value))
            key = nxt
        if key and parts[-1]:
            pairs.append((key, parts[-1]))
    return pairs


def repair(table: dict[str, str]) -> dict[str, str]:
    """Словарь, в который попало «слово = а Б = в» одной записью, — разложить на пары."""
    fixed: dict[str, str] = {}
    # Сначала восстанавливаем старые испорченные записи, затем корректные
    # ручные записи имеют приоритет (ничего не теряем при миграции).
    clean = {}
    for key, value in table.items():
        key1 = re.sub(r"^\s*/say(?:@\w+)?\s+", "", key.strip().strip("|").strip(), flags=re.IGNORECASE)
        value1 = value.strip().strip("|").strip()
        if "=" in value1:
            fixed.update(parse_pairs(f"{key1} = {value1}"))
        elif key1 and value1:
            if key1 == key and value1 == value:
                clean[key1] = value1
            else:
                fixed[key1] = value1
    fixed.update(clean)
    # Исправление конкретной старой опечатки: лишняя буква «я» из /say.
    if fixed.get("отправляются") == "отправляЯются":
        fixed["отправляются"] = "отправля́ются"
    return fixed


def apply(text: str, extra: dict[str, str] | None = None) -> str:
    """Заменяет слова на их произношение; длинные варианты — первыми (HBO Max раньше HBO)."""
    manual = {**CUSTOM, **(extra or {})}
    # Пользовательский словарь важнее встроенного независимо от регистра.
    manual_keys = {w.casefold() for w in manual}
    table = {**{k: v for k, v in DEFAULT.items() if k.casefold() not in manual_keys}, **manual}
    for word in sorted(table, key=len, reverse=True):
        # «IMAX-камера» тоже заменяем; слово, где ударение уже стоит («кобуре́»), второй раз не трогаем
        spelling = re.escape(word)
        if word in manual:
            # Ручная замена должна находить слово даже с чужим ударением.
            spelling = "".join(re.escape(c) + (rf"{STRESS}?" if c.upper() in VOWELS else "") for c in word)
        pattern = rf"(?<![\w-]){spelling}(?![\w{STRESS}])"
        # аббревиатуры (DC, IMAX) и «О Коннор» (не «о Конноре» — «про Коннора») — строго как в словаре
        flags = 0 if word.isupper() or word.startswith("О ") else re.IGNORECASE
        text = re.sub(pattern, lambda m, w=word: _keep_case(m.group(0), mark_stress(table[w])), text, flags=flags)
    return text


# ---------------------------------------------------------------- запасной вариант без ИИ: цифры и латиница

_ONES = ["ноль", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять", "десять",
         "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать",
         "семнадцать", "восемнадцать", "девятнадцать"]
_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят",
         "девяносто"]
_HUNDREDS = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот",
             "девятьсот"]
_SCALES = [("тысяча", "тысячи", "тысяч", True), ("миллион", "миллиона", "миллионов", False),
           ("миллиард", "миллиарда", "миллиардов", False)]


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n) % 100
    if 10 < n < 20:
        return many
    return one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


def _triple(n: int, feminine: bool) -> list[str]:
    words = [_HUNDREDS[n // 100]] if n >= 100 else []
    n %= 100
    if n >= 20:
        words.append(_TENS[n // 10])
        n %= 10
    if n or not words:
        word = _ONES[n]
        if feminine and n in (1, 2):
            word = "одна" if n == 1 else "две"
        words.append(word)
    return [w for w in words if w]


def number_words(n: int) -> str:
    """1984 -> «тысяча девятьсот восемьдесят четыре» (именительный падеж)."""
    if n == 0:
        return "ноль"
    if n < 0:
        return "минус " + number_words(-n)
    words: list[str] = []
    for power in range(len(_SCALES), 0, -1):
        chunk = n // 1000 ** power % 1000
        if chunk:
            one, few, many, fem = _SCALES[power - 1]
            if not (power == 1 and chunk == 1):  # «тысяча», а не «одна тысяча»
                words += _triple(chunk, fem)
            words.append(plural(chunk, one, few, many))
    if n % 1000 or not words:
        words += _triple(n % 1000, False) if n % 1000 else []
    return " ".join(words)


_ORD = {1: "первый", 2: "второй", 3: "третий", 4: "четвёртый", 5: "пятый", 6: "шестой", 7: "седьмой",
        8: "восьмой", 9: "девятый", 10: "десятый", 11: "одиннадцатый", 12: "двенадцатый", 13: "тринадцатый",
        14: "четырнадцатый", 15: "пятнадцатый", 16: "шестнадцатый", 17: "семнадцатый", 18: "восемнадцатый",
        19: "девятнадцатый", 20: "двадцатый", 30: "тридцатый", 40: "сороковой", 50: "пятидесятый",
        60: "шестидесятый", 70: "семидесятый", 80: "восьмидесятый", 90: "девяностый", 100: "сотый",
        200: "двухсотый", 300: "трёхсотый", 400: "четырёхсотый", 500: "пятисотый", 600: "шестисотый",
        700: "семисотый", 800: "восьмисотый", 900: "девятисотый", 1000: "тысячный", 2000: "двухтысячный"}
# окончания порядкового числительного по падежу (мужской род; «ое» — средний для дат: «двадцать пятое»)
_ORD_END = {"nom": ("ый", "ой", "ий"), "gen": ("ого", "ого", "его"), "dat": ("ому", "ому", "ему"),
            "prep": ("ом", "ом", "ем"), "ins": ("ым", "ым", "им"), "neut": ("ое", "ое", "е")}


def ordinal(n: int, case: str = "nom") -> str:
    """2026, "gen" -> «две тысячи двадцать шестого»; 25, "neut" -> «двадцать пятое»."""
    if n % 1000 == 0 and n // 1000 in (1, 2):
        head, last = "", n
    elif n % 100 == 0:
        head, last = (number_words(n - n % 1000) if n >= 1000 else ""), n % 1000
    elif n % 100 <= 20 or n % 10 == 0:
        head, last = (number_words(n - n % 100) if n >= 100 else ""), n % 100
    else:
        head, last = number_words(n - n % 10), n % 10
    base = _ORD[last]
    kind = ("ый", "ой", "ий").index(base[-2:])
    stem = base[:-2] + ("ь" if kind == 2 and case != "nom" else "")  # «третий» -> «третьего», «третье»
    end = _ORD_END[case][kind]
    word = stem + end
    return f"{head} {word}".strip()


_MONTHS = "января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря"
_YEAR_CASE = {"год": "nom", "года": "gen", "году": "prep", "годом": "ins"}


def dates(text: str) -> str:
    """Даты и годы словами в нужном падеже: «25 декабря 2026 года» -> «двадцать пятого декабря две тысячи
    двадцать шестого года», «в 2027 году» -> «в две тысячи двадцать седьмом году»."""
    def day(m: re.Match[str]) -> str:
        prep = (m.group(1) or "").strip().lower()
        n = int(m.group(2))
        if not 1 <= n <= 31:
            return m.group(0)
        # «выйдет 25 декабря» — «пятого»; «на 25 декабря», «по 25 декабря» — «пятое»; «к 25 декабря» — «пятому»
        case = "neut" if prep in ("на", "по") else "dat" if prep == "к" else "gen"
        return f"{m.group(1) or ''}{ordinal(n, case)} {m.group(3)}"

    def year(m: re.Match[str]) -> str:
        n = int(m.group(1))
        if not 1000 <= n <= 2100:
            return m.group(0)
        return f"{ordinal(n, _YEAR_CASE[m.group(3).lower()])} {m.group(3)}"

    text = re.sub(rf"(?<!\w)((?:на|к|с|до|по|после|от)\s+)?(\d{{1,2}})\s+({_MONTHS})(?!\w)", day, text,
                  flags=re.I)
    return re.sub(r"(?<!\d)(\d{4})(-?м)?\s+(года|году|годом|год)(?!\w)", year, text, flags=re.I)


def _number(m: re.Match[str]) -> str:
    whole, frac, percent = m.group(1), m.group(2), m.group(3)
    n = int(whole.replace(" ", "").replace(" ", ""))
    text = number_words(n)
    if frac:  # 7.8 -> «семь и восемь» (рейтинги так и читают)
        text += " и " + " ".join(number_words(int(d)) for d in frac) if len(frac) == 1 else \
            " и " + number_words(int(frac))
    if percent:
        text += " " + ("процента" if frac else plural(n, "процент", "процента", "процентов"))
    return text


_LATIN = [  # грубая транскрипция английского: сначала сочетания, потом буквы
    ("tion", "шн"), ("sch", "ш"), ("sh", "ш"), ("ch", "ч"), ("th", "з"), ("ph", "ф"), ("ck", "к"),
    ("qu", "кв"), ("ee", "и"), ("ea", "и"), ("oo", "у"), ("ou", "ау"), ("ow", "оу"), ("ay", "эй"),
    ("ai", "эй"), ("oa", "оу"), ("igh", "ай"), ("kn", "н"), ("wr", "р"), ("wh", "у"), ("ce", "се"),
    ("ci", "си"), ("cy", "си"), ("ge", "дже"), ("gi", "джи"), ("ya", "я"), ("yo", "йо"), ("yu", "ю"),
    ("ye", "е"),
]
_LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", ["а", "б", "к", "д", "е", "ф", "г", "х", "и", "дж", "к", "л",
                                                    "м", "н", "о", "п", "к", "р", "с", "т", "у", "в", "у", "кс",
                                                    "и", "з"]))
_SPELL = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", ["эй", "би", "си", "ди", "и", "эф", "джи", "эйч", "ай", "джей",
                                                  "кей", "эл", "эм", "эн", "оу", "пи", "кью", "ар", "эс", "ти",
                                                  "ю", "ви", "дабл ю", "экс", "уай", "зед"]))


def _latin_word(m: re.Match[str]) -> str:
    word = m.group(0)
    if word.isupper() and len(word) <= 4:  # аббревиатура: FBI -> «эф би ай»
        return " ".join(_SPELL[c] for c in word)
    low = word.lower()
    if len(low) > 3 and low.endswith("e") and low[-2] not in "aeiouy":
        low = low[:-1]  # немая e на конце: Blade -> Блейд-ish
    out, i = "", 0
    while i < len(low):
        for src, dst in _LATIN:
            if low.startswith(src, i):
                out, i = out + dst, i + len(src)
                break
        else:
            out, i = out + _LETTERS.get(low[i], low[i]), i + 1
    return out[:1].upper() + out[1:] if word[:1].isupper() else out


_ORD_SUFFIX = {"й": "nom", "ый": "nom", "ой": "nom", "ий": "nom", "го": "gen", "ого": "gen", "его": "gen",
               "му": "dat", "ому": "dat", "ему": "dat", "м": "prep", "ом": "prep", "ем": "prep", "ым": "ins",
               "е": "neut", "ое": "neut", "ье": "neut"}
# слово после номера → окончание порядкового числа (только формы без двусмысленности: «2 сезона» — это и
# «два сезона», и «второго сезона», поэтому её не трогаем)
_SEQ_WORDS = {"сезон": "й", "сезоне": "м", "серия": "я", "серию": "ю", "часть": "я",
              "эпизод": "й", "эпизоде": "м", "выпуск": "й", "выпуске": "м", "глава": "я"}
# слово перед номером → окончание порядкового: «Часть II» → «Часть вторая»
_AFTER_WORDS = {"часть": "я", "глава": "я", "сезон": "й", "серия": "я", "эпизод": "й"}
_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
_UNITS = {"тыс": ("тысяча", "тысячи", "тысяч", "тысячи"), "млн": ("миллион", "миллиона", "миллионов", "миллиона"),
          "млрд": ("миллиард", "миллиарда", "миллиардов", "миллиарда"),
          "трлн": ("триллион", "триллиона", "триллионов", "триллиона")}
_MONEY = {"$": "долларов", "€": "евро", "₽": "рублей", "£": "фунтов"}
# названия-числа, которые читают не как количество: «1408» (номер комнаты у Стивена Кинга) — «четырнадцать ноль
# восемь»; год («в 1408 году») не трогаем
TITLE_NUMBERS = {"1408": "четырнадцать ноль восемь"}


def _ord_word(n: int, suffix: str) -> str | None:
    """1-й → «первый», 2-го → «второго», 3-я → «третья», 90-х → «девяностых»."""
    suffix = suffix.lower()
    if suffix in _ORD_SUFFIX:
        return ordinal(n, _ORD_SUFFIX[suffix])
    base = ordinal(n)
    stem, end = base[:-2], base[-2:]
    if suffix in ("я", "ая", "ья"):
        return stem + ("ья" if end == "ий" else "ая")
    if suffix in ("ю", "ую", "ью"):
        return stem + ("ью" if end == "ий" else "ую")
    if suffix in ("х", "ых", "их"):
        return stem + ("их" if end == "ий" else "ых")
    if suffix in ("ми", "ыми"):
        return stem + ("ими" if end == "ий" else "ыми")
    return None


def numbers(text: str) -> str:
    """Числа по смыслу, до общего «цифры словами»: порядковые с окончанием («1-й сезон» → «первый сезон»,
    «в 90-х» → «в девяностых»), сокращения сумм («12 млн» → «двенадцать миллионов», «1,5 млрд» → «полтора
    миллиарда»), валюта («$75 млн» → «семьдесят пять миллионов долларов»)."""
    # оценка: «8/10» → «восемь из десяти», «7,5/10» → «семь с половиной из десяти»
    def score_repl(m: re.Match[str]) -> str:
        whole, half = int(m.group(1)), bool(m.group(2))
        return f"{number_words(whole)}{' с половиной' if half else ''} из {'десяти' if m.group(3) == '10' else 'пяти'}"

    text = re.sub(r"(?<![\d.,])(\d{1,2})(?:[.,](5))?\s*/\s*(10|5)(?!\d)", score_repl, text)
    for digits, spoken in TITLE_NUMBERS.items():
        text = re.sub(rf"(?<![\d.,]){digits}(?!\d|[.,]\d|-|\s*(?:год|г\.))", spoken, text)

    def ord_repl(m: re.Match[str]) -> str:
        word = _ord_word(int(m.group(1)), m.group(2))
        return word if word else m.group(0)

    text = re.sub(r"(?<![\d.,])(\d{1,4})-(й|ый|ой|ий|го|ого|его|му|ому|ему|м|ом|ем|ым|е|ое|ье|я|ая|ья|ю|ую|ью|х|ых|их|"
                  r"ми|ыми)(?![А-Яа-яЁё])", ord_repl, text)

    # номер без окончания перед «сезон/серия/часть…» — тоже порядковый: «4 сезон» → «четвёртый сезон»,
    # «во 2 сезоне» → «во втором сезоне», «3 часть» → «третья часть» (в постах-источниках так пишут часто)
    def seq_repl(m: re.Match[str]) -> str:
        word = _ord_word(int(m.group(1)), _SEQ_WORDS[m.group(2).lower()])
        return f"{word} {m.group(2)}" if word else m.group(0)

    text = re.sub(r"(?<![\d.,\-])(\d{1,3})\s+(" + "|".join(_SEQ_WORDS) + r")(?![А-Яа-яЁё])", seq_repl, text,
                  flags=re.I)
    # номер римскими или цифрой после «Часть / Глава / Сезон…» — порядковый: «Бэтмен. Часть II» → «Часть
    # вторая» (голос читал «часть два»), «Дюна: Часть 2» → «Часть вторая»
    def after_repl(m: re.Match[str]) -> str:
        raw = m.group(2).upper()
        n = _ROMAN.get(raw) or (int(raw) if raw.isdigit() else 0)
        word = _ord_word(n, _AFTER_WORDS[m.group(1).lower()]) if 0 < n <= 30 else None
        return f"{m.group(1)} {word}" if word else m.group(0)

    text = re.sub(r"(?<![А-Яа-яЁё])(" + "|".join(_AFTER_WORDS) + r")\s+(" + "|".join(_ROMAN) +
                  r"|\d{1,2}(?=\s*(?:[».,!?:;)]|$)))(?![\w])", after_repl, text, flags=re.I)
    # дробные суммы словом-единицей: «14,7 миллиона» → «четырнадцать целых семь десятых миллиона» (голос читал
    # «четырнадцать и семь миллиона»). После «с, от, до, около…» нужен родительный падеж — это делает ИИ
    def frac_repl(m: re.Match[str]) -> str:
        whole, frac, unit = int(m.group(1)), m.group(2), m.group(3)
        if frac in ("5", "50"):  # «1,5 миллиарда» → «полтора миллиарда», «2,5 млн» → «два с половиной миллиона»
            if whole == 1:
                return f"{'полторы' if unit == 'тысячи' else 'полтора'} {unit}"
            ww = re.sub(r"\bодин$", "одна", re.sub(r"\bдва$", "две", number_words(whole))) \
                if unit == "тысячи" else number_words(whole)
            return f"{ww} с половиной {unit}"
        tail = "десятых" if len(frac) == 1 else "сотых"
        fw = number_words(int(frac))
        fw = re.sub(r"\bодин$", "одна", re.sub(r"\bдва$", "две", fw))
        ww = re.sub(r"\bодин$", "одна", re.sub(r"\bдва$", "две", number_words(whole)))
        return f"{ww} {plural(whole, 'целая', 'целых', 'целых')} {fw} {tail} {unit}"

    text = re.sub(r"(?<![\w.,])(?<!\bс )(?<!\bот )(?<!\bдо )(?<!\bиз )(\d{1,3})[.,](\d{1,2})\s+"
                  r"(тысячи|миллиона|миллиарда|триллиона)(?![А-Яа-яЁё])", frac_repl, text)
    # валюта перед числом: «$75 млн» → «75 млн $» (знак уйдёт в слово после единицы)
    text = re.sub(r"([$€₽£])\s?(\d[\d  ]*(?:[.,]\d+)?)(\s?(?:тыс|млн|млрд|трлн)\.?)?",
                  lambda m: f"{m.group(2)}{m.group(3) or ''} {_MONEY[m.group(1)]}", text)

    def unit_repl(m: re.Match[str]) -> str:
        whole, frac, unit = m.group(1).replace(" ", "").replace(" ", ""), m.group(2), m.group(3).lower()
        one, few, many, gen = _UNITS[unit]
        n = int(whole)
        fem = unit == "тыс"
        if frac:
            if frac in ("5", "50"):
                half = ("полторы" if fem else "полтора") if n == 1 else f"{number_words(n)} с половиной"
                if n == 2 and fem:
                    half = "две с половиной"
                return f"{half} {gen if n == 1 else (few if n in (2, 3, 4) else many)}" if n != 1 else f"{half} {gen}"
            return f"{number_words(n)} целых {number_words(int(frac))} десятых {gen}" if len(frac) == 1 else \
                f"{number_words(n)} целых {number_words(int(frac))} сотых {gen}"
        words = number_words(n)
        if fem:
            words = re.sub(r"\bодин$", "одна", re.sub(r"\bдва$", "две", words))
        return f"{words} {plural(n, one, few, many)}"

    return re.sub(r"(?<![\d.,])(\d{1,3}(?:[  ]\d{3})*|\d+)(?:[.,](\d{1,2}))?\s?(тыс|млн|млрд|трлн)\.?(?![А-Яа-яЁё])",
                  unit_repl, text, flags=re.I)


def plain_russian(text: str) -> str:
    """Что осталось после ИИ: цифры — словами, латиница — русскими буквами (грубо, но читаемо)."""
    text = numbers(text)
    text = re.sub(r"(?<=[A-Za-zА-Яа-яЁё])(?=\d)|(?<=\d)(?=[A-Za-zА-Яа-яЁё]{2})", " ", text)  # «Mir360» → «Mir 360»
    text = re.sub(r"(?<![\w.,])(\d{1,3}(?:[  ]\d{3})+|\d+)(?:[.,](\d{1,2})(?!\d))?(?:\s?(%))?", _number, text)
    return re.sub(r"[A-Za-z]+", _latin_word, text)


def needs_rewrite(text: str) -> bool:
    return bool(re.search(r"[0-9A-Za-z]", text))


def preserve_prepared_russian(source: str, candidate: str) -> str:
    """ИИ может развернуть цифры/латиницу, но не менять уже подготовленные русские слова.
    Включая ручные фонетические замены, регистр, ё и ударения.
    Если сопоставление ненадёжно — безопасный локальный исходник.
    """
    from difflib import SequenceMatcher

    token = re.compile(rf"[А-Яа-яЁё{STRESS}]+")
    left, right = list(token.finditer(source)), list(token.finditer(candidate))
    def plain(m):
        return m.group().replace(STRESS, "").casefold()
    pairs = {}
    for i, j, count in SequenceMatcher(None, [plain(m) for m in left],
                                        [plain(m) for m in right], autojunk=False).get_matching_blocks():
        for k in range(count):
            pairs[j + k] = left[i + k].group()
    if len(pairs) != len(left):
        return source
    out = []
    pos = 0
    for j, match in enumerate(right):
        out.append(candidate[pos:match.start()])
        word = match.group()
        # Новые строчные слова (например числительные) не нагружаем
        # дополнительными ударениями ИИ. Существующие возвращаем точно.
        out.append(pairs.get(j, word if word[:1].isupper() else word.replace(STRESS, "")))
        pos = match.end()
    out.append(candidate[pos:])
    return "".join(out)


# ---------------------------------------------------------------- ударения от сервиса RUAccent

_WORD = re.compile(rf"[А-Яа-яЁё{STRESS}+]+(?:-[А-Яа-яЁё{STRESS}+]+)*")
_LOWER_VOWELS = "аеёиоуыэюя"


def _plain(word: str) -> str:
    return word.replace(STRESS, "").replace("+", "").lower().replace("ё", "е")


def merge_stress(ours: str, accented: str) -> str:
    """Ударения RUAccent («кобур+е») переносим в наш текст знаком U+0301 — только в обычные слова (со строчной
    буквы, от двух гласных) и только где ударения ещё нет: имена и наш словарь важнее нейросети («О́скар»).
    Слова не совпали (сервис что-то поменял) — текст как был."""
    mine = list(_WORD.finditer(ours))
    theirs = _WORD.findall(accented)
    if len(mine) != len(theirs) or any(_plain(m.group(0)) != _plain(t) for m, t in zip(mine, theirs)):
        return ours
    out, pos = [], 0
    for m, t in zip(mine, theirs):
        word = m.group(0)
        out.append(ours[pos:m.start()])
        pos = m.end()
        vowels = sum(ch in _LOWER_VOWELS for ch in word.lower())
        start = not ours[:m.start()].strip() or ours[:m.start()].rstrip()[-1:] in ".!?…"  # начало предложения
        if STRESS in word or "+" not in t or not (word[:1].islower() or start) or vowels < 2 or "ё" in word:
            out.append(word)
            continue
        letters, res = t.replace("+", ""), []
        stressed = len(t.split("+", 1)[0])  # позиция ударной гласной в слове без «+»
        for k, ch in enumerate(word):
            res.append(ch)
            if k == stressed and ch.lower() in _LOWER_VOWELS and letters[k:k + 1].lower() in _LOWER_VOWELS + "ё":
                if letters[k] in "ёЁ" and ch in "еЕ":
                    res[-1] = "ё" if ch == "е" else "Ё"  # «все» → «всё» по смыслу
                else:
                    res.append(STRESS)
        out.append("".join(res))
    out.append(ours[pos:])
    return "".join(out)
