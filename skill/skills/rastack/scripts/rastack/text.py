"""Text cleaning for topic modelling and word clouds.

ponytail: ported from great/text.py (clean_for_bert, SLANG, TOPIC_STOPWORDS_BASE, WORDCLOUD_STOPWORDS_EXTRA) so the
skill runs standalone; keep in sync by hand, except that personal names and account handles were taken out of
SLANG and the stopword sets for the public release (10 Dec 2026): do not copy them back. stopwords.txt is the
Sastrawi + NLTK (Indonesian, English) list that great/text.py loads at run time, written out once (18 Nov 2026) so no
laptop needs NLTK downloads.
"""
import html
import re
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

SLANG = {
    "gak": "tidak", "ga": "tidak", "nggak": "tidak", "tdk": "tidak",
    "bgt": "banget", "yg": "yang", "krn": "karena", "krna": "karena", "karna": "karena",
    "sm": "sama", "utk": "untuk", "dr": "dari", "skrg": "sekarang",
    "dgn": "dengan", "dg": "dengan", "org": "orang",
    "tp": "tapi", "spt": "seperti", "kayak": "seperti", "kaya": "seperti", "kyk": "seperti",
    "blm": "belum", "jgn": "jangan", "emg": "memang", "emang": "memang",
    "jd": "jadi", "jg": "juga", "aja": "saja", "aj": "saja",
    "udah": "sudah", "udh": "sudah", "dah": "sudah",
    "gmn": "bagaimana", "knp": "kenapa", "kalo": "kalau", "klo": "kalau",
    "trs": "terus", "trus": "terus", "gini": "begini", "gitu": "begitu",
    "sy": "saya", "km": "kamu", "gw": "saya", "gue": "saya", "lo": "kamu", "lu": "kamu",
    "hrs": "harus", "bs": "bisa", "msh": "masih", "dlm": "dalam",
    "sblm": "sebelum", "stlh": "setelah", "pd": "pada", "pgn": "ingin", "pengen": "ingin",
    "liat": "lihat", "abis": "habis", "ngutang": "utang",
    "bkn": "bukan", "gpp": "tidak apa-apa", "gapapa": "tidak apa-apa", "gaada": "tidak ada",
    "cmn": "cuma", "cuman": "cuma",
    "mksh": "terima kasih", "makasih": "terima kasih",
    "moga": "semoga", "smoga": "semoga",
    "wkt": "waktu", "cpt": "cepat", "lg": "lagi", "lgi": "lagi",
    "sll": "selalu", "sllu": "selalu", "prnh": "pernah",
    "sndiri": "sendiri", "stiap": "setiap", "byk": "banyak", "dikit": "sedikit",
    "dtg": "datang", "krg": "kurang", "ato": "atau",
    "pke": "pakai", "pake": "pakai", "kudu": "harus", "musti": "harus",
    "denger": "dengar", "kasih": "beri", "bikin": "buat",
    "brp": "berapa", "gmna": "bagaimana", "knpa": "kenapa",
    "walopun": "walaupun",
    "kayanya": "sepertinya", "kykny": "sepertinya", "emgnya": "memangnya",
    "kaga": "tidak", "kagak": "tidak", "ngga": "tidak", "enggak": "tidak", "tak": "tidak",
    "napa": "kenapa", "ngapain": "sedang apa", "ngapa": "kenapa",
    "gmana": "bagaimana", "gimana": "bagaimana",
    "ente": "kamu", "situ": "kamu", "elu": "kamu", "elo": "kamu",
    "gua": "saya", "gwa": "saya", "ane": "saya", "aq": "saya",
    "skrng": "sekarang", "skarang": "sekarang", "bsk": "besok",
    "kmrn": "kemarin", "kemaren": "kemarin", "td": "tadi",
    "entar": "nanti", "ntar": "nanti", "nti": "nanti", "detik2": "detik-detik",
    "dpt": "dapat", "dapet": "dapat", "tggl": "tinggal", "tinggl": "tinggal",
    "tmn": "teman", "temen": "teman", "sm2": "sama-sama", "sama2": "sama-sama",
    "trnyata": "ternyata", "ternyta": "ternyata",
    "sbnrnya": "sebenarnya", "sebenernya": "sebenarnya", "sbnernya": "sebenarnya",
    "bener": "benar", "beneran": "benar",
    "sbg": "sebagai", "sbgai": "sebagai", "trhdp": "terhadap", "thd": "terhadap", "thdp": "terhadap",
    "diantaranya": "di antaranya", "diantara": "di antara", "meski": "meskipun", "jgnkan": "jangankan",
    "ngerti": "mengerti", "ngerasa": "merasa", "berasa": "terasa",
    "keliatan": "terlihat", "keliatannya": "terlihatnya",
    "nyari": "mencari", "nyoba": "mencoba", "nunggu": "menunggu",
    "ngasih": "memberi", "ngajak": "mengajak", "ngobrol": "berbicara",
    "nyadar": "sadar", "ngerasain": "merasakan", "ngebayangin": "membayangkan",
    "mikir": "berpikir", "mikirin": "memikirkan", "ngomongin": "membicarakan",
    "kesel": "kesal", "sebel": "sebal", "capek": "lelah", "cape": "lelah",
    "males": "malas", "mager": "malas gerak", "seneng": "senang",
    "parah": "sangat", "gila": "sangat", "anjir": "sangat", "anjay": "sangat",
    "sangattt": "sangat", "bangettt": "banget", "banget2": "banget",
    "makin": "semakin", "kian": "semakin",
    "mantap": "bagus", "mantul": "bagus", "keren": "bagus",
    "jelek": "buruk", "ancur": "hancur", "ngeri": "mengerikan", "serem": "menyeramkan",
    "bego": "bodoh", "goblok": "bodoh", "tolol": "bodoh", "bodo": "bodoh",
    "songong": "sombong", "belagu": "sombong",
    "curhat": "curahan hati", "japri": "pesan pribadi", "japrii": "pesan pribadi",
    "pemrintah": "pemerintah", "korup": "korupsi", "dikorupsi": "korupsi", "ngorupsi": "korupsi",
    "nyolong": "mencuri", "maling": "pencuri",
    "boong": "bohong", "bohong2": "bohong", "hoax": "hoaks", "hoak": "hoaks",
    "settingan": "rekayasa", "settingannya": "rekayasa", "php": "janji palsu",
    "ngamuk": "marah", "murka": "marah",
    "emank": "memang", "emangnya": "memangnya", "makannya": "makanya",
    "yng": "yang", "dngan": "dengan", "utuk": "untuk",
    "smpai": "sampai", "sampe": "sampai", "bwt": "buat", "buatt": "buat",
    "jgnlah": "janganlah", "tuhh": "tuh", "sihh": "sih", "dehh": "deh",
    "pak": "bapak", "bu": "ibu", "min": "admin",
}

