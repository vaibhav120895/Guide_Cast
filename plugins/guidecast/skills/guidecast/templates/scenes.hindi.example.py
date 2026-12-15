"""GuideCast scene file: the worked example in Hindi.

Same structure as scenes.example.py (read its header for the grammar). What changes for Hindi:
LANG = "hi" switches the fonts to Kohinoor Devanagari, the fixed labels to Hindi, and the
defaults to VOICE = "edge:hi-IN-SwaraNeural", RATE = "+0%", PACE read_wps = 3.0, card_wps = 4.0.
Write Devanagari, keep UI labels and product names exactly as shown on screen, and spell
spoken email addresses the way they should be read (then map them in SPOKEN_TO_WRITTEN).
"""
LANG = "hi"
# "edge:hi-IN-SwaraNeural" (female) or "edge:hi-IN-MadhurNeural" (male) send the approved
# narration to Microsoft; "say:Lekha" is the offline macOS Hindi voice.
VOICE = "edge:hi-IN-SwaraNeural"
RATE = "+0%"
SPOKEN_TO_WRITTEN = {"reporting at acme dot test": "reporting@acme.test", "क्यू थ्री": "Q3"}
BRAND = {}

STEP1 = (1, "नई रिपोर्ट बनाएँ", "चरण 1")
STEP2 = (2, "फ़ॉर्म भरें", "चरण 2")
STEP3 = (3, "असिस्टेंट से पूछें", "चरण 3")
STEP4 = (4, "जाँचें और एक्सपोर्ट करें", "चरण 4")

