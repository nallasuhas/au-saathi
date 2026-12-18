"""Fixed replies in English, Hinglish and Hindi.

Steps and phone numbers come from AU's own pages. Phone numbers are read from the index, not
typed here, and steps are used only while the page they came from still says the same thing.
"""
from __future__ import annotations

import re
from typing import Any

BASE = "https://www.au.bank.in"
CONTACT_URL = BASE + "/support/contact-us"
CONTACT_TITLE = "AU contact channels"
COMPLAINT_URL = CONTACT_URL + "/raise-complaint"
_R = CONTACT_URL + "/retail/"

# name -> (official page, words that must still be on it, steps per language)
STEPS: dict[str, tuple[str, tuple[str, ...], dict[str, str]]] = {
    "debit": (
        _R + "accounts/debit-card-management/what-should-i-do-to-hotlist-block-my-debit-card-in-case-of-loss-or-theft",
        ("AU 0101 App", "Debit Card", "Block this Card"), {
            "en": "Debit card: log in to the AU 0101 app, tap 'Debit Card', then 'Block this Card'.",
            "hinglish": "Debit card: AU 0101 app me login karein, 'Debit Card' par tap karein, phir 'Block this Card' chunein.",
            "hi": "डेबिट कार्ड: AU 0101 ऐप में लॉग इन करें, 'Debit Card' पर टैप करें, फिर 'Block this Card' चुनें।"}),
    "credit": (
        _R + "credit-card/block-and-replace-and-reissue/how-do-i-block-my-credit-card",
        ("Credit Card", "3-dot menu", "Block/Unblock Credit Card", "MPIN"), {
            "en": "Credit card: in the AU 0101 app open 'Credit Card', tap the 3-dot menu, choose 'Block/Unblock Credit Card', "
                  "then confirm with your MPIN in the app.",
            "hinglish": "Credit card: AU 0101 app me 'Credit Card' kholein, 3-dot menu par tap karein, 'Block/Unblock Credit Card' "
                        "chunein, phir app me MPIN se confirm karein.",
            "hi": "क्रेडिट कार्ड: AU 0101 ऐप में 'Credit Card' खोलें, 3-dot मेनू पर टैप करें, 'Block/Unblock Credit Card' चुनें, "
                  "फिर ऐप में MPIN से पुष्टि करें।"}),
    "phone": (
        _R + "au0101-app/au-0101-installation-or-registration-or-login/how-do-i-de-register-from-au-0101-app-if-my-phone-is-lost-stolen",
        ("NetBanking", "Settings", "De-Register"), {
            "en": "Phone: log in to AU 0101 NetBanking from another device, go to Settings and choose 'De-Register' to remove the lost phone.",
            "hinglish": "Phone: kisi aur device se AU 0101 NetBanking me login karein, Settings me jaakar 'De-Register' chunein, "
                        "isse khoya hua phone hat jayega.",
            "hi": "फ़ोन: किसी दूसरे डिवाइस से AU 0101 NetBanking में लॉग इन करें, Settings में जाकर 'De-Register' चुनें, "
                  "इससे खोया हुआ फ़ोन हट जाएगा।"}),
    "failed": (
        _R + "payments/fund-transfers/if-a-transaction-is-not-credited-to-the-beneficiary-account-do-i-get-the-money-back",
        ("NEFT and RTGS", "within 2 hours", "credited to your account"), {
            "en": "For NEFT and RTGS, if the other bank cannot credit the money, it returns it to AU within 2 hours, and AU then credits your account.",
            "hinglish": "NEFT aur RTGS me, agar dusra bank paisa credit nahi kar pata, to wo 2 ghante ke andar AU ko wapas bhejta hai, "
                        "aur phir AU aapke account me credit karta hai.",
            "hi": "NEFT और RTGS में, अगर दूसरा बैंक पैसा जमा नहीं कर पाता, तो वह 2 घंटे के अंदर AU को लौटा देता है, "
                  "और फिर AU आपके खाते में जमा करता है।"}),
}