TOPIC_STOPWORDS_BASE = {
    'subscribe', 'shorts', 'channel', 'fyp', 'follow', 'com', 'www',
    'beritaterkini', 'selengkapnya', 'sumber', 'informasi', 'terkini',
    'resmi', 'news', 'video', 'viral', 'berita', 'media', 'sosial', 'rt', 'langsung',
    'ujarnya', 'tulis', 'termuat', 'menyatakan', 'menyebut', 'dinilai',
    'dilihat', 'disampaikan', 'mengatakan', 'sindonews', 'detik',
    'kompas', 'tribun', 'cnnindonesia', 'kumparan', 'tempo', 'nya', 'sih', 'nih', 'tuh',
    'deh', 'dong', 'kok', 'yah', 'lah', 'kan',
    'aja', 'udah', 'sdh', 'sampe', 'tau', 'gitu', 'gini', 'orang', 'bilang',
    'ngomong', 'lihat', 'pakai', 'banget', 'bgt', 'emang', 'kayak', 'kaya',
    'kompascom', 'viralvideo', 'shortvideo', 'youtubeshorts', 'beritaviral', 'trending',
    'foryou', 'short', 'like', 'jagaindonesia', 'live', 'chat', 'streaming',
    'audio', 'komen', 'komentar', 'yuk', 'cek', 'baca', 'bantu', 'update', 'store',
    'quot', 'klik', 'tonton', 'simak', 'tok', 'day', 'ipo', 'panggil', 'mulu', 'kek',
    'rang', 'suruh', 'loh', 'lho', 'youtube', 'facebook', 'tiktok', 'instagram',
    'viralshorts', 'part', 'shortvids', 'tempodotco',
    'detikcom', 'tribunnewscom', 'kumparancom', 'sindonewscom', 'beritasatucom',
    'liputan6dotcom', 'okezonecom', 'merdeka', 'vivaid', 'suara', 'jpnnpic',
    'nye', 'senin', 'selasa', 'rabu', 'kamis', 'jumat', 'sabtu', 'minggu',
    'januari', 'februari', 'maret', 'april', 'mei', 'juni', 'juli', 'agustus',
    'september', 'oktober', 'november', 'desember', 'indonesia', 'nasional', 'bangsa',
    'masyarakat', 'publik', 'dunia', 'isu', 'momen', 'terbaru', 'terbaik', 'langkah',
    'kinerja', 'memperkuat', 'menjaga', 'pertemuan', 'terkait', 'terbuka', 'eks',
    'kena', 'kau', 'coba', 'doang', 'gara', 'mah', 'sok', 'pas', 'hati', 'mic',
    'takut', 'allah', 'geger',
}