SCENES = [
    dict(id="title", kind="card", card="title", eyebrow="Acme Reports", title="AI रिपोर्ट बिल्डर",
         subtitle="एक सादे वाक्य से साझा करने लायक PDF तक, एक मिनट से भी कम में",
         vo="Acme Reports में सिर्फ़ अपनी ज़रूरत बताकर क्षेत्रीय बिक्री रिपोर्ट कैसे बनाएँ, यह देखिए।"),
    dict(id="value", kind="card", card="value", eyebrow="यह क्यों ज़रूरी है", headline="आपको तीन चीज़ें मिलती हैं",
         items=[("कोई क्वेरी भाषा नहीं", "रिपोर्ट एक वाक्य में बताइए, बाकी काम असिस्टेंट करता है।"),
                ("लक्ष्य पहले से शामिल", "हर क्षेत्र की तुलना उसके लक्ष्य से अपने आप होती है।"),
                ("एक क्लिक में एक्सपोर्ट", "तैयार रिपोर्ट को सीधे पेज से PDF के रूप में साझा करें।")],
         vo="क्वेरी भाषा की ज़रूरत नहीं, लक्ष्य से तुलना मुफ़्त में मिलती है, और PDF एक्सपोर्ट बस एक क्लिक है।"),
    dict(id="note", kind="card", card="note", eyebrow="शुरू करने से पहले", badge="बीटा", headline="असिस्टेंट अभी बीटा में है",
         body="बनाए गए आँकड़े ग़लत हो सकते हैं। रिपोर्ट साझा करने से पहले चिह्नित क्षेत्रों को अपने स्रोत डेटा से मिला लें।",
         vo="एक बात पहले: असिस्टेंट अभी बीटा में है, इसलिए साझा करने से पहले उसके आँकड़े ज़रूर जाँच लें।"),
    dict(id="s1", kind="clip", src=(6.0, 13.0), step=STEP1,
         vo="Reports पेज से शुरू करें; नई रिपोर्ट का बटन ऊपर दाईं ओर है।",
         bullets=[("साइडबार में 'Reports' खोलें", 6.8), ("'+ New report' पर क्लिक करें", 11.2)],
         spots=[dict(rect=(1685, 15, 1885, 57), t=(10.8, 12.3), label="+ New report")],
         clicks=[((147, 182), 7.0), ((1785, 36), 12.0)]),
    dict(id="s2", kind="clip", src=(13.0, 19.5), step=STEP2,
         vo="छोटा और स्पष्ट नाम रखने से रिपोर्ट बाद में आसानी से मिल जाती है। आम तौर पर All regions चुना जाता है।",
         bullets=[("'Report name' में नाम लिखें", 13.4), ("'Region set' में 'All regions' चुनें", 16.4)],
         zoom=[(13.4, 1000, 300, 1.4)],
         spots=[dict(rect=(1135, 232, 1585, 282), t=(16.2, 17.2), label="Region set")],
         clicks=[((1335, 310), 17.3)]),
    dict(id="s3", kind="clip", src=(19.5, 31.2), step=STEP3,
         vo="अनुरोध वैसे ही लिखें जैसे किसी सहकर्मी से कहते: क्या सारांश चाहिए, और क्या चिह्नित करना है।",
         bullets=[("रिपोर्ट सादी भाषा में बताएँ", 20.2), ("'Generate' पर क्लिक करें", 29.8)],
         zoom=[(19.8, 1100, 420, 1.3), (29.5, 960, 540, 1.0)],
         prompt=("Summarise Q3 sales by region and flag any region below target.", 20.0, 29.0),
         clicks=[((1735, 460), 30.3)]),
    dict(id="s4", kind="clip", src=(31.2, 52.0), step=STEP3, fast=True,
         vo="रिपोर्ट बनने में लगभग एक मिनट लगता है, जब तक डेटा स्रोतों से जानकारी आती है।",
         bullets=[("रिपोर्ट बनने तक प्रतीक्षा करें", 32.0)]),
    dict(id="part2", kind="card", card="section", done="रिपोर्ट तैयार", eyebrow="भाग 2",
         title="जाँचें और साझा करें", subtitle="असिस्टेंट ने जो चिह्नित किया उसे देखें, फिर एक्सपोर्ट करें",
         vo="अब दूसरा भाग: जो नतीजा आया उसे जाँचना, और उसे साझा करना।"),
    dict(id="s5", kind="clip", src=(52.0, 66.0), step=STEP4,
         vo="लक्ष्य से नीचे वाले क्षेत्र लाल रंग में चिह्नित हैं और तालिका के नीचे उनका सारांश है।",
         bullets=[("'BELOW' चिह्नित क्षेत्रों को देखें", 53.5), ("आँकड़े जाँचें; असिस्टेंट बीटा में है", 60.8)],
         zoom=[(53.0, 1100, 740, 1.3)],
         spots=[dict(rect=(425, 880, 1797, 955), t=(60.8, 65.0), label="चिह्नित क्षेत्र")]),
    dict(id="s6", kind="clip", src=(66.0, 76.0), step=STEP4,
         vo="PDF आपके डाउनलोड फ़ोल्डर में आती है और उसमें चिह्न और सारांश पंक्ति बनी रहती है।",
         bullets=[("'Export PDF' पर क्लिक करें", 67.0), ("डाउनलोड फ़ोल्डर में PDF खोजें", 72.0)],
         spots=[dict(rect=(1585, 520, 1810, 565), t=(66.6, 70.5), label="Export PDF")],
         clicks=[((1697, 542), 71.0)]),
    dict(id="recap", kind="card", card="recap", eyebrow="सारांश", headline="क्षेत्रीय रिपोर्ट के चार चरण",
         items=[("चरण 1-2", "बनाएँ और नाम दें", "नई रिपोर्ट, स्पष्ट नाम, सभी क्षेत्र।"),
                ("चरण 3", "सादी भाषा में पूछें", "सारांश और चिह्न बताएँ, फिर Generate।"),
                ("चरण 4", "जाँचें और एक्सपोर्ट करें", "चिह्नित क्षेत्र देखें और PDF एक्सपोर्ट करें।")],
         vo="बस यही पूरा तरीका है: बनाएँ, पूछें, जाँचें, एक्सपोर्ट करें।"),
    dict(id="outro", kind="card", card="outro", headline="रिपोर्ट बिल्डर आज ही आज़माएँ",
         subtitle="बीटा के दौरान हर Acme Reports वर्कस्पेस में उपलब्ध।",
         cta="Acme Reports खोलें", contact="reporting@acme.test",
         vo="इसे आज ही अपने वर्कस्पेस में आज़माएँ, या अधिक जानने के लिए reporting at acme dot test पर संपर्क करें।"),
]
