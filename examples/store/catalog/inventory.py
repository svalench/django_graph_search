"""Deterministic synthetic inventory. No query labels or translations in documents."""

import itertools
import random

# Keep the original 10,000 rows as the first block, including prices and SKUs.
BRAND_GROUPS = (
    ("Vela", "Alto", "Kite", "Forma", "Dune"),
    ("Orvia", "Sola", "Fenn", "Lumo", "Aster"),
    ("Pavo", "Haven", "Tern", "Oriel", "Brio"),
    ("Edda", "Rivo", "Nomi", "Coda", "Lark"),
    ("Mira", "Axon", "Daro", "Linden", "Sable"),
    ("Nexa", "Fjord", "Faro", "Vale", "Della"),
    ("Lira", "Bora", "Vanto", "Kora", "Onda"),
    ("Zeno", "Terra", "Cove", "Mello", "Iris"),
    ("Aero", "Elio", "Runa", "Opal", "Ridge"),
    ("Arvo", "Ember", "Moss", "Gale", "Kivo"),
)
COLORS = ("Black", "Ivory", "Sage", "Coral", "Cobalt", "Sand", "Plum", "Silver")
EDITIONS = ("One", "Air", "Plus", "Pro", "Max")
DEPARTMENTS = (
    "Audio",
    "Photography",
    "Office",
    "Kitchen",
    "Outdoors",
    "Travel",
    "Fitness",
    "Home",
    "Personal care",
    "Mobile",
)
# Five product types per department. Each edition has a different feature tag.
DATA = """
Headphones|Over-ear stereo sound with cushioned ear cups|noise cancelling,wired,folding,wireless,studio|89
Earbuds|Compact in-ear audio with a pocket charging case|sport,waterproof,wireless,noise cancelling,open fit|59
Speaker|Portable music system with deep bass|bluetooth,stereo,waterproof,smart,outdoor|65
Microphone|Clear voice capture for podcasts and recordings|USB,wireless,clip on,studio,condenser|48
Turntable|Belt drive record player for vinyl albums|manual,automatic,stereo,bluetooth,USB|145
Camera|Digital still photography with interchangeable lenses|compact,mirrorless,waterproof,full frame,instant|289
Tripod|Stable three leg stand for long exposure photography|mini,flexible,travel,carbon,studio|35
Lens|Optical glass for a digital camera body|portrait,macro,wide angle,telephoto,zoom|175
Flash|External light for indoor photo shoots|compact,wireless,ring,studio,bounce|78
Camera bag|Padded protection for lenses and photography equipment|sling,waterproof,shoulder,modular,roller|65
Keyboard|Desktop typing with adjustable feet|quiet,mechanical,wireless,ergonomic,backlit|54
Mouse|Precise cursor control for desktop computers|compact,wireless,vertical,ergonomic,gaming|32
Monitor|High resolution computer display with adjustable stand|portable,curved,ultrawide,4K,gaming|195
Desk lamp|Directional reading light for a workspace|dimmable,LED,cordless,clamp,touch|29
Office chair|Adjustable seat with lumbar support for long workdays|mesh,swivel,folding,ergonomic,reclining|129
Coffee grinder|Burr mill for freshly ground beans|manual,ceramic,portable,electric,conical|38
Kettle|Fast boiling water for tea|electric,glass,travel,gooseneck,temperature control|34
Blender|Mix fruit and ice into smoothies|portable,hand,glass,high speed,quiet|49
Toaster|Crisp slices of bread for breakfast|compact,two slot,wide slot,defrost,four slot|35
Kitchen scale|Weigh ingredients for accurate baking|digital,glass,compact,precision,rechargeable|19
Tent|Waterproof shelter for overnight camping|solo,two person,ultralight,family,winter|115
Sleeping bag|Insulated bedding for cold nights outdoors|summer,compact,down,winter,double|74
Lantern|Portable area lighting for campsites|solar,LED,folding,rechargeable,waterproof|25
Hiking boots|Ankle support and grip on rocky trails|lightweight,waterproof,leather,insulated,high top|84
Hammock|Suspended fabric bed between trees|single,compact,travel,double,mosquito net|32
Backpack|Padded straps and laptop compartment for daily commuting|compact,waterproof,roll top,expandable,hiking|54
Suitcase|Rolling luggage for flights with a telescopic handle|cabin,lightweight,hard shell,expandable,large|99
Travel pillow|Neck support for sleeping on long flights|inflatable,memory foam,compact,adjustable,cooling|18
Passport holder|Document wallet for tickets and identification|slim,leather,waterproof,RFID,family|16
Travel adapter|Universal plug for international power sockets|compact,USB,grounded,fast charging,dual port|22
Yoga mat|Non slip surface for floor stretches and exercise|thin,travel,cork,thick,extra long|27
Dumbbells|Pair of hand weights for strength training|rubber,lightweight,iron,adjustable,heavy|45
Running shoes|Cushioned footwear for road racing|lightweight,mesh,stability,trail,waterproof|78
Fitness tracker|Wrist band for steps and heart rate monitoring|slim,waterproof,sleep,GPS,smart|55
Water bottle|Reusable hydration for workouts|steel,insulated,glass,filtered,sport|16
Air purifier|Remove dust and pollen from indoor air|compact,HEPA,quiet,smart,large room|105
Vacuum cleaner|Suction for pet hair on carpets and floors|handheld,cordless,robot,bagless,wet dry|120
Humidifier|Cool mist adds moisture to dry rooms|compact,ultrasonic,quiet,smart,large tank|37
Wall clock|Analog time display for living rooms|round,silent,wood,modern,oversized|24
Throw blanket|Soft warm cover for the sofa|fleece,cotton,woven,wool,weighted|29
Hair dryer|Warm airflow for styling wet hair|folding,ionic,travel,quiet,diffuser|39
Toothbrush|Daily dental cleaning with a built in timer|electric,sonic,soft,travel,rechargeable|26
Shaver|Smooth facial grooming with a flexible head|rotary,foil,cordless,waterproof,travel|46
Makeup mirror|Magnified reflection for cosmetics|folding,LED,travel,touch,adjustable|19
Bathroom scale|Body weight measurements at home|digital,glass,compact,smart,precision|25
Power bank|Portable battery to recharge a phone away from outlets|compact,solar,magnetic,fast charging,high capacity|32
Phone case|Protective mobile cover against drops and scratches|clear,leather,shockproof,magnetic,wallet|16
Charging cable|Connect a phone to a computer or wall charger|USB,braided,short,fast charging,long|9
Tablet|Touchscreen device for reading and watching movies|compact,stylus,cellular,large screen,high resolution|169
Phone stand|Hands free support for video calls at a desk|folding,adjustable,magnetic,rotating,clamp|14
"""

KINDS = [row.split("|") for row in DATA.strip().splitlines()]
BASE_SIZE = len(KINDS) * len(BRAND_GROUPS[0]) * len(EDITIONS) * len(COLORS)
SIZE = BASE_SIZE * len(BRAND_GROUPS)


def inventory():
    rng = random.Random(138)
    for block, brands in enumerate(BRAND_GROUPS):
        combinations = list(
            itertools.product(range(len(KINDS)), brands, range(len(EDITIONS)), COLORS)
        )
        rng.shuffle(combinations)
        for i, (kind_id, brand, edition, color) in enumerate(
            combinations, block * BASE_SIZE + 1
        ):
            kind, description, features, base = KINDS[kind_id]
            yield {
                "sku": f"VX{(i * 7919) % 100000:05d}",
                "name": f"{brand} {kind} {EDITIONS[edition]} {color}",
                "kind": kind,
                "color": color,
                "description": description,
                "department": DEPARTMENTS[kind_id // 5],
                "price": int(base) + edition * 7 + rng.randrange(7),
                "feature": features.split(",")[edition].strip(),
            }
