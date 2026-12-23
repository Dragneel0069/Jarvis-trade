"""Dashboard commands after the wake gate. Do not interpret order requests."""
import re, unicodedata

def normalized(text):
    text=unicodedata.normalize("NFKC",text.casefold()).replace("़","")
    return " ".join(re.sub(r"[^\w\u0900-\u097f]+"," ",text).split())

def is_launch(text):
    q=normalized(text)
    trading=r"(?:trading|tr[ae]ding|training|ट्रेडिंग|ट्रेडिन्ग|ट्रेडिंग्|ट्रेडिग|ट्रैडिंग|ट्रेनिंग)"
    name=r"(?:jar\s*v[ie]s|jarvice|jervis|जार्?\s*व[िी]स|जार्?\s*बिस|जार्?\s*वीस)"
    dashboard=r"(?:dash\s*board|डैश\s*बोर्ड)"
    verb=r"(?:open|start|launch|kholo|khol\s*do|chalu|ओपन|ओपेन|खोलो|खोल\s*दो|खोल|चालू|स्टार्ट)"
    app=rf"(?:{name} {trading}(?: {dashboard})?|(?:{trading}\s*)?(?:{name}(?: {dashboard})?|{dashboard})|{trading})"
    return bool(re.fullmatch(rf"(?:(?:hey jarvis|jarvis|please|प्लीज|can you|could you) )*(?:{verb} (?:the )?{app}|{app} (?:ko |को )?{verb})(?: (?:please|karo|kar do|करो|कर दो|प्लीज))*",q))

def maybe_launch(text):
    q=normalized(text)
    if len(q.split())>7 or re.search(r"\b(?:not|never|don|stop|close|trade|trades|buy|sell|position|positions|what|why|how|google|play|मत|नहीं|बंद|ट्रेड|क्या)\b",q):
        return False
    return bool(re.search(r"jar|jerv|trad|dash|open|जार|जर्व|जाव|ट्रेड|ओपन|वोपन|खोल|डैश",q))
