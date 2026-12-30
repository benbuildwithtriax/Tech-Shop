"""The demonstration catalogue: fictional brands and products.

Used by `flask seed-demo` (services/seed.py) and by
scripts/build_catalog_art.py, which draws each product's images from the
`art` and `palette` named here. Every brand and product is invented for
the demo; none refers to a real company or device.
"""

# Finishes for the product artwork (scripts/product_art.py palette keys).
PALETTES = {
    "silver":   {"body": "#D9DCE3", "body_dark": "#8D94A4", "accent": "#3B5BFF", "screen_a": "#3D5AFE", "screen_b": "#14C8C0", "backdrop_a": "#FFFFFF", "backdrop_b": "#E4E7EE"},
    "graphite": {"body": "#4A4F5C", "body_dark": "#1E2129", "accent": "#C8F23C", "screen_a": "#6A4CFF", "screen_b": "#18B7D8", "backdrop_a": "#FBFBFD", "backdrop_b": "#DFE2EA"},
    "sand":     {"body": "#E6DCCB", "body_dark": "#A8997F", "accent": "#E8623A", "screen_a": "#F08A4B", "screen_b": "#D9456B", "backdrop_a": "#FFFDF9", "backdrop_b": "#EFE8DC"},
    "midnight": {"body": "#2B3A67", "body_dark": "#141C36", "accent": "#7CC4FF", "screen_a": "#2F6BFF", "screen_b": "#8A5CF6", "backdrop_a": "#FAFBFF", "backdrop_b": "#DDE3F2"},
    "forest":   {"body": "#3F5D52", "body_dark": "#1D2D27", "accent": "#F2C14E", "screen_a": "#1FA37A", "screen_b": "#0B6FB8", "backdrop_a": "#FBFDFB", "backdrop_b": "#DDE7E1"},
    "coral":    {"body": "#F1EEF0", "body_dark": "#B9B0B6", "accent": "#FF5A4E", "screen_a": "#FF6B6B", "screen_b": "#845EF7", "backdrop_a": "#FFFFFF", "backdrop_b": "#F0E6E8"},
    "ice":      {"body": "#EEF3F8", "body_dark": "#A9B8C8", "accent": "#11A7A0", "screen_a": "#11A7A0", "screen_b": "#3B5BFF", "backdrop_a": "#FFFFFF", "backdrop_b": "#E2EBF2"},
}

CATEGORIES = [
    ("Laptops", "Thin-and-light notebooks and creator workstations for work, study and play."),
    ("Phones & Tablets", "Smartphones and tablets, unlocked and ready for any network."),
    ("Audio", "Headphones, earbuds and speakers tuned for clarity at any volume."),
    ("Wearables", "Smartwatches and fitness bands that keep up with your day."),
    ("Gaming", "Consoles, controllers and headsets for every kind of player."),
    ("Monitors", "Sharp, colour-accurate displays for desks of every size."),
    ("Accessories", "Keyboards, mice, storage, chargers and the small things that matter."),
    ("Cameras & Drones", "Mirrorless cameras, webcams and aerial kit for creators."),
    ("Smart Home", "Wi-Fi, speakers and sensors that make a home run itself."),
]

BRANDS = [
    ("Nimbus", "Laptops and desktops built around quiet performance."),
    ("Kestrel", "Phones and tablets with clean software and long support."),
    ("Auralis", "Audio engineered for detail: headphones, earbuds and speakers."),
    ("Orbit", "Wearables that measure what matters and stay out of the way."),
    ("Lumen", "Displays made for colour-critical work and long days."),
    ("Pixelforge", "Gaming hardware with low latency and no gimmicks."),
    ("Voltic", "Chargers and power banks that are fast, cool and safe."),
    ("Halden", "Keyboards, mice and storage designed to last a decade."),
    ("Vantage", "Cameras and drones for people who make things."),
    ("Hearth", "Smart-home devices that work together out of the box."),
]


def _p(name, brand, category, art, palette, price, stock, description, details, specs,
       compare=None, featured=False, age=60, variants=None):
    return {
        "name": name, "brand": brand, "category": category, "art": art, "palette": palette,
        "price": price, "compare_at_price": compare, "stock": stock, "featured": featured,
        "age_days": age, "description": description, "details": details,
        "specs": [{"label": k, "value": v} for k, v in specs],
        # (name, price or None for the product's price, stock)
        "variants": variants or [],
    }