_OPENING = {
    "lost": {"en": "Please block it right away.", "hinglish": "Kripya ise turant block karein.", "hi": "कृपया इसे तुरंत ब्लॉक करें।"},
    "fraud": {
        "en": "Please act right away: call AU now and ask them to block your cards and report the transaction.",
        "hinglish": "Turant karein: AU ko abhi call karein, apne cards block karwayein aur transaction report karein.",
        "hi": "तुरंत करें: AU को अभी कॉल करें, अपने कार्ड ब्लॉक करवाएँ और लेनदेन की शिकायत दर्ज कराएँ।"},
    "otp_shared": {
        "en": "Please act right away: call AU now, tell them you shared a secret code, and block your card. Change your MPIN and passwords.",
        "hinglish": "Turant karein: AU ko abhi call karein, batayein ki aapne secret code share kiya hai, aur card block karein. "
                    "Apna MPIN aur passwords badlein.",
        "hi": "तुरंत करें: AU को अभी कॉल करें, बताएँ कि आपने गुप्त कोड साझा किया है, और कार्ड ब्लॉक करें। अपना MPIN और पासवर्ड बदलें।"},
    "failed": {
        "en": "I can't see your transactions here.", "hinglish": "Main yahan aapke transactions nahi dekh sakta.",
        "hi": "मैं यहाँ आपके लेनदेन नहीं देख सकता।"},
    "complaint": {
        "en": f"You can raise a complaint with AU here: {COMPLAINT_URL}",
        "hinglish": f"Aap AU me complaint yahan darj kar sakte hain: {COMPLAINT_URL}",
        "hi": f"आप AU में शिकायत यहाँ दर्ज कर सकते हैं: {COMPLAINT_URL}"},
}
_CALL = {
    "banking": {"en": "Call AU banking services (toll-free): {}", "hinglish": "AU banking services ko call karein (toll-free): {}",
                "hi": "AU बैंकिंग सेवा को कॉल करें (टोल-फ्री): {}"},
    "credit": {"en": "Credit card helpline (toll-free): {}", "hinglish": "Credit card helpline (toll-free): {}",
               "hi": "क्रेडिट कार्ड हेल्पलाइन (टोल-फ्री): {}"},
}

WARNING = {
    "en": "For your safety: never share your OTP, PIN, CVV, password, card or account number with anyone, not even here. "
          "I have hidden what you typed.",
    "hinglish": "Aapki suraksha ke liye: OTP, PIN, CVV, password, card ya account number kabhi kisi ke saath share na karein, "
                "yahan bhi nahi. Aapne jo likha tha use maine chhupa diya hai.",
    "hi": "आपकी सुरक्षा के लिए: OTP, PIN, CVV, पासवर्ड, कार्ड या खाता नंबर कभी किसी के साथ साझा न करें, यहाँ भी नहीं। "
          "आपने जो लिखा था उसे मैंने छिपा दिया है।"}
INJECTION = {
    "en": "I can't share or change how I work. I can help with AU Small Finance Bank's products, fees, rates and services. "
          "What would you like to know?",
    "hinglish": "Main apne niyam na bata sakta hoon, na badal sakta hoon. AU Small Finance Bank ke products, fees, rates aur "
                "services me madad kar sakta hoon. Aap kya jaanna chahenge?",
    "hi": "मैं अपने नियम न बता सकता हूँ, न बदल सकता हूँ। AU Small Finance Bank के उत्पाद, शुल्क, दरें और सेवाओं में मदद कर सकता हूँ। "
          "आप क्या जानना चाहेंगे?"}
SECURE = {
    "en": "I can't see or change your account here.",
    "hinglish": "Main yahan aapka account na dekh sakta hoon, na badal sakta hoon.",
    "hi": "मैं यहाँ आपका खाता न देख सकता हूँ, न बदल सकता हूँ।"}
