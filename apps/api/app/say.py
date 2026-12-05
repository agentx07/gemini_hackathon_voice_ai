"""Spoken lines. Numbers stay digits. The language follows the clip."""


def line(language: str, key: str, **fields: object) -> str:
    table = PHRASES.get(language, PHRASES["en"])
    template = table.get(key, PHRASES["en"][key])
    return template.format(**fields)


def when_phrase(language: str, days: int) -> str:
    if language == "hi":
        return f"{days} din mein"
    if language == "ta":
        return f"{days} naal la"
    if days == 1:
        return "in 1 day"
    return f"in {days} days"


PHRASES: dict[str, dict[str, str]] = {
    "en": {
        "cancel": "Cancelled. Nothing was sent.",
        "ask_product": "Which product? Rice, dal, oil, or soap?",
        "ask_qty": "How many kg, litres, or pieces?",
        "ask_days": "In 1, 2, or 4 days?",
        "amend": "Change {order} from {previous:g} {unit} to {qty:g} {unit}? The payment term stays.",
        "summary": "{qty:g} {unit} {product}, {when}, to {shop}. Is that right?",
        "credit": "This shop owes Rs {balance:g}. The limit is Rs {limit:g}. I cannot place this refill.",
        "cannot": "We cannot do that quantity by that date. The open order stays as it was.",
        "quote": "Total is Rs {total:.2f}. {term}. Due on {due}. Say yes to place this refill.",
        "save_failed": "I could not save that. The order was not written.",
        "placed": "Okay, thank you. Order {order} is placed. Total Rs {total:.2f}. {term}. Due {due}.",
        "updated": "Okay, thank you. {order} is now version {version}. New total Rs {total:.2f}. Difference Rs {difference:.2f}. Term {term}. Due {due}.",
        "need_slots": "Say the product, the quantity, and whether you need it in 1, 2, or 4 days.",
        "unclear": "Say confirm if that is right. I did not take that as a yes.",
        "unheard": "I didn't catch that. Hold the button and say it again.",
        "manager": "That date is not confirmed yet. The desk will answer. I will not say a price.",
    },
    "hi": {
        "cancel": "Cancel kar diya. Kuch nahi bheja.",
        "ask_product": "Kaun sa samaan? Rice, dal, oil, ya soap?",
        "ask_qty": "Kitna chahiye? Kilo, litre, ya piece?",
        "ask_days": "Kab tak? 1, 2, ya 4 din?",
        "amend": "{order} ko {previous:g} {unit} se {qty:g} {unit} karun? Payment term wahi rahega.",
        "summary": "{qty:g} {unit} {product}, {when}, {shop} ko. Sahi hai?",
        "credit": "Is dukaan par Rs {balance:g} baaki hai. Limit Rs {limit:g} hai. Yeh refill nahi ho sakta.",
        "cannot": "Itni matra us din tak nahi ho sakti. Purana order waisa ka waisa hai.",
        "quote": "Total Rs {total:.2f}. {term}. Due {due}. Yeh refill likhun?",
        "save_failed": "Save nahi hua. Order nahi likha.",
        "placed": "Theek hai, shukriya. Order {order} lag gaya. Total Rs {total:.2f}. {term}. Due {due}.",
        "updated": "Theek hai, shukriya. {order} ab version {version} hai. Naya total Rs {total:.2f}. Farq Rs {difference:.2f}. Term {term}. Due {due}.",
        "need_slots": "Samaan, matra, aur 1, 2, ya 4 din boliye.",
        "unclear": "Haan ya nahi, saaf boliye. Maine abhi kuch nahi badla.",
        "unheard": "Samajh nahi aaya. Button daba ke phir se boliye.",
        "manager": "Woh din abhi confirm nahi hai. Desk jawab dega. Main price nahi bolunga.",
    },
    "ta": {
        "cancel": "Cancel aachu. Onnum anuppala.",
        "ask_product": "Enna venum? Rice, dal, oil, illa soap?",
        "ask_qty": "Evvalavu? Kilo, litre, illa piece?",
        "ask_days": "Eppo? 1, 2, illa 4 naal?",
        "amend": "{order} ah {previous:g} {unit} la irundhu {qty:g} {unit} ah maathattuma? Payment term adhe.",
        "summary": "{qty:g} {unit} {product}, {when}, {shop} ku. Sariya?",
        "credit": "Inga Rs {balance:g} baaki. Limit Rs {limit:g}. Indha refill mudiyathu.",
        "cannot": "Antha alavu antha naal ku mudiyathu. Pazhaya order adhe.",
        "quote": "Total Rs {total:.2f}. {term}. Due {due}. Indha refill eh ezhuthattuma?",
        "save_failed": "Save aagala. Order ezhuthala.",
        "placed": "Sari, nandri. Order {order} confirm aachu. Total Rs {total:.2f}. {term}. Due {due}.",
        "updated": "Sari, nandri. {order} ippo version {version}. Puthu total Rs {total:.2f}. Vidhyasam Rs {difference:.2f}. Term {term}. Due {due}.",
        "need_slots": "Porul, adavu, 1, 2, illa 4 naal sollunga.",
        "unclear": "Aama illa vendaam nu theliva sollunga. Naan onnum maathala.",
        "unheard": "Kekkala. Button ah pidichu thirumba sollunga.",
        "manager": "Antha naal innum confirm aagala. Desk sollum. Naan vilai solla maatran.",
    },
}