PRODUCTS = [
    # ---------------- Laptops ----------------
    _p("Nimbus Air 14", "Nimbus", "Laptops", "laptop", "silver", 1_250_000, 0,
       "A 1.2 kg everyday laptop with an 18-hour battery and a bright 2.8K display.",
       "The Air 14 is the laptop to carry everywhere. Its aluminium body weighs 1.2 kg, the fanless design "
       "is silent, and the battery lasts a full working day and the commute home.\n\nThe 14-inch 2.8K panel "
       "covers the full sRGB range at 500 nits, so documents stay crisp outdoors. Two USB-C ports, Wi-Fi 6E "
       "and a 1080p webcam cover the basics without adapters.",
       [("Display", "14-inch 2.8K IPS, 500 nits"), ("Processor", "8-core, 4.2 GHz"), ("Memory", "16 GB"),
        ("Battery", "Up to 18 hours"), ("Weight", "1.2 kg"), ("Ports", "2 x USB-C, 3.5 mm audio"),
        ("Wireless", "Wi-Fi 6E, Bluetooth 5.3"), ("Warranty", "2 years")],
       featured=True, age=12,
       variants=[("256 GB", None, 9), ("512 GB", 1_420_000, 7), ("1 TB", 1_640_000, 3)]),
    _p("Nimbus Pro 16", "Nimbus", "Laptops", "laptop", "graphite", 2_480_000, 6,
       "A 16-inch creator workstation with a 120 Hz mini-LED display and studio-grade speakers.",
       "Built for editing, compiling and rendering away from a desk. The 12-core processor and 32 GB of "
       "memory keep long timelines responsive, and the vapour-chamber cooling stays quiet under load.\n\n"
       "The 16-inch mini-LED panel reaches 1,000 nits with factory calibration, and a full-size SD slot and "
       "HDMI 2.1 mean no dongles on set.",
       [("Display", "16-inch mini-LED, 120 Hz, 1,000 nits"), ("Processor", "12-core, 4.8 GHz"),
        ("Memory", "32 GB"), ("Storage", "1 TB SSD"), ("Battery", "Up to 14 hours"), ("Weight", "2.1 kg"),
        ("Ports", "3 x USB-C, HDMI 2.1, SD card"), ("Warranty", "2 years")],
       compare=2_750_000, featured=True, age=40),
    _p("Nimbus Go 13", "Nimbus", "Laptops", "laptop", "sand", 685_000, 14,
       "A compact 13-inch laptop for study and travel, with all-day battery life.",
       "The Go 13 keeps things simple: a comfortable keyboard, a sharp full-HD screen and a battery that "
       "lasts through lectures. It charges over USB-C, so one charger covers your laptop and phone.",
       [("Display", "13.3-inch Full HD IPS"), ("Processor", "6-core, 3.6 GHz"), ("Memory", "8 GB"),
        ("Storage", "256 GB SSD"), ("Battery", "Up to 12 hours"), ("Weight", "1.3 kg"), ("Warranty", "1 year")],
       age=75),
    _p("Nimbus Flex 15 2-in-1", "Nimbus", "Laptops", "laptop", "midnight", 1_120_000, 4,
       "A 15-inch touchscreen laptop that folds flat into a tablet, with a pen in the box.",
       "A 360-degree hinge turns the Flex 15 from laptop to drawing tablet to presentation stand. The "
       "included pen has 4,096 pressure levels and attaches magnetically.",
       [("Display", "15.6-inch touch, Full HD"), ("Processor", "8-core, 4.0 GHz"), ("Memory", "16 GB"),
        ("Storage", "512 GB SSD"), ("Battery", "Up to 11 hours"), ("Weight", "1.8 kg"), ("Warranty", "2 years")],
       compare=1_290_000, age=95),

    # ---------------- Phones & Tablets ----------------
    _p("Kestrel One", "Kestrel", "Phones & Tablets", "phone", "silver", 780_000, 0,
       "A flagship phone with a 50 MP main camera, a two-day battery and seven years of updates.",
       "The Kestrel One pairs a 6.5-inch 120 Hz OLED display with a camera that handles low light without "
       "smearing detail. A 5,100 mAh battery comfortably lasts two days, and 65 W charging adds a day of "
       "use in fifteen minutes.\n\nIt ships unlocked, with dual-SIM support and seven years of security updates.",
       [("Display", "6.5-inch OLED, 120 Hz"), ("Camera", "50 MP main, 12 MP ultra-wide"),
        ("Battery", "5,100 mAh, 65 W charging"), ("SIM", "Dual SIM (nano + eSIM)"),
        ("Water resistance", "IP68"), ("Updates", "7 years"), ("Warranty", "2 years")],
       featured=True, age=8,
       variants=[("128 GB", None, 12), ("256 GB", 860_000, 10), ("512 GB", 990_000, 4)]),
    _p("Kestrel One Mini", "Kestrel", "Phones & Tablets", "phone", "coral", 590_000, 18,
       "The same camera and software as the One, in a 6.1-inch body that fits one hand.",
       "For people who want a smaller phone without a smaller camera. The One Mini keeps the 50 MP main "
       "sensor and the 120 Hz display, and weighs just 168 g.",
       [("Display", "6.1-inch OLED, 120 Hz"), ("Camera", "50 MP main, 12 MP ultra-wide"),
        ("Storage", "256 GB"), ("Battery", "4,300 mAh"), ("Weight", "168 g"), ("Warranty", "2 years")],
       age=22),
    _p("Kestrel Lite 5G", "Kestrel", "Phones & Tablets", "phone", "forest", 245_000, 31,
       "A dependable 5G phone with a big battery and a clean, ad-free interface.",
       "Everything needed and nothing in the way: a bright 6.6-inch display, a 5,000 mAh battery, expandable "
       "storage and a headphone jack.",
       [("Display", "6.6-inch LCD, 90 Hz"), ("Camera", "48 MP main"), ("Storage", "128 GB, microSD slot"),
        ("Battery", "5,000 mAh"), ("SIM", "Dual SIM"), ("Warranty", "1 year")],
       compare=279_000, age=110),
    _p("Kestrel Slate 11", "Kestrel", "Phones & Tablets", "tablet", "silver", 540_000, 9,
       "An 11-inch tablet with a laminated 120 Hz display and four speakers.",
       "The Slate 11 is thin enough to forget in a bag and fast enough for split-screen work. Add the pen "
       "and keyboard cover and it replaces a notebook for most tasks.",
       [("Display", "11-inch IPS, 120 Hz"), ("Storage", "128 GB"), ("Battery", "Up to 13 hours"),
        ("Audio", "Four speakers"), ("Weight", "480 g"), ("Warranty", "2 years")],
       featured=True, age=30,
       variants=[("Wi-Fi", None, 6), ("Wi-Fi + 5G", 640_000, 3)]),
    _p("Kestrel Slate Pen", "Kestrel", "Phones & Tablets", "tablet", "ice", 68_000, 25,
       "A pressure-sensitive pen for Kestrel Slate tablets that charges magnetically.",
       "Low-latency writing and drawing with tilt support. Snaps to the side of the tablet to pair and charge.",
       [("Pressure levels", "4,096"), ("Charging", "Magnetic, wireless"), ("Compatibility", "Kestrel Slate 11"),
        ("Warranty", "1 year")],
       age=30),

    # ---------------- Audio ----------------
    _p("Auralis Studio ANC Headphones", "Auralis", "Audio", "headphones", "graphite", 265_000, 22,
       "Over-ear noise-cancelling headphones with 40 hours of battery and a neutral, detailed sound.",
       "Eight microphones measure the noise around you and cancel it without the pressure some headphones "
       "leave in your ears. The 40 mm drivers are tuned flat, so music sounds the way it was mixed.\n\n"
       "Memory-foam cushions and a 250 g frame make them comfortable for a full flight.",
       [("Type", "Over-ear, closed back"), ("Noise cancelling", "Adaptive, 8 microphones"),
        ("Battery", "40 hours with ANC"), ("Charging", "USB-C, 10 min for 5 hours"),
        ("Connectivity", "Bluetooth 5.3, multipoint, 3.5 mm"), ("Weight", "250 g"), ("Warranty", "2 years")],
       compare=310_000, featured=True, age=18,
       variants=[("Graphite", None, 14), ("Sand", None, 8)]),
    _p("Auralis Buds Pro", "Auralis", "Audio", "earbuds", "coral", 118_000, 40,
       "True wireless earbuds with active noise cancelling and a pocket-size wireless-charging case.",
       "Six hours per charge and thirty with the case. Three sizes of silicone tips, sweat resistance, and "
       "a transparency mode for hearing traffic when you need to.",
       [("Noise cancelling", "Active, with transparency mode"), ("Battery", "6 hours, 30 with case"),
        ("Charging", "USB-C and wireless"), ("Water resistance", "IPX4"), ("Warranty", "1 year")],
       featured=True, age=26),
    _p("Auralis Buds Go", "Auralis", "Audio", "earbuds", "midnight", 42_500, 55,
       "Lightweight everyday earbuds with clear calls and a 24-hour case.",
       "Simple, reliable earbuds for calls, podcasts and the gym. Touch controls and fast pairing.",
       [("Battery", "5 hours, 24 with case"), ("Charging", "USB-C"), ("Water resistance", "IPX4"),
        ("Warranty", "1 year")],
       age=120),
    _p("Auralis Roam Speaker", "Auralis", "Audio", "speaker", "forest", 89_000, 3,
       "A waterproof portable speaker with 20 hours of battery and a loop for hanging.",
       "Roam is built for outdoors: dustproof, waterproof to one metre and tough enough to drop. Pair two "
       "for stereo.",
       [("Battery", "20 hours"), ("Water resistance", "IP67"), ("Connectivity", "Bluetooth 5.3, stereo pairing"),
        ("Weight", "540 g"), ("Warranty", "1 year")],
       compare=105_000, age=65),
    _p("Auralis Cast USB Microphone", "Auralis", "Audio", "microphone", "silver", 96_000, 12,
       "A plug-and-play USB condenser microphone for podcasts, streaming and calls.",
       "A cardioid capsule rejects room noise, the dial on the front mutes with a tap, and a headphone jack "
       "gives zero-latency monitoring.",
       [("Capsule", "Condenser, cardioid"), ("Sample rate", "24-bit / 96 kHz"), ("Connection", "USB-C"),
        ("Monitoring", "3.5 mm headphone output"), ("Warranty", "2 years")],
       age=50),

    # ---------------- Wearables ----------------
    _p("Orbit Watch 3", "Orbit", "Wearables", "smartwatch", "graphite", 215_000, 16,
       "A smartwatch with a week of battery, built-in GPS and an always-on display.",
       "Orbit Watch 3 tracks heart rate, sleep and more than 100 workouts, and its dual-band GPS locks on "
       "in seconds. Water resistant to 50 metres, with contactless payments on the wrist.",
       [("Display", "1.4-inch AMOLED, always-on"), ("Battery", "Up to 7 days"), ("GPS", "Dual-band"),
        ("Water resistance", "5 ATM"), ("Compatibility", "Android and iOS"), ("Warranty", "2 years")],
       featured=True, age=15,
       variants=[("41 mm", None, 9), ("45 mm", 235_000, 7)]),
    _p("Orbit Band 2", "Orbit", "Wearables", "smartwatch", "coral", 38_000, 60,
       "A slim fitness band with a 14-day battery and continuous heart-rate tracking.",
       "The essentials, done well: steps, sleep, heart rate and notifications, in a band light enough to "
       "sleep in.",
       [("Display", "1.1-inch AMOLED"), ("Battery", "Up to 14 days"), ("Water resistance", "5 ATM"),
        ("Warranty", "1 year")],
       compare=45_000, age=140),

    # ---------------- Gaming ----------------
    _p("Pixelforge Vault Console", "Pixelforge", "Gaming", "console", "graphite", 620_000, 7,
       "A compact 4K console with a 1 TB drive and near-silent cooling.",
       "Vault plays in 4K at up to 120 frames per second and loads most games in seconds from its 1 TB "
       "solid-state drive. One wireless controller is included.",
       [("Resolution", "4K, up to 120 fps"), ("Storage", "1 TB SSD, expandable"),
        ("Ports", "HDMI 2.1, 3 x USB, Ethernet"), ("In the box", "Console, one controller, HDMI cable"),
        ("Warranty", "1 year")],
       featured=True, age=35),
    _p("Pixelforge Apex Controller", "Pixelforge", "Gaming", "controller", "midnight", 74_000, 28,
       "A wireless controller with hall-effect sticks, back paddles and 30 hours of battery.",
       "Hall-effect sensors mean the sticks won't drift. Two remappable back paddles and trigger stops are "
       "built in, and it works with PC, console and phone.",
       [("Sticks", "Hall-effect, anti-drift"), ("Battery", "30 hours, USB-C"),
        ("Connectivity", "2.4 GHz, Bluetooth, wired"), ("Compatibility", "PC, Vault, Android, iOS"),
        ("Warranty", "1 year")],
       age=28,
       variants=[("Midnight", None, 15), ("Arctic", None, 13)]),
    _p("Pixelforge Rift VR Headset", "Pixelforge", "Gaming", "vr_headset", "silver", 485_000, 5,
       "A standalone VR headset with pancake lenses and full-colour passthrough.",
       "No PC or cables needed. Rift tracks your hands and the room with its own cameras, and its "
       "passthrough view lets you see your desk without taking it off.",
       [("Display", "2 x 2,064 x 2,208, 120 Hz"), ("Tracking", "Inside-out, hand tracking"),
        ("Storage", "128 GB"), ("Battery", "2.5 hours"), ("Warranty", "1 year")],
       compare=540_000, age=45),
    _p("Pixelforge Strike Gaming Mouse", "Pixelforge", "Gaming", "mouse", "graphite", 46_000, 2,
       "A 58 g wireless gaming mouse with a 26K sensor and 90-hour battery.",
       "Light enough to flick, with optical switches rated for 100 million clicks.",
       [("Sensor", "26,000 DPI optical"), ("Weight", "58 g"), ("Battery", "90 hours"),
        ("Connection", "2.4 GHz, USB-C"), ("Warranty", "2 years")],
       age=80),

    # ---------------- Monitors ----------------
    _p("Lumen View 27 4K", "Lumen", "Monitors", "monitor", "silver", 395_000, 11,
       "A 27-inch 4K monitor with factory colour calibration and 90 W USB-C charging.",
       "One cable connects, charges and extends your laptop. The IPS panel covers 98% of DCI-P3 and ships "
       "with a calibration report in the box.",
       [("Panel", "27-inch IPS, 3,840 x 2,160"), ("Colour", "98% DCI-P3, Delta E < 2"),
        ("Refresh rate", "60 Hz"), ("Ports", "USB-C 90 W, HDMI, DisplayPort, 2 x USB-A"),
        ("Stand", "Height, tilt, swivel, pivot"), ("Warranty", "3 years")],
       featured=True, age=20),
    _p("Lumen Arc 34 Ultrawide", "Lumen", "Monitors", "monitor", "graphite", 560_000, 4,
       "A curved 34-inch ultrawide with a 144 Hz refresh rate for work and play.",
       "Room for two full windows side by side, and fast enough for games after hours.",
       [("Panel", "34-inch VA, 3,440 x 1,440, 1500R curve"), ("Refresh rate", "144 Hz"),
        ("Ports", "2 x HDMI, DisplayPort, USB hub"), ("Warranty", "3 years")],
       compare=640_000, age=70),
    _p("Lumen Desk 24", "Lumen", "Monitors", "monitor", "ice", 142_000, 23,
       "A 24-inch full-HD monitor with slim bezels and an eye-comfort mode.",
       "A straightforward second screen for home or office, with a flicker-free backlight.",
       [("Panel", "23.8-inch IPS, 1,920 x 1,080"), ("Refresh rate", "75 Hz"), ("Ports", "HDMI, DisplayPort"),
        ("Warranty", "3 years")],
       age=150),

    # ---------------- Accessories ----------------
    _p("Halden K75 Mechanical Keyboard", "Halden", "Accessories", "keyboard", "sand", 98_000, 19,
       "A compact 75% wireless mechanical keyboard with hot-swappable switches.",
       "An aluminium top plate, pre-lubed switches and sound-damping foam give the K75 a soft, quiet "
       "keystroke. Connects to three devices over Bluetooth, or by cable.",
       [("Layout", "75%, 84 keys"), ("Switches", "Hot-swappable, linear"), ("Battery", "Up to 200 hours"),
        ("Connection", "Bluetooth x 3, 2.4 GHz, USB-C"), ("Warranty", "2 years")],
       featured=True, age=10,
       variants=[("Linear switches", None, 10), ("Tactile switches", None, 9)]),
    _p("Halden M2 Wireless Mouse", "Halden", "Accessories", "mouse", "silver", 32_000, 44,
       "A quiet, ergonomic wireless mouse that runs for 18 months on one battery.",
       "Silent clicks, a precise scroll wheel and a shape that suits long days.",
       [("Sensor", "4,000 DPI"), ("Battery", "18 months, 1 x AA"), ("Connection", "Bluetooth, 2.4 GHz"),
        ("Warranty", "2 years")],
       age=130),
    _p("Halden Dash Portable SSD 1TB", "Halden", "Accessories", "ssd", "midnight", 128_000, 30,
       "A pocket-size 1 TB solid-state drive with 1,050 MB/s transfers and drop protection.",
       "Moves a 50 GB project in under a minute. Rubberised shell, hardware encryption, USB-C and USB-A "
       "cables included.",
       [("Capacity", "1 TB"), ("Speed", "Up to 1,050 MB/s"), ("Durability", "3 m drop, IP55"),
        ("Connection", "USB-C 3.2 Gen 2"), ("Warranty", "5 years")],
       compare=149_000, age=55),
    _p("Voltic 65W GaN Charger", "Voltic", "Accessories", "charger", "ice", 29_500, 70,
       "A three-port 65 W charger small enough for a pocket; powers a laptop and two phones.",
       "Gallium-nitride components keep it cool and compact. Folding pins and a 2 m braided cable included.",
       [("Output", "65 W total"), ("Ports", "2 x USB-C, 1 x USB-A"), ("Cable", "2 m USB-C included"),
        ("Warranty", "2 years")],
       age=90),
    _p("Voltic Reserve 20K Power Bank", "Voltic", "Accessories", "powerbank", "graphite", 54_000, 36,
       "A 20,000 mAh power bank that charges a laptop at 45 W and shows its level on a display.",
       "Enough for four phone charges or one laptop top-up. Recharges itself in under three hours.",
       [("Capacity", "20,000 mAh"), ("Output", "45 W USB-C"), ("Ports", "2 x USB-C, 1 x USB-A"),
        ("Weight", "360 g"), ("Warranty", "2 years")],
       compare=62_000, age=100),

    # ---------------- Cameras & Drones ----------------
    _p("Vantage M6 Mirrorless Camera", "Vantage", "Cameras & Drones", "camera", "graphite", 1_380_000, 5,
       "A 33 MP full-frame mirrorless camera with in-body stabilisation and 4K 60 video.",
       "The M6 focuses on eyes, animals and vehicles and holds them, even at 12 frames per second. Five-axis "
       "stabilisation gives sharp hand-held shots at slow shutter speeds.\n\nSold as a body; lenses separately.",
       [("Sensor", "33 MP full-frame"), ("Video", "4K at 60 fps, 10-bit"), ("Stabilisation", "5-axis, 7 stops"),
        ("Burst", "12 fps"), ("Storage", "Dual SD card slots"), ("Warranty", "2 years")],
       featured=True, age=42),
    _p("Vantage Stream 4K Webcam", "Vantage", "Cameras & Drones", "webcam", "silver", 78_000, 21,
       "A 4K webcam with a large sensor, fast autofocus and a physical privacy shutter.",
       "Looks good in a dim room, keeps you in focus when you move, and closes with a click when you're done.",
       [("Resolution", "4K at 30 fps, 1080p at 60 fps"), ("Microphones", "Dual, noise reducing"),
        ("Mount", "Monitor clip and tripod thread"), ("Connection", "USB-C"), ("Warranty", "2 years")],
       age=60),
    _p("Vantage Skylark Drone", "Vantage", "Cameras & Drones", "drone", "ice", 695_000, 6,
       "A 249 g folding drone with a 4K camera on a three-axis gimbal and 34 minutes of flight.",
       "Light enough to fly without registration in most places, steady enough for cinematic footage. "
       "Returns home automatically on low battery.",
       [("Weight", "249 g"), ("Camera", "4K at 60 fps, 3-axis gimbal"), ("Flight time", "34 minutes"),
        ("Range", "10 km"), ("In the box", "Drone, controller, 2 batteries, case"), ("Warranty", "1 year")],
       compare=760_000, age=33),

    # ---------------- Smart Home ----------------
    _p("Hearth Mesh Wi-Fi 6 (2-pack)", "Hearth", "Smart Home", "router", "ice", 168_000, 13,
       "Two mesh routers that cover a four-bedroom home with fast, stable Wi-Fi 6.",
       "Set up from a phone in ten minutes. The pair covers about 350 square metres and hands devices "
       "between units without dropping calls.",
       [("Standard", "Wi-Fi 6, tri-band"), ("Coverage", "Up to 350 m²"), ("Ports", "2 x Gigabit per unit"),
        ("Devices", "150+"), ("Warranty", "2 years")],
       featured=True, age=25),
    _p("Hearth Chime Smart Speaker", "Hearth", "Smart Home", "smart_speaker", "sand", 64_000, 27,
       "A room-filling smart speaker with a microphone-off switch and multi-room audio.",
       "Play music, set timers and control lights by voice. A hardware switch disconnects the microphones.",
       [("Audio", "360-degree, 3-inch woofer"), ("Connectivity", "Wi-Fi, Bluetooth"),
        ("Privacy", "Hardware microphone switch"), ("Warranty", "1 year")],
       compare=72_000, age=85),
    _p("Hearth Chime Mini", "Hearth", "Smart Home", "smart_speaker", "coral", 28_000, 48,
       "A compact smart speaker for bedside tables and kitchens.",
       "The same assistant as the Chime in a smaller body. Works as an alarm clock, intercom and speaker.",
       [("Audio", "1.6-inch driver"), ("Connectivity", "Wi-Fi, Bluetooth"), ("Warranty", "1 year")],
       age=160),
]