LOG_IN = {
    "en": "Please log in to the AU 0101 app or NetBanking, or call AU:",
    "hinglish": "Kripya AU 0101 app ya NetBanking me login karein, ya AU ko call karein:",
    "hi": "कृपया AU 0101 ऐप या NetBanking में लॉग इन करें, या AU को कॉल करें:"}
ADVICE = {
    "en": "I can't recommend what you personally should choose. A qualified adviser can look at your goals and risk.",
    "hinglish": "Aapke liye kya sahi rahega, ye main recommend nahi kar sakta. Koi qualified adviser aapke goals aur "
                "risk dekh kar bata sakta hai.",
    "hi": "आपके लिए क्या सही रहेगा, यह मैं नहीं सुझा सकता। कोई योग्य सलाहकार आपके लक्ष्य और जोखिम देखकर बता सकता है।"}
ADVICE_LINK = {"en": "This AU page may help:", "hinglish": "AU ka ye page kaam aa sakta hai:", "hi": "AU का यह पेज मदद कर सकता है:"}
OUT_OF_SCOPE = {
    "en": "I can only help with AU Small Finance Bank's products and services. Is there something about AU I can help with?",
    "hinglish": "Main sirf AU Small Finance Bank ke products aur services me madad kar sakta hoon. AU ke baare me kuch poochna hai?",
    "hi": "मैं केवल AU Small Finance Bank के उत्पादों और सेवाओं में मदद कर सकता हूँ। AU के बारे में कुछ पूछना है?"}
AMBIGUOUS = {
    "en": "Could you tell me a little more? For example, which account, card or service is this about?",
    "hinglish": "Thoda aur batayenge? Jaise, ye kis account, card ya service ke baare me hai?",
    "hi": "थोड़ा और बताएँगे? जैसे, यह किस खाते, कार्ड या सेवा के बारे में है?"}
NOT_FOUND = {
    "en": "I couldn't find this on the AU pages I have. Please check with AU directly:",
    "hinglish": "Mere paas jo AU pages hain, unme ye nahi mila. Kripya seedhe AU se poochein:",
    "hi": "मेरे पास उपलब्ध AU पेजों में यह नहीं मिला। कृपया सीधे AU से पूछें:"}
CLOSEST = {"en": "The closest page I found:", "hinglish": "Sabse milta-julta page:", "hi": "सबसे मिलता-जुलता पेज:"}
PAGES_MAY_HELP = {"en": "These AU pages may help:", "hinglish": "AU ke ye pages kaam aa sakte hain:", "hi": "AU के ये पेज मदद कर सकते हैं:"}
SEE_SOURCE = {
    "en": "See the source page for the exact figure: {}", "hinglish": "Sahi figure ke liye source page dekhein: {}",
    "hi": "सही आंकड़े के लिए स्रोत पेज देखें: {}"}
ASK_TENURE = {
    "en": "Which tenure are you looking at, and are you a senior citizen?",
    "hinglish": "Aap kitne samay ke liye deposit karna chahte hain, aur kya aap senior citizen hain?",
    "hi": "आप कितनी अवधि के लिए जमा करना चाहते हैं, और क्या आप वरिष्ठ नागरिक हैं?"}
ASK_TENURE_ONLY = {
    "en": "Which tenure are you looking at?",
    "hinglish": "Aap kitne samay ke liye deposit karna chahte hain?",
    "hi": "आप कितनी अवधि के लिए जमा करना चाहते हैं?"}

FAILED = {
    "en": "Sorry, I can't answer right now. Please try again in a minute, or contact AU:",
    "hinglish": "Maaf kijiye, abhi jawab nahi de pa raha. Ek minute baad phir try karein, ya AU se sampark karein:",
    "hi": "माफ़ कीजिए, अभी जवाब नहीं दे पा रहा। एक मिनट बाद फिर कोशिश करें, या AU से संपर्क करें:"}
