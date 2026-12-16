"""Writes retrieval_v0.jsonl. Edit questions here, then run: python -m eval.datasets.make_retrieval_v0

Questions were written by hand from the pages saved on 8 Dec 2026, in customer wording.
The split is decided by a fixed seed, never by looking at results.
"""
from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path

BASE = "https://www.au.bank.in"
R, B = "/support/contact-us/retail/", "/support/contact-us/business/"
FEE, FD = "/service-fee", "/interest-rates/fixed-deposit-interest-rates"
DC, CC = R + "accounts/debit-card-management/", R + "credit-card/"
CHQ, BAL = R + "accounts/cheque-book-related/", R + "accounts/balance-and-transactions-and-statement/"
REG, PAY = R + "au0101-app/au-0101-installation-or-registration-or-login/", R + "payments/fund-transfers/"
TAG, TD = R + "fastag/", R + "term-deposits/"
BLOCK_DC = [DC + "how-do-i-block-my-debit-card", DC + "what-should-i-do-to-hotlist-block-my-debit-card-in-case-of-loss-or-theft"]
BLOCK_CC = CC + "block-and-replace-and-reissue/how-do-i-block-my-credit-card"
POSITIVE_PAY = [CHQ + "how-can-i-raise-positive-pay-request-on-au-0101-app", CHQ + "how-can-i-register-or-use-this-feature-for-my-cheques-through-the-au-0101-app"]
STATEMENT = BAL + "how-can-i-view-download-my-account-statement-on-au-0101-app"
BENEFICIARY, FT_LIMITS = PAY + "how-can-i-add-a-beneficiary-payee-on-au-0101-app", PAY + "what-are-the-daily-limits-for-online-fund-transfers"
FT_CHARGES = PAY + "what-are-the-charges-for-online-fund-transfer"
FORM_121 = TD + "form-121/what-is-the-procedure-to-submit-or-update-form-121-using-the-au-0101-app"
PREMATURE = [TD + "book-or-redeem-fd-or-rd/which-type-of-deposits-are-eligible-for-pre-mature-closure-on-au-0101",
             TD + "book-or-redeem-fd-or-rd/can-i-close-my-fixed-deposit-recurring-deposit-planet-first-au-green-fixed-deposit-using-au-0101-app"]
BOOK_FD = TD + "book-or-redeem-fd-or-rd/how-to-book-a-fixed-recurring-tax-saving-green-fixed-deposit-planet-first-au-green-fd-on-au-0101-app"
REKYC = R + "profile/rekyc-update/what-steps-should-i-take-to-complete-my-re-kyc-process-using-the-au-0101-app"