WORDCLOUD_STOPWORDS_EXTRA = {
    'presiden', 'pemerintah', 'president',
    'indonesia', 'nasional', 'bangsa', 'masyarakat', 'publik', 'dunia', 'isu',
    'momen', 'terbaru', 'terbaik', 'langkah', 'kinerja', 'memperkuat', 'menjaga',
    'pertemuan', 'terkait', 'terbuka', 'eks',
}

RE_URL = re.compile(r"http\S+|www\.\S+")
RE_MENTION = re.compile(r"@\w+")
RE_RETWEET = re.compile(r"^\s*RT\s+@\w+\s*:?\s*")      # 'RT @user: ' before the reposted text
RE_HASHTAG = re.compile(r"#(\w+)")
RE_SPACE = re.compile(r"\s+")
RE_SLANG = re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(SLANG, key=len, reverse=True)) + r")\b")


def clean_for_bert(text):
    """Text for the embedding model: fixes broken encoding, drops a leading 'RT @user:' (so a retweet is the same
    text as its original and always takes its topic: user, 19 Nov), drops URLs and @mentions, unwraps #hashtags,
    normalises slang; keeps case, punctuation and stopwords (the model reads whole sentences)."""
    if not isinstance(text, str) or not text.strip():
        return ''
    import ftfy
    text = RE_RETWEET.sub('', html.unescape(ftfy.fix_text(text)))
    text = RE_HASHTAG.sub(r"\1", RE_MENTION.sub(" ", RE_URL.sub(" ", text)))
    return RE_SLANG.sub(lambda m: SLANG[m.group(0)], RE_SPACE.sub(" ", text).strip())


@cache
def stopwords():
    """Stopwords for topic keywords and word clouds: library list + base list + actor names / political filler
    (the set topic_model.ipynb passes to its CountVectorizer)."""
    words = set((Path(__file__).with_name('stopwords.txt')).read_text(encoding='utf-8').split())
    return frozenset(words | TOPIC_STOPWORDS_BASE | WORDCLOUD_STOPWORDS_EXTRA)