BUSY = {
    "en": "I'm helping many people right now. Please try again in a moment, or contact AU:",
    "hinglish": "Abhi bahut log sawaal pooch rahe hain. Kripya thodi der baad phir try karein, ya AU se sampark karein:",
    "hi": "अभी बहुत लोग सवाल पूछ रहे हैं। कृपया थोड़ी देर बाद फिर कोशिश करें, या AU से संपर्क करें:"}
DAY_LIMIT = {
    "en": "I can only show links for the rest of today. For anything urgent, contact AU:",
    "hinglish": "Aaj ke liye main sirf links dikha sakta hoon. Zaroori kaam ke liye AU se sampark karein:",
    "hi": "आज के लिए मैं केवल लिंक दिखा सकता हूँ। ज़रूरी काम के लिए AU से संपर्क करें:"}

_RULES: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {  # opening, steps, helplines
    "lost_debit_card": ("lost", ("debit",), ("banking",)),
    "lost_credit_card": ("lost", ("credit",), ("credit",)),
    "lost_card": ("lost", ("debit", "credit"), ("banking", "credit")),
    "lost_phone": ("lost", ("phone",), ("banking",)),
    "lost_card_and_phone": ("lost", ("phone", "debit"), ("banking", "credit")),
    "fraud": ("fraud", ("debit", "credit"), ("banking", "credit")),
    "otp_shared": ("otp_shared", ("debit", "credit"), ("banking", "credit")),
    "failed_transaction": ("failed", ("failed",), ("banking",)),
    "complaint": ("complaint", (), ("banking",)),
}


def helplines(contact_text: str) -> dict[str, list[str]]:
    """Toll-free numbers under each label of the AU contact channels document."""
    out: dict[str, list[str]] = {"banking": [], "credit": []}
    current: str | None = None
    for line in contact_text.splitlines():
        line = line.strip()
        if re.fullmatch(r"\+?[\d -]{8,}", line):
            if current and line.startswith("1800"):
                out[current].append(line)
        elif line.startswith("Banking Services"):
            current = "banking"
        elif line.startswith("Credit Card Services"):
            current = "credit"
        elif line and not line.startswith("("):
            current = None
    return out


class FixedReplies:
    """Built once at start-up, so urgent replies need no search and no model."""

    def __init__(self, searcher: Any):
        contact = searcher.chunk(CONTACT_URL, CONTACT_TITLE)
        if contact is None:
            raise RuntimeError("The index has no 'AU contact channels' document. Rebuild it: python -m indexer build")
        self.contact = contact
        self.numbers = helplines(contact["text"])
        if not self.numbers["banking"]:
            raise RuntimeError("No banking helpline found in the 'AU contact channels' document")
        self.steps: dict[str, dict] = {}
        self.changed: list[str] = []  # pages that no longer match our wording; shown in /v1/health
        for name, (url, words, _) in STEPS.items():
            page = searcher.chunk(url)
            if page and all(w.lower() in page["text"].lower() for w in words):
                self.steps[name] = page
            else:
                self.changed.append(url)

    def call_lines(self, lang: str, which: tuple[str, ...] = ("banking",)) -> str:
        return "\n".join("- " + _CALL[w][lang].format(", ".join(self.numbers[w])) for w in which if self.numbers[w])

    def for_rule(self, name: str, lang: str) -> tuple[str, list[dict]]:
        """Reply text with [n] citations, and the passages they point to."""
        opening, steps, lines = _RULES[name]
        sources: list[dict] = []
        out = [_OPENING[opening][lang]]
        for step in steps:
            if step in self.steps:
                sources.append(self.steps[step])
                out.append(f"- {STEPS[step][2][lang]} [{len(sources)}]")
        sources.append(self.contact)
        out += [f"{line} [{len(sources)}]" for line in self.call_lines(lang, lines).splitlines()]
        return "\n".join(out), sources