COUPONS = [
    {"code": "WELCOME10", "description": "10% off your first order", "kind": "percent", "value": 10,
     "min_subtotal": 0},
    {"code": "SAVE5000", "description": "₦5,000 off orders over ₦100,000", "kind": "fixed", "value": 5000,
     "min_subtotal": 100000},
]

# Review text by star rating, mixed and matched across products.
REVIEW_TEXT = {
    5: ["Exactly as described and arrived a day early. Build quality is excellent.",
        "Been using it daily for a month and it hasn't put a foot wrong.",
        "Worth every naira. Setup took five minutes.",
        "Bought one for myself, then a second for my sister. That says it all.",
        "Better than the one it replaced in every way that matters to me."],
    4: ["Very good overall. Battery life is a little under what's advertised, but still plenty.",
        "Does the job well. Packaging was a bit dented but the product was fine.",
        "Solid and well made. I'd like a longer cable in the box.",
        "Happy with it. Took a few days to get used to, now I wouldn't go back."],
    3: ["It's fine. Works as expected, nothing more, nothing less.",
        "Decent for the price, though the companion app needs work.",
        "Good hardware, average software. Hoping updates improve it."],
    2: ["Arrived late and the box had been opened. The product works, but I expected better."],
}

FIRST_NAMES = ["Ada", "Tunde", "Chioma", "Emeka", "Zainab", "Femi", "Ngozi", "Ibrahim", "Kemi", "Uche",
               "Amaka", "Segun", "Halima", "Chidi", "Bisi", "Musa", "Ifeoma", "Dayo", "Fatima", "Obinna",
               "Yetunde", "Sani", "Nkechi", "Tobi"]
LAST_NAMES = ["Okafor", "Adeyemi", "Bello", "Eze", "Balogun", "Nwosu", "Ibrahim", "Ogunleye", "Chukwu",
              "Lawal", "Okonkwo", "Adebayo"]
ADDRESSES = [
    ("12 Allen Avenue", "Ikeja", "Lagos"), ("4 Admiralty Way", "Lekki", "Lagos"),
    ("27 Awolowo Road", "Ikoyi", "Lagos"), ("9 Aminu Kano Crescent", "Wuse 2", "Federal Capital Territory"),
    ("15 Gimbiya Street", "Garki", "Federal Capital Territory"), ("3 Aba Road", "Port Harcourt", "Rivers"),
    ("21 Ring Road", "Ibadan", "Oyo"), ("8 Ogui Road", "Enugu", "Enugu"), ("5 Zoo Road", "Kano", "Kano"),
    ("11 Airport Road", "Benin City", "Edo"), ("2 Ahmadu Bello Way", "Kaduna", "Kaduna"),
    ("6 Okpara Avenue", "Enugu", "Enugu"), ("14 Abeokuta Expressway", "Abeokuta", "Ogun"),
]