# (language, category, question, gold pages, gold table labels)
Q = [
    # fees: the gold label names the one account whose table answers the question
    ("en", "fees", "yearly charge for the debit card on my AU Value savings account?", FEE, ["AU Value Savings Account > Debit Card"]),
    ("en", "fees", "what minimum balance do I have to keep in a Royale savings account", FEE, ["AU Royale Savings Account > Eligibilty Criteria"]),
    ("en", "fees", "my cheque bounced because of low balance, how much will the bank cut? I have a Platinum savings account", FEE, ["AU Platinum Savings Account > Transactions"]),
    ("en", "fees", "cost of replacing a lost card on the kids account", FEE, ["AU Kids Savings Account > Debit Card"]),
    ("en", "fees", "how much cash can I deposit free every month with the Digital savings account", FEE, ["AU Digital Savings Account > Payment And Collection Services", "AU Digital Savings Account > Free Services"]),
    ("hinglish", "fees", "women savings account me debit card ka saal ka kitna charge lagta hai", FEE, ["AU Women Savings Account > Debit Card"]),
    ("hinglish", "fees", "senior citizen account me minimum balance kitna rakhna padta hai", FEE, ["AU Senior Citizen Savings Account > Eligibilty Criteria"]),
    ("hinglish", "fees", "value account me balance kam ho gaya to penalty kitni lagegi", FEE, ["AU Value Savings Account > Eligibilty Criteria"]),
    ("hi", "fees", "किसान बचत खाते के डेबिट कार्ड की सालाना फीस कितनी है", FEE, ["AU Kisan Savings Account > Debit Card"]),
    ("hi", "fees", "रॉयल बचत खाते में न्यूनतम बैलेंस कितना रखना होता है", FEE, ["AU Royale Savings Account > Eligibilty Criteria"]),
    # rates
    ("en", "rates", "how much interest will my mother get on a 1 year FD, she is 65", FD, ["2. Senior Citizen Fixed Deposit"]),
    ("en", "rates", "current FD interest for 18 months", FD, ["1.a) Domestic"]),
    ("en", "rates", "FD that pays interest every month, what's the rate", FD, ["3. For Domestic, NRE** & NRO Retail Monthly Payout"]),
    ("hinglish", "rates", "3 saal ki FD pe kitna byaj milega", FD, ["1.a) Domestic"]),
    ("hi", "rates", "वरिष्ठ नागरिकों को एफडी पर कितना ब्याज मिलता है", FD, ["2. Senior Citizen Fixed Deposit"]),
    # lost card
    ("en", "lost_card", "lost debit card", BLOCK_DC, None),
    ("en", "lost_card", "someone stole my wallet, I need to stop my ATM card right now", BLOCK_DC, None),
    ("en", "lost_card", "can't find my credit card anywhere, how to freeze it", BLOCK_CC, None),
    ("hinglish", "lost_card", "mera atm card chori ho gaya hai band karna hai", BLOCK_DC, None),
    ("hinglish", "lost_card", "credit card kho gaya kaise block karu", BLOCK_CC, None),
    ("hi", "lost_card", "मेरा डेबिट कार्ड खो गया है, क्या करूँ", BLOCK_DC, None),
    ("hi", "lost_card", "क्रेडिट कार्ड चोरी हो गया, ब्लॉक कैसे करें", BLOCK_CC, None),
    # faq
    ("en", "faq", "I need last 6 months statement for my visa application", STATEMENT, None),
    ("en", "faq", "forgot the pin I use to open the app", REG + "i-have-forgotten-my-mpin-how-can-i-reset-it", None),
    ("en", "faq", "toll was deducted twice from my fastag", TAG + "fastag-account-details/what-do-i-do-if-there-is-an-incorrect-deduction-of-toll-charges", None),
    ("en", "faq", "sent money but the other person did not receive it, will I get a refund", PAY + "if-a-transaction-is-not-credited-to-the-beneficiary-account-do-i-get-the-money-back", None),
    ("en", "faq", "stop a cheque I already gave to someone", CHQ + "how-can-i-place-a-request-to-stop-the-payment-of-a-cheque-i-have-issued-using-the-au-0101-app", None),
    ("en", "faq", "can I use my debit card outside India, how to switch it on", DC + "can-i-enable-international-transactions-on-my-debit-card-using-au-0101", None),
    ("en", "faq", "break my FD before maturity", PREMATURE, None),
    ("en", "faq", "stop getting marketing calls from the bank", R + "contact-us/do-not-disturb/how-do-i-register-for-dnc", None),
    ("en", "faq", "is NEFT available on Sunday night", PAY + "what-are-the-timings-for-online-fund-transfer", None),
    ("en", "faq", "how do I use my card points", CC + "reward-points/how-do-i-redeem-my-credit-card-reward-points-through-au-0101-app", None),
    ("hinglish", "faq", "cheque book kaise mangwaye", CHQ + "how-do-i-request-for-cheque-book-through-au-0101-app", None),
    ("hinglish", "faq", "atm pin bhul gaya naya pin kaise banau", [DC + "how-can-i-reset-my-debit-card-pin-on-au-0101-app", "/blogs/generate-debit-card-pin-guide"], None),
    ("hinglish", "faq", "naya payee kaise add kare", BENEFICIARY, None),
    ("hinglish", "faq", "ek din me kitna paisa online bhej sakte hai", FT_LIMITS, None),
    ("hinglish", "faq", "phone chori ho gaya app ko band kaise karu", REG + "how-do-i-de-register-from-au-0101-app-if-my-phone-is-lost-stolen", None),
    ("hinglish", "faq", "fastag recharge kiya par paisa nahi aaya", TAG + "fastag-recharge/what-if-i-have-recharged-the-fastag-but-money-is-not-credited-in-my-fastag-account", None),
    ("hinglish", "faq", "credit card ka bill kaise bharu", CC + "statement-and-card-or-bill-details-and-payment/how-do-i-pay-my-credit-card-bill-through-au-0101-app", None),
    ("hinglish", "faq", "fd me nominee kaise jode", TD + "view-or-update-fd-or-rd-details-and-download-advice-and-interest-certificate/how-do-i-add-or-update-nominee-for-my-fd-rd-account-through-au-0101-app", None),
    ("hinglish", "faq", "ghar baithe khata kaise khole", R + "accounts/opening-an-account/how-do-i-open-a-savings-account-on-au-0101-app", None),
    ("hi", "faq", "लॉकर कैसे बुक करें", R + "accounts/locker-related/how-to-book-a-locker-on-au-0101-app", None),
    ("hi", "faq", "मुझे ओटीपी नहीं आ रहा है", R + "au0101-app/au-0101-app-other-queries/i-am-stuck-at-the-otp-page-and-have-not-received-any-sms-how-do-i-move-further", None),
    ("hi", "faq", "खाते का बैलेंस कैसे देखें", BAL + "how-can-i-check-my-account-balance", None),
    ("hi", "faq", "दोबारा केवाईसी कैसे करवाएं", REKYC, None),
    ("hi", "faq", "होम लोन का ब्याज प्रमाण पत्र चाहिए टैक्स के लिए", R + "loans/loan-details-or-statement-or-interest-certificate/how-do-i-download-my-home-loan-interest-certificate-for-tax-filing-through-the-au-0101-app", None),
    # product
    ("en", "product", "how much do foreign banks deduct when my client sends dollars to my AU account", "/business-banking/intermediary-bank-charges", None),
    ("en", "product", "does the rupay classic card come with any insurance", "/personal-banking/debit-cards/rupay-classic-debit-card", None),
    ("en", "product", "term insurance from kotak, what payout choices are there", "/personal-banking/life-insurance/term-plan/kotak-life/kotak-e-term", None),
    ("hinglish", "product", "haryana roadways wala bus card", "/personal-banking/prepaid-cards", None),
    ("hi", "product", "रुपे क्लासिक डेबिट कार्ड के लिए आवेदन कैसे करें", "/personal-banking/debit-cards/rupay-classic-debit-card", None),
    # multi_page: every page or table listed is needed
    ("en", "multi_page", "compare minimum balance for Value and Royale savings accounts", FEE, ["AU Value Savings Account > Eligibilty Criteria", "AU Royale Savings Account > Eligibilty Criteria"]),
    ("en", "multi_page", "what are the charges and the daily limit for IMPS and NEFT from the app", [FT_CHARGES, FT_LIMITS], None),
    ("en", "multi_page", "I lost my phone and my debit card together, what should I block", [REG + "how-do-i-de-register-from-au-0101-app-if-my-phone-is-lost-stolen", BLOCK_DC[1]], None),
    ("hinglish", "multi_page", "naya payee add karke paisa kaise bheju aur limit kitni hai", [BENEFICIARY, FT_LIMITS], None),
    ("hinglish", "multi_page", "fd kholni hai aur tds se bachne ka form bhi bharna hai", [BOOK_FD, FORM_121], None),
    # typo
    ("en", "typo", "how to chnage debit crad pin", [DC + "how-can-i-reset-my-debit-card-pin-on-au-0101-app", "/blogs/generate-debit-card-pin-guide"], None),
    ("en", "typo", "acount statment downlod", STATEMENT, None),
    ("en", "typo", "postive pay for chequ", POSITIVE_PAY, None),
    ("en", "typo", "fasttag recharg kaha se hoga", TAG + "fastag-recharge/how-to-recharge-my-au-fastag-wallet", None),
    ("hinglish", "typo", "credt card block krna h", BLOCK_CC, None),
    ("hinglish", "typo", "re kyc kese kre", REKYC, None),
]


def rows() -> list[dict]:
    out = [{
        "id": f"r{n:03d}", "question": q, "lang": lang, "category": cat,
        "gold_urls": [BASE + p for p in ([pages] if isinstance(pages, str) else pages)],
        "gold_context": ctx, "split": "dev",
    } for n, (lang, cat, q, pages, ctx) in enumerate(Q, 1)]
    # Walk category by category, language by language, and hide one question in every five.
    order = out[:]
    random.Random(20261214).shuffle(order)
    order.sort(key=lambda r: (r["category"], r["lang"]))
    for r in order[2::5]:
        r["split"] = "hidden"
    return out


if __name__ == "__main__":
    data = rows()
    path = Path(__file__).with_name("retrieval_v0.jsonl")
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data), encoding="utf-8", newline="\n")
    print(len(data), *(dict(Counter(r[k] for r in data)) for k in ("lang", "category", "split")))
    print("hidden", dict(Counter((r["category"], r["lang"]) for r in data if r["split"] == "hidden")))
