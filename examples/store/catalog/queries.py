"""Fixed relevance judgements. These labels never enter the index."""

import random
from collections import defaultdict

from .inventory import BASE_SIZE, inventory

# Each shopping intent is mapped to a single acceptable product type.
INTENTS = (
    ("something for listening to music over my ears", "Headphones"),
    ("play my collection of old LPs", "Turntable"),
    ("keep the camera steady for night shots", "Tripod"),
    ("carry my photography gear safely", "Camera bag"),
    ("a seat that supports my back while I work", "Office chair"),
    ("illuminate my book at night", "Desk lamp"),
    ("crush espresso beans before brewing", "Coffee grinder"),
    ("measure flour in grams", "Kitchen scale"),
    ("a place to sleep under canvas", "Tent"),
    ("keep me warm when camping overnight", "Sleeping bag"),
    ("a cushion for my neck on a plane", "Travel pillow"),
    ("something with wheels for checked baggage", "Suitcase"),
    ("count my steps and check my pulse", "Fitness tracker"),
    ("weights I can lift with one hand", "Dumbbells"),
    ("clean up dog fur from the rug", "Vacuum cleaner"),
    ("reduce airborne allergens indoors", "Air purifier"),
    ("dry my hair after a shower", "Hair dryer"),
    ("a closer look when applying lipstick", "Makeup mirror"),
    ("charge my mobile without a wall socket", "Power bank"),
    ("prop up my phone during meetings", "Phone stand"),
)
RUSSIAN = (
    ("беспроводная колонка для музыки", "Speaker"),
    ("микрофон для записи подкастов", "Microphone"),
    ("фотоаппарат со сменной оптикой", "Camera"),
    ("объектив для фотокамеры", "Lens"),
    ("компьютерная мышь", "Mouse"),
    ("клавиатура для набора текста", "Keyboard"),
    ("электрический чайник", "Kettle"),
    ("блендер для смузи", "Blender"),
    ("походные ботинки", "Hiking boots"),
    ("гамак между деревьями", "Hammock"),
    ("рюкзак для ноутбука", "Backpack"),
    ("обложка для паспорта", "Passport holder"),
    ("коврик для йоги", "Yoga mat"),
    ("кроссовки для бега", "Running shoes"),
    ("увлажнитель воздуха", "Humidifier"),
    ("настенные часы", "Wall clock"),
    ("электробритва", "Shaver"),
    ("зубная щётка", "Toothbrush"),
    ("защитный чехол для телефона", "Phone case"),
    ("планшет для чтения", "Tablet"),
)


def cases():
    # Sample the original block to compare identical queries at both sizes.
    rows = []
    kinds = defaultdict(list)
    by_feature = defaultdict(list)
    for row in inventory():
        if len(rows) < BASE_SIZE:
            rows.append(row)
        kinds[row["kind"]].append(row["sku"])
        key = (row["kind"], row["feature"], row["color"])
        by_feature[key].append(row["sku"])
    rng = random.Random(391)
    for field in ("sku", "name"):
        for position in rng.sample(range(len(rows)), 20):
            row = rows[int(position)]
            yield field, row[field], {row["sku"]}
    for kind, feature, color in rng.sample(sorted(by_feature), 20):
        yield "attribute", f"{color} {feature} {kind}", set(by_feature[kind, feature, color])
    for group, pairs in (("intent", INTENTS), ("russian", RUSSIAN)):
        for query, kind in pairs:
            yield group, query, set(kinds[kind])
