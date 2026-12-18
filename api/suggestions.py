"""Follow-up questions shown as buttons. Fixed wording on topics the index covers, so no model call is needed."""
from __future__ import annotations

_CARD = {
    "en": ["How do I apply for a RuPay Classic debit card?", "What does a replacement debit card cost on AU Value Savings Account?"],
    "hinglish": ["RuPay Classic debit card kaise apply karu?", "AU Value Savings Account me replacement debit card ki fee kitni hai?"],
    "hi": ["RuPay Classic डेबिट कार्ड के लिए आवेदन कैसे करें?", "AU Value Savings Account में डेबिट कार्ड बदलने का शुल्क कितना है?"]}
_FEES = {
    "en": ["What is the minimum balance for this account?", "What are the cash deposit charges for this account?"],
    "hinglish": ["Is account ka minimum balance kitna hai?", "Is account me cash deposit charges kitne hain?"],
    "hi": ["इस खाते का न्यूनतम बैलेंस कितना है?", "इस खाते में नकद जमा शुल्क कितना है?"]}
_RATES = {
    "en": ["What is the rate for 2 years?", "What is the senior citizen FD rate for 3 years?", "How do I open an FD in the app?"],
    "hinglish": ["2 saal ke liye rate kya hai?", "Senior citizen ke liye 3 saal ka FD rate?", "App me FD kaise kholu?"],
    "hi": ["2 साल के लिए दर क्या है?", "वरिष्ठ नागरिक के लिए 3 साल की FD दर?", "ऐप में FD कैसे खोलें?"]}
_OTHER = {
    "en": ["How do I check my account balance?", "What are the AU helpline numbers?"],
    "hinglish": ["Account balance kaise check karu?", "AU helpline number kya hai?"],
    "hi": ["खाते का बैलेंस कैसे देखें?", "AU हेल्पलाइन नंबर क्या है?"]}


def follow_ups(route: str, lang: str, question: str, cites: list[dict]) -> list[str]:
    if route.startswith("lost") and "card" in route:
        options = _CARD
    elif route == "info" and any("/service-fee" in c["url"] for c in cites):
        options = _FEES
    elif route == "info" and any("fixed-deposit-interest" in c["url"] for c in cites):
        options = _RATES
    elif route.startswith(("lost", "fraud", "otp", "failed", "complaint", "error", "busy", "day_limit")):
        return []  # an urgent reply should not be followed by distractions
    else:
        options = _OTHER
    return [q for q in options[lang] if q.lower() != question.lower()]