# ---------- word cloud: distinctive TF-IDF terms per sentiment (great/viz/wordcloud.py) ----------
# platform boilerplate (video descriptions, app promos, calls to subscribe) that unique-text dedupe cannot remove,
# because each upload's description differs around it; word cloud only (user, 18 Nov 2026)
CLOUD_BOILERPLATE = {
    'official', 'uploader', 'tayang', 'tanggal', 'download', 'aplikasi', 'play', 'app', 'google', 'dapatkan',
    'pengalaman', 'aktifkan', 'lonceng', 'notifikasi', 'subscribe', 'channel', 'follow', 'like', 'comment', 'share',
    'klik', 'link', 'bio', 'website', 'host', 'editor', 'lupa', 'ikuti', 'saluran', 'whatsapp', 'video', 'live',
    'streaming', 'breaking', 'breakingnews', 'twitter', 'instagram', 'tiktok', 'youtube', 'facebook', 'tribunx',
    'beritanasional', 'beritapolitik', 'beritaindonesia', 'beritaterkini', 'kompastv', 'tvone', 'metrotv', 'inews',
    'newsplay', 'sindonews', 'tribunnews', 'jam', 'non', 'stop', 'disclaimer',
}
TOKEN = r'(?u)\b[a-zA-Z][a-zA-Z]{2,}\b'   # the topic model's token pattern
MIN_TOKENS = 3                           # as topics.MIN_TOKENS
CLOUD_TERMS = 200
CLOUD_POOL = 280


def cloud_terms(posts, keywords=(), sentiments=('positive', 'negative'), n=CLOUD_TERMS, pool=CLOUD_POOL):
    """Terms that lift one sentiment above the rest (great.viz.wordcloud), on texts prepared as for the topic model
    (topics.fit): News left out (long editorial copy swamps the chatter), each distinct text through clean_for_bert
    (encoding fixed, URLs / @mentions dropped, hashtags unwrapped, slang normalised), cleaned texts deduplicated,
    texts under MIN_TOKENS words dropped. One document per unique text, labelled with the sentiment of its first post.
    TF-IDF with the topic model's vectorizer settings (1-3 grams, its stopwords plus CLOUD_BOILERPLATE and the issue's
    own keywords,
    max_df 0.9, the same token pattern); score = mean TF-IDF inside the sentiment minus outside; a unigram inside a
    kept bigram/trigram is dropped. Returns ({sentiment: Series}, {sentiment: unique texts}) or a reason string."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    social = posts[(posts['Media'] != 'News') & posts['Text'].notna()]
    raw = pd.Series(social['Text'].unique())
    social = social.assign(clean=social['Text'].map(pd.Series(raw.map(clean_for_bert).values, index=raw.values)))
    docs = social.drop_duplicates('clean')
    docs = docs[docs['clean'].str.split().str.len() >= MIN_TOKENS]
    counts = docs['Sentiment'].value_counts().reindex(list(sentiments), fill_value=0).to_dict()
    stop = stopwords() | CLOUD_BOILERPLATE | {w for k in keywords for w in re.findall(r'\w+', str(k).lower())}
    try:
        vec = TfidfVectorizer(ngram_range=(1, 3), stop_words=sorted(stop), token_pattern=TOKEN, lowercase=True,
                              max_df=0.90, min_df=5 if len(docs) >= 500 else 2, max_features=3000)
        X = vec.fit_transform(docs['clean'])
    except ValueError:
        return f'teks terlalu sedikit untuk word cloud ({len(docs)} teks unik di luar News)'
    terms = vec.get_feature_names_out()
    sent = docs['Sentiment'].to_numpy()
    out = {}
    for s in sentiments:
        mask = sent == s
        if not mask.any() or mask.all():
            out[s] = pd.Series(dtype=float)
            continue
        top = pd.Series(np.asarray(X[mask].mean(axis=0)).ravel() - np.asarray(X[~mask].mean(axis=0)).ravel(),
                        index=terms).nlargest(pool)
        top = top[top > 0]
        covered = {w for t in top.index if ' ' in t for w in t.split()}
        out[s] = top[[t for t in top.index if ' ' in t or t not in covered]].head(n)
    return out, counts
