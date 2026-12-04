from __future__ import annotations

import re
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from app.services.audio.voice_configuration import EARLY_ACCESS_SPOKEN_LANGUAGES
from app.services.voice.language.localization import normalized_consent

_RELATIVE_DAYS: dict[str, tuple[str, str, str]] = {
    "en": ("today", "tomorrow", "the day after tomorrow"),
    "hi": ("आज", "कल", "परसों"),
    "mr": ("आज", "उद्या", "परवा"),
    "bn": ("আজ", "আগামীকাল", "পরশু"),
    "ta": ("இன்று", "நாளை", "நாளை மறுநாள்"),
    "te": ("ఈరోజు", "రేపు", "ఎల్లుండి"),
    "kn": ("ಇಂದು", "ನಾಳೆ", "ನಾಡಿದ್ದು"),
    "gu": ("આજે", "આવતીકાલે", "પરમ દિવસે"),
}

_WEEKDAYS: dict[str, tuple[str, ...]] = {
    "en": ("on Monday", "on Tuesday", "on Wednesday", "on Thursday", "on Friday", "on Saturday", "on Sunday"),
    "hi": ("सोमवार को", "मंगलवार को", "बुधवार को", "गुरुवार को", "शुक्रवार को", "शनिवार को", "रविवार को"),
    "mr": ("सोमवारी", "मंगळवारी", "बुधवारी", "गुरुवारी", "शुक्रवारी", "शनिवारी", "रविवारी"),
    "bn": ("সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"),
    "ta": ("திங்கட்கிழமை", "செவ்வாய்க்கிழமை", "புதன்கிழமை", "வியாழக்கிழமை", "வெள்ளிக்கிழமை", "சனிக்கிழமை", "ஞாயிற்றுக்கிழமை"),
    "te": ("సోమవారం", "మంగళవారం", "బుధవారం", "గురువారం", "శుక్రవారం", "శనివారం", "ఆదివారం"),
    "kn": ("ಸೋಮವಾರ", "ಮಂಗಳವಾರ", "ಬುಧವಾರ", "ಗುರುವಾರ", "ಶುಕ್ರವಾರ", "ಶನಿವಾರ", "ಭಾನುವಾರ"),
    "gu": ("સોમવારે", "મંગળવારે", "બુધવારે", "ગુરુવારે", "શુક્રવારે", "શનિવારે", "રવિવારે"),
}

_TIME_WORDS: dict[str, dict] = {
    "te": {
        "periods": ("ఉదయం", "మధ్యాహ్నం", "సాయంత్రం", "రాత్రి"),
        "full": (
            "ఒంటి గంటకు",
            "రెండు గంటలకు",
            "మూడు గంటలకు",
            "నాలుగు గంటలకు",
            "ఐదు గంటలకు",
            "ఆరు గంటలకు",
            "ఏడు గంటలకు",
            "ఎనిమిది గంటలకు",
            "తొమ్మిది గంటలకు",
            "పది గంటలకు",
            "పదకొండు గంటలకు",
            "పన్నెండు గంటలకు",
        ),
        "half": (
            "ఒంటిన్నరకు",
            "రెండున్నరకు",
            "మూడున్నరకు",
            "నాలుగున్నరకు",
            "ఐదున్నరకు",
            "ఆరున్నరకు",
            "ఏడున్నరకు",
            "ఎనిమిదిన్నరకు",
            "తొమ్మిదిన్నరకు",
            "పదిన్నరకు",
            "పదకొండున్నరకు",
            "పన్నెండున్నరకు",
        ),
    },
    "ta": {
        "periods": ("காலை", "மதியம்", "மாலை", "இரவு"),
        "full": (
            "ஒரு மணிக்கு",
            "இரண்டு மணிக்கு",
            "மூன்று மணிக்கு",
            "நான்கு மணிக்கு",
            "ஐந்து மணிக்கு",
            "ஆறு மணிக்கு",
            "ஏழு மணிக்கு",
            "எட்டு மணிக்கு",
            "ஒன்பது மணிக்கு",
            "பத்து மணிக்கு",
            "பதினொரு மணிக்கு",
            "பன்னிரண்டு மணிக்கு",
        ),
        "half": (
            "ஒன்றரை மணிக்கு",
            "இரண்டரை மணிக்கு",
            "மூன்றரை மணிக்கு",
            "நான்கரை மணிக்கு",
            "ஐந்தரை மணிக்கு",
            "ஆறரை மணிக்கு",
            "ஏழரை மணிக்கு",
            "எட்டரை மணிக்கு",
            "ஒன்பதரை மணிக்கு",
            "பத்தரை மணிக்கு",
            "பதினொன்றரை மணிக்கு",
            "பன்னிரண்டரை மணிக்கு",
        ),
    },
    "kn": {
        "periods": ("ಬೆಳಿಗ್ಗೆ", "ಮಧ್ಯಾಹ್ನ", "ಸಂಜೆ", "ರಾತ್ರಿ"),
        "full": (
            "ಒಂದು ಗಂಟೆಗೆ",
            "ಎರಡು ಗಂಟೆಗೆ",
            "ಮೂರು ಗಂಟೆಗೆ",
            "ನಾಲ್ಕು ಗಂಟೆಗೆ",
            "ಐದು ಗಂಟೆಗೆ",
            "ಆರು ಗಂಟೆಗೆ",
            "ಏಳು ಗಂಟೆಗೆ",
            "ಎಂಟು ಗಂಟೆಗೆ",
            "ಒಂಬತ್ತು ಗಂಟೆಗೆ",
            "ಹತ್ತು ಗಂಟೆಗೆ",
            "ಹನ್ನೊಂದು ಗಂಟೆಗೆ",
            "ಹನ್ನೆರಡು ಗಂಟೆಗೆ",
        ),
        "half": (
            "ಒಂದೂವರೆ ಗಂಟೆಗೆ",
            "ಎರಡೂವರೆ ಗಂಟೆಗೆ",
            "ಮೂರೂವರೆ ಗಂಟೆಗೆ",
            "ನಾಲ್ಕೂವರೆ ಗಂಟೆಗೆ",
            "ಐದೂವರೆ ಗಂಟೆಗೆ",
            "ಆರೂವರೆ ಗಂಟೆಗೆ",
            "ಏಳೂವರೆ ಗಂಟೆಗೆ",
            "ಎಂಟೂವರೆ ಗಂಟೆಗೆ",
            "ಒಂಬತ್ತೂವರೆ ಗಂಟೆಗೆ",
            "ಹತ್ತೂವರೆ ಗಂಟೆಗೆ",
            "ಹನ್ನೊಂದೂವರೆ ಗಂಟೆಗೆ",
            "ಹನ್ನೆರಡೂವರೆ ಗಂಟೆಗೆ",
        ),
    },
    "mr": {
        "periods": ("सकाळी", "दुपारी", "संध्याकाळी", "रात्री"),
        "full": (
            "एक वाजता",
            "दोन वाजता",
            "तीन वाजता",
            "चार वाजता",
            "पाच वाजता",
            "सहा वाजता",
            "सात वाजता",
            "आठ वाजता",
            "नऊ वाजता",
            "दहा वाजता",
            "अकरा वाजता",
            "बारा वाजता",
        ),
        "half": (
            "दीड वाजता",
            "अडीच वाजता",
            "साडेतीन वाजता",
            "साडेचार वाजता",
            "साडेपाच वाजता",
            "साडेसहा वाजता",
            "साडेसात वाजता",
            "साडेआठ वाजता",
            "साडेनऊ वाजता",
            "साडेदहा वाजता",
            "साडेअकरा वाजता",
            "साडेबारा वाजता",
        ),
    },
    "bn": {
        "periods": ("সকাল", "দুপুর", "বিকেল", "রাত"),
        "full": ("একটায়", "দুটোয়", "তিনটেয়", "চারটেয়", "পাঁচটায়", "ছটায়", "সাতটায়", "আটটায়", "নটায়", "দশটায়", "এগারোটায়", "বারোটায়"),
        "half": (
            "দেড়টায়",
            "আড়াইটায়",
            "সাড়ে তিনটেয়",
            "সাড়ে চারটেয়",
            "সাড়ে পাঁচটায়",
            "সাড়ে ছটায়",
            "সাড়ে সাতটায়",
            "সাড়ে আটটায়",
            "সাড়ে নটায়",
            "সাড়ে দশটায়",
            "সাড়ে এগারোটায়",
            "সাড়ে বারোটায়",
        ),
    },
    "gu": {
        "periods": ("સવારે", "બપોરે", "સાંજે", "રાત્રે"),
        "full": (
            "એક વાગ્યે",
            "બે વાગ્યે",
            "ત્રણ વાગ્યે",
            "ચાર વાગ્યે",
            "પાંચ વાગ્યે",
            "છ વાગ્યે",
            "સાત વાગ્યે",
            "આઠ વાગ્યે",
            "નવ વાગ્યે",
            "દસ વાગ્યે",
            "અગિયાર વાગ્યે",
            "બાર વાગ્યે",
        ),
        "half": (
            "દોઢ વાગ્યે",
            "અઢી વાગ્યે",
            "સાડા ત્રણ વાગ્યે",
            "સાડા ચાર વાગ્યે",
            "સાડા પાંચ વાગ્યે",
            "સાડા છ વાગ્યે",
            "સાડા સાત વાગ્યે",
            "સાડા આઠ વાગ્યે",
            "સાડા નવ વાગ્યે",
            "સાડા દસ વાગ્યે",
            "સાડા અગિયાર વાગ્યે",
            "સાડા બાર વાગ્યે",
        ),
    },
}

_T: dict[str, dict[str, str]] = {
    "en": {
        "or": " or ",
        "open_ranges": "For {date}, we have free times {ranges}. What time would suit you?",
        "range": "from {start} to {end}",
        "and": " and ",
        "doc": " with {doctor}",
        "available_ask_name": "{time} {date} is available. Who is this appointment for? Please tell me their first and last name.",
        "alternatives": "Sorry, {req} {date} is not available. I have {times}. Which would you prefer?",
        "open_times": "I have {times} available {date}. Which would you prefer?",
        "readback": "Just to confirm: {name}{doc}, {date} at {time}. Shall I book it?",
        "booked": "Done. {name} is booked{doc} {date} at {time}. Is there anything else I can help with?",
        "booking_failed": "Sorry, I could not book that time. Would you like to try another time?",
        "booking_declined": "No problem, I have not booked it. Would you like a different day or time?",
        "retry": "Sorry, that didn't go through. Let me try once more.",
        "booking_handoff": "I'm sorry, I couldn't save the booking because of a system problem. I've passed your request to the clinic team, and they'll call you back to confirm. Is there anything else I can help with?",
        "ask_patient_name": "Who is this appointment for? Please tell me their first and last name.",
        "existing_appointment": "{name}, you already have an appointment {date} at {time}{more}. Would you like to keep it and book another, or change that one?",
        "more": " and {count} more",
        "keep_existing": "Okay, your appointment {date} at {time} stays as it is. Is there anything else I can help with?",
        "ask_new_time": "Sure. Which day and time would you like instead?",
        "confirm_move": "Sure. Shall I move your appointment {old_date} at {old_time} to {date} at {time}?",
        "moved": "Done. Your appointment is now {date} at {time}. Is there anything else I can help with?",
        "resume_ask_name": "Sure. Who was the appointment for? Please tell me their first and last name.",
    },
    "hi": {
        "or": " या ",
        "open_ranges": "{date} {ranges} समय खाली है। आपको किस समय आना ठीक रहेगा?",
        "range": "{start} से {end} तक",
        "and": " और ",
        "doc": " {doctor} के साथ",
        "available_ask_name": "{date} {time} का समय खाली है। यह अपॉइंटमेंट किसके लिए है? कृपया उनका पहला और आखिरी नाम बताइए।",
        "alternatives": "माफ़ कीजिए, {date} {req} का समय उपलब्ध नहीं है। {times} का समय खाली है। कौन सा समय ठीक रहेगा?",
        "open_times": "{date} {times} का समय खाली है। कौन सा समय ठीक रहेगा?",
        "readback": "{name}, {date} {time}{doc}। क्या मैं यह अपॉइंटमेंट बुक कर दूँ?",
        "booked": "{name}, आपकी अपॉइंटमेंट {date} {time}{doc} बुक हो गई है। क्या मैं और कोई मदद कर सकती हूँ?",
        "booking_failed": "माफ़ कीजिए, यह समय बुक नहीं हो पाया। क्या आप कोई दूसरा समय देखना चाहेंगे?",
        "booking_declined": "ठीक है, मैंने बुक नहीं किया। क्या आप कोई दूसरा दिन या समय देखना चाहेंगे?",
        "retry": "माफ़ कीजिए, यह पूरा नहीं हुआ। मैं एक बार और कोशिश करती हूँ।",
        "booking_handoff": "माफ़ कीजिए, सिस्टम में दिक्कत की वजह से बुकिंग सेव नहीं हो पाई। मैंने आपकी जानकारी क्लिनिक टीम को दे दी है, वे आपको कॉल करके पुष्टि करेंगे। क्या मैं और कोई मदद कर सकती हूँ?",
        "ask_patient_name": "यह अपॉइंटमेंट किसके लिए है? कृपया उनका पहला और आखिरी नाम बताइए।",
        "existing_appointment": "{name}, आपकी {date} {time} की अपॉइंटमेंट पहले से है{more}। क्या आप उसे रखकर एक और बुक करना चाहेंगे, या उसी का समय बदलना चाहेंगे?",
        "more": " और {count} और",
        "keep_existing": "ठीक है, आपकी {date} {time} की अपॉइंटमेंट वैसी ही रहेगी। क्या मैं और कोई मदद कर सकती हूँ?",
        "ask_new_time": "ज़रूर। आप इसकी जगह कौन सा दिन और समय चाहेंगे?",
        "confirm_move": "ज़रूर। क्या मैं आपकी {old_date} {old_time} की अपॉइंटमेंट को {date} {time} पर कर दूँ?",
        "moved": "हो गया। आपकी अपॉइंटमेंट अब {date} {time} की है। क्या मैं और कोई मदद कर सकती हूँ?",
        "resume_ask_name": "ज़रूर। यह अपॉइंटमेंट किसके लिए थी? कृपया पहला और आखिरी नाम बताइए।",
    },
    "mr": {
        "or": " किंवा ",
        "open_ranges": "{date} {ranges} वेळ उपलब्ध आहे. आपल्याला कोणती वेळ सोयीची आहे?",
        "range": "{start} {end}",
        "and": " आणि ",
        "doc": " {doctor} यांच्याकडे",
        "available_ask_name": "{date} {time} अपॉइंटमेंट उपलब्ध आहे. ही अपॉइंटमेंट कोणासाठी आहे? कृपया त्यांचे पहिले नाव आणि आडनाव सांगा.",
        "alternatives": "माफ करा, {date} {req} अपॉइंटमेंट उपलब्ध नाही. {times} उपलब्ध आहे. कोणती वेळ चालेल?",
        "open_times": "{date} {times} अपॉइंटमेंट उपलब्ध आहे. कोणती वेळ चालेल?",
        "readback": "{name}, {date} {time}{doc}. मी ही अपॉइंटमेंट बुक करू का?",
        "booked": "{name}, आपली अपॉइंटमेंट {date} {time}{doc} बुक झाली आहे. आणखी काही मदत हवी आहे का?",
        "booking_failed": "माफ करा, ही वेळ बुक होऊ शकली नाही. दुसरी वेळ पाहू का?",
        "booking_declined": "ठीक आहे, मी बुक केलेले नाही. दुसरा दिवस किंवा वेळ पाहू का?",
        "retry": "माफ करा, हे पूर्ण झाले नाही. मी पुन्हा एकदा प्रयत्न करते.",
        "booking_handoff": "माफ करा, सिस्टममधील अडचणीमुळे बुकिंग जतन होऊ शकले नाही. मी आपली विनंती क्लिनिक टीमला कळवली आहे, ते आपल्याला फोन करून खात्री करतील. आणखी काही मदत हवी आहे का?",
        "ask_patient_name": "ही अपॉइंटमेंट कोणासाठी आहे? कृपया त्यांचे पहिले नाव आणि आडनाव सांगा.",
        "existing_appointment": "{name}, आपली {date} {time} ची अपॉइंटमेंट आधीच आहे{more}. ती ठेवून आणखी एक बुक करायची, की तिची वेळ बदलायची?",
        "more": " आणि आणखी {count}",
        "keep_existing": "ठीक आहे, आपली {date} {time} ची अपॉइंटमेंट तशीच राहील. आणखी काही मदत हवी आहे का?",
        "ask_new_time": "नक्की. त्याऐवजी कोणता दिवस आणि वेळ हवी आहे?",
        "confirm_move": "नक्की. तुमची {old_date} {old_time} ची अपॉइंटमेंट {date} {time} ला करू का?",
        "moved": "झालं. तुमची अपॉइंटमेंट आता {date} {time} ला आहे. आणखी काही मदत हवी आहे का?",
        "resume_ask_name": "नक्की. ही अपॉइंटमेंट कोणासाठी होती? कृपया पहिले नाव आणि आडनाव सांगा.",
    },
    "te": {
        "or": " లేదా ",
        "open_ranges": "{date} {ranges} సమయం ఖాళీగా ఉంది. మీకు ఏ సమయం సరిపోతుంది?",
        "range": "{start} నుండి {end} వరకు",
        "and": " మరియు ",
        "doc": " {doctor} గారి దగ్గర",
        "available_ask_name": "{date} {time} అపాయింట్‌మెంట్ ఖాళీగా ఉంది. ఈ అపాయింట్‌మెంట్ ఎవరి కోసం? దయచేసి వారి మొదటి పేరు మరియు ఇంటి పేరు చెప్పండి.",
        "alternatives": "క్షమించండి, {date} {req} ఖాళీ లేదు. {times} ఖాళీగా ఉంది. మీకు ఏ సమయం సరిపోతుంది?",
        "open_times": "{date} {times} అపాయింట్‌మెంట్ ఖాళీగా ఉంది. మీకు ఏ సమయం సరిపోతుంది?",
        "readback": "{name}, {date} {time}{doc} అపాయింట్‌మెంట్ బుక్ చేయనా?",
        "booked": "{name} గారికి, {date} {time}{doc} అపాయింట్‌మెంట్ బుక్ అయింది. మీకు ఇంకా ఏమైనా సహాయం కావాలా?",
        "booking_failed": "క్షమించండి, ఆ సమయానికి బుక్ చేయలేకపోయాను. వేరే సమయం చూడమంటారా?",
        "booking_declined": "సరే, నేను బుక్ చేయలేదు. వేరే రోజు లేదా సమయం చూడమంటారా?",
        "retry": "క్షమించండి, అది పూర్తి కాలేదు. మరోసారి ప్రయత్నిస్తాను.",
        "booking_handoff": "క్షమించండి, సిస్టమ్ సమస్య వల్ల బుకింగ్ సేవ్ కాలేదు. మీ అభ్యర్థనను క్లినిక్ టీమ్‌కు పంపించాను, వారు మీకు ఫోన్ చేసి నిర్ధారిస్తారు. మీకు ఇంకా ఏమైనా సహాయం కావాలా?",
        "ask_patient_name": "ఈ అపాయింట్‌మెంట్ ఎవరి కోసం? దయచేసి వారి మొదటి పేరు మరియు ఇంటి పేరు చెప్పండి.",
        "existing_appointment": "{name}, మీకు {date} {time}కు ఇప్పటికే అపాయింట్‌మెంట్ ఉంది{more}. దాన్ని ఉంచి ఇంకొకటి బుక్ చేయాలా, లేక దాని సమయం మార్చాలా?",
        "more": " మరియు ఇంకా {count}",
        "keep_existing": "సరే, మీ {date} {time} అపాయింట్‌మెంట్ అలాగే ఉంటుంది. మీకు ఇంకా ఏమైనా సహాయం కావాలా?",
        "ask_new_time": "సరే. దానికి బదులుగా ఏ రోజు, ఏ సమయం కావాలి?",
        "confirm_move": "సరే. మీ {old_date} {old_time} అపాయింట్‌మెంట్‌ను {date} {time}కు మార్చనా?",
        "moved": "అయింది. మీ అపాయింట్‌మెంట్ ఇప్పుడు {date} {time}కు ఉంది. మీకు ఇంకా ఏమైనా సహాయం కావాలా?",
        "resume_ask_name": "సరే. ఆ అపాయింట్‌మెంట్ ఎవరి కోసం? దయచేసి మొదటి పేరు మరియు ఇంటి పేరు చెప్పండి.",
    },
    "ta": {
        "or": " அல்லது ",
        "open_ranges": "{date} {ranges} நேரம் காலியாக உள்ளது. உங்களுக்கு எந்த நேரம் வசதி?",
        "range": "{start} முதல் {end} வரை",
        "and": " மற்றும் ",
        "doc": " {doctor} அவர்களிடம்",
        "available_ask_name": "{date} {time} அப்பாயிண்ட்மென்ட் காலியாக உள்ளது. இந்த அப்பாயிண்ட்மென்ட் யாருக்காக? அவரின் முதல் பெயர் மற்றும் குடும்பப் பெயரைச் சொல்லுங்கள்.",
        "alternatives": "மன்னிக்கவும், {date} {req} நேரம் கிடைக்கவில்லை. {times} நேரம் காலியாக உள்ளது. எந்த நேரம் உங்களுக்கு வசதி?",
        "open_times": "{date} {times} நேரம் காலியாக உள்ளது. எந்த நேரம் உங்களுக்கு வசதி?",
        "readback": "{name}, {date} {time}{doc} அப்பாயிண்ட்மென்ட் பதிவு செய்யட்டுமா?",
        "booked": "{name}, உங்கள் அப்பாயிண்ட்மென்ட் {date} {time}{doc} பதிவு செய்யப்பட்டது. வேறு ஏதாவது உதவி வேண்டுமா?",
        "booking_failed": "மன்னிக்கவும், அந்த நேரத்தைப் பதிவு செய்ய முடியவில்லை. வேறு நேரம் பார்க்கலாமா?",
        "booking_declined": "சரி, நான் பதிவு செய்யவில்லை. வேறு நாள் அல்லது நேரம் பார்க்கலாமா?",
        "retry": "மன்னிக்கவும், அது முடியவில்லை. இன்னொரு முறை முயற்சிக்கிறேன்.",
        "booking_handoff": "மன்னிக்கவும், கணினி பிரச்சனையால் பதிவைச் சேமிக்க முடியவில்லை. உங்கள் கோரிக்கையை கிளினிக் குழுவிடம் தெரிவித்துவிட்டேன், அவர்கள் உங்களை அழைத்து உறுதி செய்வார்கள். வேறு ஏதாவது உதவி வேண்டுமா?",
        "ask_patient_name": "இந்த அப்பாயிண்ட்மென்ட் யாருக்காக? அவரின் முதல் பெயர் மற்றும் குடும்பப் பெயரைச் சொல்லுங்கள்.",
        "existing_appointment": "{name}, உங்களுக்கு {date} {time} அப்பாயிண்ட்மென்ட் ஏற்கனவே உள்ளது{more}. அதை வைத்துக்கொண்டு இன்னொன்று பதிவு செய்யவா, அல்லது அதன் நேரத்தை மாற்றவா?",
        "more": " மேலும் {count}",
        "keep_existing": "சரி, உங்கள் {date} {time} அப்பாயிண்ட்மென்ட் அப்படியே இருக்கும். வேறு ஏதாவது உதவி வேண்டுமா?",
        "ask_new_time": "சரி. அதற்குப் பதிலாக எந்த நாள் மற்றும் நேரம் வேண்டும்?",
        "confirm_move": "சரி. உங்கள் {old_date} {old_time} அப்பாயிண்ட்மென்ட்டை {date} {time}க்கு மாற்றட்டுமா?",
        "moved": "முடிந்தது. உங்கள் அப்பாயிண்ட்மென்ட் இப்போது {date} {time}. வேறு ஏதாவது உதவி வேண்டுமா?",
        "resume_ask_name": "சரி. அந்த அப்பாயிண்ட்மென்ட் யாருக்காக? முதல் பெயர் மற்றும் குடும்பப் பெயரைச் சொல்லுங்கள்.",
    },
    "kn": {
        "or": " ಅಥವಾ ",
        "open_ranges": "{date} {ranges} ಸಮಯ ಲಭ್ಯವಿದೆ. ನಿಮಗೆ ಯಾವ ಸಮಯ ಅನುಕೂಲ?",
        "range": "{start}ಯಿಂದ {end}ಯವರೆಗೆ",
        "and": " ಮತ್ತು ",
        "doc": " {doctor} ಅವರೊಂದಿಗೆ",
        "available_ask_name": "{date} {time} ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಲಭ್ಯವಿದೆ. ಈ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಯಾರಿಗಾಗಿ? ದಯವಿಟ್ಟು ಅವರ ಮೊದಲ ಹೆಸರು ಮತ್ತು ಕೊನೆಯ ಹೆಸರು ತಿಳಿಸಿ.",
        "alternatives": "ಕ್ಷಮಿಸಿ, {date} {req} ಸಮಯ ಲಭ್ಯವಿಲ್ಲ. {times} ಲಭ್ಯವಿದೆ. ಯಾವ ಸಮಯ ನಿಮಗೆ ಸರಿಹೊಂದುತ್ತದೆ?",
        "open_times": "{date} {times} ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಲಭ್ಯವಿದೆ. ಯಾವ ಸಮಯ ನಿಮಗೆ ಸರಿಹೊಂದುತ್ತದೆ?",
        "readback": "{name}, {date} {time}{doc} ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಬುಕ್ ಮಾಡಲೇ?",
        "booked": "{name}, ನಿಮ್ಮ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ {date} {time}{doc} ಬುಕ್ ಆಗಿದೆ. ಇನ್ನೇನಾದರೂ ಸಹಾಯ ಬೇಕೇ?",
        "booking_failed": "ಕ್ಷಮಿಸಿ, ಆ ಸಮಯವನ್ನು ಬುಕ್ ಮಾಡಲು ಆಗಲಿಲ್ಲ. ಬೇರೆ ಸಮಯ ನೋಡೋಣವೇ?",
        "booking_declined": "ಸರಿ, ನಾನು ಬುಕ್ ಮಾಡಿಲ್ಲ. ಬೇರೆ ದಿನ ಅಥವಾ ಸಮಯ ನೋಡೋಣವೇ?",
        "retry": "ಕ್ಷಮಿಸಿ, ಅದು ಆಗಲಿಲ್ಲ. ಇನ್ನೊಮ್ಮೆ ಪ್ರಯತ್ನಿಸುತ್ತೇನೆ.",
        "booking_handoff": "ಕ್ಷಮಿಸಿ, ಸಿಸ್ಟಮ್ ಸಮಸ್ಯೆಯಿಂದ ಬುಕಿಂಗ್ ಉಳಿಸಲು ಆಗಲಿಲ್ಲ. ನಿಮ್ಮ ವಿನಂತಿಯನ್ನು ಕ್ಲಿನಿಕ್ ತಂಡಕ್ಕೆ ತಿಳಿಸಿದ್ದೇನೆ, ಅವರು ನಿಮಗೆ ಕರೆ ಮಾಡಿ ಖಚಿತಪಡಿಸುತ್ತಾರೆ. ಇನ್ನೇನಾದರೂ ಸಹಾಯ ಬೇಕೇ?",
        "ask_patient_name": "ಈ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಯಾರಿಗಾಗಿ? ದಯವಿಟ್ಟು ಅವರ ಮೊದಲ ಹೆಸರು ಮತ್ತು ಕೊನೆಯ ಹೆಸರು ತಿಳಿಸಿ.",
        "existing_appointment": "{name}, ನಿಮಗೆ {date} {time}ಕ್ಕೆ ಈಗಾಗಲೇ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಇದೆ{more}. ಅದನ್ನು ಇಟ್ಟುಕೊಂಡು ಇನ್ನೊಂದು ಬುಕ್ ಮಾಡಲೇ, ಅಥವಾ ಅದರ ಸಮಯ ಬದಲಿಸಲೇ?",
        "more": " ಮತ್ತು ಇನ್ನೂ {count}",
        "keep_existing": "ಸರಿ, ನಿಮ್ಮ {date} {time}ರ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಹಾಗೆಯೇ ಇರುತ್ತದೆ. ಇನ್ನೇನಾದರೂ ಸಹಾಯ ಬೇಕೇ?",
        "ask_new_time": "ಸರಿ. ಅದರ ಬದಲು ಯಾವ ದಿನ ಮತ್ತು ಸಮಯ ಬೇಕು?",
        "confirm_move": "ಸರಿ. ನಿಮ್ಮ {old_date} {old_time} ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಅನ್ನು {date} {time}ಕ್ಕೆ ಬದಲಿಸಲೇ?",
        "moved": "ಆಯಿತು. ನಿಮ್ಮ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಈಗ {date} {time}ಕ್ಕೆ ಇದೆ. ಇನ್ನೇನಾದರೂ ಸಹಾಯ ಬೇಕೇ?",
        "resume_ask_name": "ಸರಿ. ಆ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಯಾರಿಗಾಗಿ ಇತ್ತು? ದಯವಿಟ್ಟು ಮೊದಲ ಹೆಸರು ಮತ್ತು ಕೊನೆಯ ಹೆಸರು ತಿಳಿಸಿ.",
    },
    "bn": {
        "or": " অথবা ",
        "open_ranges": "{date} {ranges} সময় খালি আছে। আপনার কোন সময় সুবিধা হবে?",
        "range": "{start} থেকে {end} পর্যন্ত",
        "and": " এবং ",
        "doc": " {doctor}-এর সঙ্গে",
        "available_ask_name": "{date} {time} অ্যাপয়েন্টমেন্ট খালি আছে। অ্যাপয়েন্টমেন্টটি কার জন্য? অনুগ্রহ করে তাঁর নাম ও পদবি বলুন।",
        "alternatives": "দুঃখিত, {date} {req} সময়টি খালি নেই। {times} খালি আছে। কোন সময়টি আপনার সুবিধা হবে?",
        "open_times": "{date} {times} অ্যাপয়েন্টমেন্ট খালি আছে। কোন সময়টি আপনার সুবিধা হবে?",
        "readback": "{name}, {date} {time}{doc}। অ্যাপয়েন্টমেন্টটি বুক করব?",
        "booked": "{name}, আপনার অ্যাপয়েন্টমেন্ট {date} {time}{doc} বুক হয়ে গেছে। আর কিছু সাহায্য লাগবে?",
        "booking_failed": "দুঃখিত, ওই সময়ে বুক করা গেল না। অন্য কোনো সময় দেখব?",
        "booking_declined": "ঠিক আছে, আমি বুক করিনি। অন্য দিন বা সময় দেখব?",
        "retry": "দুঃখিত, এটা হয়নি। আমি আরেকবার চেষ্টা করছি।",
        "booking_handoff": "দুঃখিত, সিস্টেমের সমস্যার কারণে বুকিং সেভ করা যায়নি। আপনার অনুরোধটি ক্লিনিক টিমকে জানিয়ে দিয়েছি, তারা আপনাকে ফোন করে নিশ্চিত করবেন। আর কিছু সাহায্য লাগবে?",
        "ask_patient_name": "অ্যাপয়েন্টমেন্টটি কার জন্য? অনুগ্রহ করে তাঁর নাম ও পদবি বলুন।",
        "existing_appointment": "{name}, আপনার {date} {time}-এ একটি অ্যাপয়েন্টমেন্ট আগে থেকেই আছে{more}। সেটি রেখে আরেকটি বুক করবেন, নাকি সেটির সময় বদলাবেন?",
        "more": " এবং আরও {count}টি",
        "keep_existing": "ঠিক আছে, আপনার {date} {time}-এর অ্যাপয়েন্টমেন্ট যেমন আছে তেমনই থাকবে। আর কিছু সাহায্য লাগবে?",
        "ask_new_time": "অবশ্যই। তার বদলে কোন দিন ও সময় চান?",
        "confirm_move": "অবশ্যই। আপনার {old_date} {old_time}-এর অ্যাপয়েন্টমেন্টটি {date} {time}-এ সরিয়ে দেব?",
        "moved": "হয়ে গেছে। আপনার অ্যাপয়েন্টমেন্ট এখন {date} {time}-এ। আর কিছু সাহায্য লাগবে?",
        "resume_ask_name": "অবশ্যই। অ্যাপয়েন্টমেন্টটি কার জন্য ছিল? অনুগ্রহ করে নাম ও পদবি বলুন।",
    },
    "gu": {
        "or": " અથવા ",
        "open_ranges": "{date} {ranges} સમય ઉપલબ્ધ છે. તમને કયો સમય અનુકૂળ રહેશે?",
        "range": "{start} {end}",
        "and": " અને ",
        "doc": " {doctor} સાથે",
        "available_ask_name": "{date} {time} અપોઇન્ટમેન્ટ ઉપલબ્ધ છે. આ અપોઇન્ટમેન્ટ કોના માટે છે? કૃપા કરીને તેમનું નામ અને અટક જણાવો.",
        "alternatives": "માફ કરશો, {date} {req} સમય ઉપલબ્ધ નથી. {times} ઉપલબ્ધ છે. કયો સમય તમને અનુકૂળ રહેશે?",
        "open_times": "{date} {times} અપોઇન્ટમેન્ટ ઉપલબ્ધ છે. કયો સમય તમને અનુકૂળ રહેશે?",
        "readback": "{name}, {date} {time}{doc}. શું હું અપોઇન્ટમેન્ટ બુક કરું?",
        "booked": "{name}, તમારી અપોઇન્ટમેન્ટ {date} {time}{doc} બુક થઈ ગઈ છે. બીજી કોઈ મદદ જોઈએ છે?",
        "booking_failed": "માફ કરશો, એ સમય બુક થઈ શક્યો નહીં. બીજો સમય જોઈએ?",
        "booking_declined": "ઠીક છે, મેં બુક કર્યું નથી. બીજો દિવસ કે સમય જોઈએ?",
        "retry": "માફ કરશો, એ પૂરું ન થયું. હું ફરી એક વાર પ્રયત્ન કરું છું.",
        "booking_handoff": "માફ કરશો, સિસ્ટમની સમસ્યાને કારણે બુકિંગ સેવ ન થઈ શક્યું. મેં તમારી વિનંતી ક્લિનિક ટીમને આપી દીધી છે, તેઓ તમને ફોન કરીને પુષ્ટિ કરશે. બીજી કોઈ મદદ જોઈએ છે?",
        "ask_patient_name": "આ અપોઇન્ટમેન્ટ કોના માટે છે? કૃપા કરીને તેમનું નામ અને અટક જણાવો.",
        "existing_appointment": "{name}, તમારી {date} {time} વાગ્યાની અપોઇન્ટમેન્ટ પહેલેથી છે{more}. તેને રાખીને બીજી બુક કરું, કે તેનો સમય બદલું?",
        "more": " અને બીજી {count}",
        "keep_existing": "ઠીક છે, તમારી {date} {time} વાગ્યાની અપોઇન્ટમેન્ટ એમ જ રહેશે. બીજી કોઈ મદદ જોઈએ છે?",
        "ask_new_time": "ચોક્કસ. તેના બદલે કયો દિવસ અને સમય જોઈએ?",
        "confirm_move": "ચોક્કસ. તમારી {old_date} {old_time} ની અપોઇન્ટમેન્ટ {date} {time} પર ખસેડું?",
        "moved": "થઈ ગયું. તમારી અપોઇન્ટમેન્ટ હવે {date} {time} એ છે. બીજી કોઈ મદદ જોઈએ છે?",
        "resume_ask_name": "ચોક્કસ. આ અપોઇન્ટમેન્ટ કોના માટે હતી? કૃપા કરીને નામ અને અટક જણાવો.",
    },
}

_CONFIRMATION_VOCAB: dict[str, dict[str, tuple[str, ...]]] = {
    "en": {
        "yes": (
            "yes",
            "yeah",
            "yea",
            "yep",
            "yup",
            "ya",
            "yah",
            "ok",
            "okay",
            "okk",
            "sure",
            "fine",
            "correct",
            "right",
            "confirm",
            "confirmed",
            "done",
            "perfect",
            "absolutely",
            "definitely",
            "alright",
            "great",
            "good",
            "course",
            "certainly",
        ),
        "no": ("no", "nope", "nah", "not", "don", "dont", "cancel", "never", "negative", "stop"),
        "action": ("book", "proceed", "ahead"),
        "neutral": (
            "please",
            "plz",
            "pls",
            "thanks",
            "thank",
            "you",
            "it",
            "that",
            "s",
            "t",
            "now",
            "go",
            "sir",
            "madam",
            "maam",
            "appointment",
            "booking",
            "sounds",
            "works",
            "of",
            "the",
            "for",
            "me",
            "just",
            "all",
            "yes",
            "is",
            "thats",
            "that's",
            "really",
            "very",
            "much",
        ),
    },
    "hi": {
        "yes": (
            "हाँ",
            "हां",
            "हा",
            "हाँजी",
            "हांजी",
            "ठीक",
            "सही",
            "बिल्कुल",
            "बिलकुल",
            "ज़रूर",
            "जरूर",
            "अच्छा",
            "चलेगा",
            "ओके",
            "हम्म",
            "haan",
            "han",
            "haa",
            "ha",
            "haanji",
            "hanji",
            "theek",
            "thik",
            "sahi",
            "bilkul",
            "zaroor",
            "jaroor",
            "accha",
            "achha",
            "chalega",
        ),
        "no": ("नहीं", "नही", "मत", "रहने", "कैंसल", "nahi", "nahin", "mat", "rehne", "rahne"),
        "action": (
            "करो",
            "करिए",
            "करें",
            "कीजिए",
            "कीजिये",
            "दीजिए",
            "दीजिये",
            "दो",
            "दें",
            "करवा",
            "karo",
            "kariye",
            "karein",
            "kijiye",
            "dijiye",
            "kardo",
            "do",
        ),
        "neutral": (
            "है",
            "कर",
            "बुक",
            "कृपया",
            "धन्यवाद",
            "शुक्रिया",
            "प्लीज़",
            "प्लीज",
            "अपॉइंटमेंट",
            "बस",
            "भैया",
            "मैडम",
            "सर",
            "hai",
            "kar",
            "de",
            "book",
            "please",
            "dhanyavad",
            "shukriya",
            "bas",
        ),
    },
    "mr": {
        "yes": (
            "हो",
            "होय",
            "हं",
            "ठीक",
            "चालेल",
            "नक्की",
            "बरोबर",
            "बरं",
            "ओके",
            "ho",
            "hoy",
            "chalel",
            "nakki",
            "barobar",
            "bara",
        ),
        "no": ("नको", "नाही", "नका", "nako", "nahi", "naka"),
        "action": ("करा", "टाका", "द्या", "kara", "taka", "dya"),
        "neutral": ("आहे", "कर", "करू", "करून", "बुक", "कृपया", "धन्यवाद", "अपॉइंटमेंट", "ना", "aahe", "ahe", "karun", "book"),
    },
    "bn": {
        "yes": (
            "হ্যাঁ",
            "হ্যা",
            "হাঁ",
            "হুম",
            "ঠিক",
            "আচ্ছা",
            "অবশ্যই",
            "নিশ্চয়ই",
            "নিশ্চয়",
            "ওকে",
            "চলবে",
            "hyan",
            "ha",
            "thik",
            "accha",
            "obosshoi",
            "cholbe",
        ),
        "no": ("নয়", "নাহ", "নেই", "na", "noy", "nei"),
        "action": ("করুন", "দিন", "করে", "korun", "din"),
        "neutral": (
            "আছে",
            "বুক",
            "প্লিজ",
            "ধন্যবাদ",
            "দিয়ে",
            "দাও",
            "অ্যাপয়েন্টমেন্ট",
            "দাদা",
            "স্যার",
            "করবেন",
            "দরকার",
            "লাগবে",
            "ache",
            "book",
            "dhonnobad",
        ),
    },
    "ta": {
        "yes": (
            "ஆம்",
            "ஆமா",
            "ஆமாம்",
            "ஆமாங்க",
            "சரி",
            "சரிங்க",
            "ஓகே",
            "கண்டிப்பா",
            "கண்டிப்பாக",
            "நிச்சயமாக",
            "ம்ம்",
            "aama",
            "aamaa",
            "aamam",
            "aamanga",
            "sari",
            "saringa",
            "kandippa",
        ),
        "no": ("இல்லை", "இல்ல", "வேண்டாம்", "வேணாம்", "வேண்டா", "illai", "illa", "vendam", "vendaam", "venam"),
        "action": (
            "பண்ணுங்க",
            "பண்ணுங்கள்",
            "செய்யுங்கள்",
            "செய்ங்க",
            "செஞ்சிடுங்க",
            "போடுங்க",
            "பண்ணிடுங்க",
            "pannunga",
            "seiyungal",
            "podunga",
            "pannidunga",
        ),
        "neutral": (
            "புக்",
            "பதிவு",
            "ப்ளீஸ்",
            "நன்றி",
            "பண்ண",
            "செய்ய",
            "சார்",
            "மேடம்",
            "அப்பாயிண்ட்மென்ட்",
            "book",
            "nandri",
            "panna",
        ),
    },
    "te": {
        "yes": (
            "అవును",
            "అవునండి",
            "అవునవును",
            "సరే",
            "సరేనండి",
            "సరి",
            "ఓకే",
            "హా",
            "ఆ",
            "అలాగే",
            "అలాగేనండి",
            "తప్పకుండా",
            "ఖచ్చితంగా",
            "కానివ్వండి",
            "హ్మ్",
            "avunu",
            "avnu",
            "sare",
            "sarey",
            "sari",
            "haa",
            "alage",
            "tappakunda",
        ),
        "no": (
            "లేదు",
            "వద్దు",
            "వద్దండి",
            "వొద్దు",
            "ఒద్దు",
            "కాదు",
            "చేయవద్దు",
            "చేయద్దు",
            "చేయొద్దు",
            "చేయకండి",
            "క్యాన్సిల్",
            "ledu",
            "vaddu",
            "kaadu",
            "kadu",
        ),
        "action": ("చేయండి", "చేసేయండి", "చెయ్యండి", "చేసెయ్యండి", "చెయ్యి", "చేయి", "కన్ఫర్మ్", "cheyandi", "cheseyandi", "cheyyandi"),
        "neutral": ("బుక్", "అండి", "ప్లీజ్", "థాంక్యూ", "ధన్యవాదాలు", "అపాయింట్‌మెంట్", "సార్", "మేడం", "book", "andi", "please"),
    },
    "kn": {
        "yes": (
            "ಹೌದು",
            "ಹೂಂ",
            "ಹೂ",
            "ಸರಿ",
            "ಆಯ್ತು",
            "ಓಕೆ",
            "ಖಂಡಿತ",
            "ಆಗಲಿ",
            "houdu",
            "haudu",
            "hoon",
            "sari",
            "aytu",
            "aaytu",
            "aagli",
            "khandita",
        ),
        "no": ("ಇಲ್ಲ", "ಬೇಡ", "ಬೇಡಿ", "ಬೇಡಾ", "ಮಾಡಬೇಡಿ", "ಕ್ಯಾನ್ಸಲ್", "illa", "beda", "bedi"),
        "action": ("ಮಾಡಿ", "ಮಾಡಿಬಿಡಿ", "ಮಾಡ್ಬಿಡಿ", "ಕನ್ಫರ್ಮ್", "maadi", "madi", "maadbidi"),
        "neutral": ("ಬುಕ್", "ದಯವಿಟ್ಟು", "ಧನ್ಯವಾದ", "ಧನ್ಯವಾದಗಳು", "ಸರ್", "ಮೇಡಂ", "ಹಾಗೆ", "ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್", "book", "dhanyavada"),
    },
    "gu": {
        "yes": (
            "હા",
            "હાં",
            "હાજી",
            "બરાબર",
            "ચોક્કસ",
            "ઠીક",
            "ઓકે",
            "ચાલશે",
            "સારું",
            "haa",
            "haji",
            "barabar",
            "chokkas",
            "chalse",
            "saru",
        ),
        "no": ("નહીં", "નથી", "ન", "રહેવા", "nahi", "nathi", "rehva"),
        "action": ("કરો", "આપો", "કરજો", "દો", "karo", "aapo"),
        "neutral": ("છે", "બુક", "કરી", "કૃપા", "કરીને", "આભાર", "જી", "ભાઈ", "સાહેબ", "અપોઇન્ટમેન્ટ", "che", "book", "kari"),
    },
}

_SOFT_NEGATIONS = frozenset({"ना", "না", "ના"})
_WEAK_YES = frozenset({"जी", "ji", "જી"})
_SOFTENABLE = frozenset(
    {
        "करो",
        "कर",
        "दो",
        "दीजिए",
        "दीजिये",
        "कीजिए",
        "कीजिये",
        "करिए",
        "करा",
        "द्या",
        "टाका",
        "করুন",
        "দিন",
        "দাও",
        "કરો",
        "આપો",
        "દો",
    }
)


def _vocab(kind: str) -> frozenset[str]:
    return frozenset(w for entry in _CONFIRMATION_VOCAB.values() for w in entry[kind])


_YES_WORDS = _vocab("yes")
_NO_WORDS = _vocab("no") - _YES_WORDS
_ACTION_WORDS = _vocab("action") - _NO_WORDS
_NEUTRAL_WORDS = _vocab("neutral") - _YES_WORDS - _NO_WORDS - _ACTION_WORDS
_MAX_CONFIRMATION_WORDS = 8
_GENERIC_DOCTOR_NAMES = {"", "doctor", "the doctor", "dr", "dr.", "any", "any doctor"}
_MAX_OFFERS = 2


def confirmation_intent(text: str | None) -> bool | None:
    words = normalized_consent(text or "").split()
    if not words or len(words) > _MAX_CONFIRMATION_WORDS:
        return None
    has_yes = has_no = has_weak = False
    for index, word in enumerate(words):
        if word in _SOFT_NEGATIONS:
            if index > 0 and words[index - 1] in _SOFTENABLE:
                continue
            has_no = True
        elif word in _WEAK_YES:
            has_weak = True
        elif word in _ACTION_WORDS:
            if has_no:
                continue
            has_yes = True
        elif word in _YES_WORDS:
            has_yes = True
        elif word in _NO_WORDS:
            has_no = True
        elif word not in _NEUTRAL_WORDS:
            return None
    if has_yes and has_no:
        return None
    if has_no:
        return False
    if has_yes or has_weak:
        return True
    return None


def parse_clock(value: str | None) -> time | None:
    cleaned = re.sub(r"\s+", " ", str(value or "").strip().upper().replace(".", ""))
    if not cleaned:
        return None
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            return datetime.strptime(cleaned, fmt).time()
        except ValueError:
            pass
    return None


def _clinic_today(tz_name: str | None) -> date | None:
    try:
        return datetime.now(ZoneInfo(tz_name)).date() if tz_name else None
    except (ValueError, KeyError):
        return None


def spoken_date(value: str | None, language: str, tz_name: str | None = None) -> str | None:
    if language not in _RELATIVE_DAYS:
        return None
    try:
        target = date.fromisoformat(str(value or "").strip())
    except ValueError:
        return None
    today = _clinic_today(tz_name)
    if today is None:
        return _WEEKDAYS[language][target.weekday()]
    diff = (target - today).days
    if 0 <= diff <= 2:
        return _RELATIVE_DAYS[language][diff]
    if 3 <= diff <= 6:
        return _WEEKDAYS[language][target.weekday()]
    return None


def _english_clock(t: time) -> str:
    h12 = t.hour % 12 or 12
    suffix = "AM" if t.hour < 12 else "PM"
    return f"{h12} {suffix}" if t.minute == 0 else f"{h12}:{t.minute:02d} {suffix}"


def spoken_time(value: str | time | None, language: str) -> str | None:
    t = value if isinstance(value, time) else parse_clock(value)
    if t is None or language not in _T:
        return None
    if language not in EARLY_ACCESS_SPOKEN_LANGUAGES:
        return _english_clock(t)
    words = _TIME_WORDS.get(language)
    if words is None or t.minute not in (0, 30):
        return None
    if 4 <= t.hour < 12:
        period = words["periods"][0]
    elif 12 <= t.hour < 16:
        period = words["periods"][1]
    elif 16 <= t.hour < 20:
        period = words["periods"][2]
    else:
        period = words["periods"][3]
    h12 = t.hour % 12 or 12
    clock = words["full" if t.minute == 0 else "half"][h12 - 1]
    return f"{period} {clock}"


def _doctor_fragment(language: str, doctor: str | None) -> str:
    name = str(doctor or "").strip()
    if name.lower() in _GENERIC_DOCTOR_NAMES:
        return ""
    return _T[language]["doc"].format(doctor=name)


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _slot_clock(slot: dict) -> time | None:
    return parse_clock(slot.get("time") or slot.get("start_time"))


_DAY_PART_WINDOWS = {
    "morning": (0, 12 * 60),
    "afternoon": (12 * 60, 17 * 60),
    "evening": (17 * 60, 24 * 60),
    "night": (17 * 60, 24 * 60),
}


def nearest_slots(slots: list[dict], requested: str | None, limit: int) -> list[dict]:
    req_t = parse_clock(requested)
    if req_t is None:
        req_lower = str(requested or "").strip().lower()
        for label, (start_m, end_m) in _DAY_PART_WINDOWS.items():
            if label in req_lower:
                windowed = [s for s in slots if _slot_clock(s) and start_m <= _minutes(_slot_clock(s)) < end_m]
                if windowed:
                    return windowed[:limit]
                break
        return slots[:limit]
    timed = [s for s in slots if _slot_clock(s)]
    ranked = sorted(timed, key=lambda s: abs(_minutes(_slot_clock(s)) - _minutes(req_t)))
    return sorted(ranked[:limit], key=lambda s: _minutes(_slot_clock(s)))


def select_offers(slots: list[dict], requested: str | None) -> tuple[list[dict], bool | None]:
    usable = [s for s in slots if s.get("available", True) and _slot_clock(s)]
    req_t = parse_clock(requested)
    if req_t is None:
        req_lower = str(requested or "").strip().lower()
        for label, (start_m, end_m) in _DAY_PART_WINDOWS.items():
            if label in req_lower:
                windowed = [s for s in usable if start_m <= _minutes(_slot_clock(s)) < end_m]
                if windowed:
                    return windowed[:_MAX_OFFERS], None
                break
        return usable[:_MAX_OFFERS], None
    for slot in usable:
        if _slot_clock(slot) == req_t:
            return [slot], True
    ranked = sorted(usable, key=lambda s: abs(_minutes(_slot_clock(s)) - _minutes(req_t)))
    return sorted(ranked[:_MAX_OFFERS], key=lambda s: _minutes(_slot_clock(s))), False


def free_ranges(slots: list[dict]) -> list[dict]:
    groups: dict[str, list[time]] = {}
    for slot in slots:
        clock = _slot_clock(slot)
        if clock is None:
            continue
        groups.setdefault(str(slot.get("session") or ("morning" if clock.hour < 14 else "evening")), []).append(clock)
    ranges = []
    for name, clocks in groups.items():
        ordered = sorted(clocks)
        ranges.append({"session": name, "start": _english_clock(ordered[0]), "end": _english_clock(ordered[-1])})
    return sorted(ranges, key=lambda r: _minutes(parse_clock(r["start"])))


_RANGE_ENDINGS: dict[str, tuple[str, str, str]] = {
    "te": ("కు", "", ""),
    "ta": ("க்கு", "", ""),
    "kn": ("ಗೆ", "", ""),
    "mr": ("वाजता", "वाजल्यापासून", "वाजेपर्यंत"),
    "bn": ("য়", "", ""),
    "gu": ("વાગ્યે", "વાગ્યાથી", "વાગ્યા સુધી"),
}


def _range_end_form(value: str, language: str, is_start: bool) -> str:
    rule = _RANGE_ENDINGS.get(language)
    if rule is None or not value.endswith(rule[0]):
        return value
    return value[: -len(rule[0])] + (rule[1] if is_start else rule[2])


def _ranges_for_request(ranges: list[dict], requested: str | None) -> list[dict]:
    req_lower = str(requested or "").strip().lower()
    if not req_lower:
        return ranges
    for label, (start_m, end_m) in _DAY_PART_WINDOWS.items():
        if label in req_lower:
            picked = []
            for item in ranges:
                start, end = parse_clock(item.get("start")), parse_clock(item.get("end"))
                if start is None or end is None:
                    continue
                if _minutes(start) < end_m and _minutes(end) >= start_m:
                    picked.append(item)
            return picked
    return []


def spoken_ranges(ranges: list[dict], language: str) -> str | None:
    tpl = _T.get(language)
    if tpl is None or not ranges:
        return None
    parts = []
    for item in ranges:
        start = spoken_time(item.get("start"), language)
        end = spoken_time(item.get("end"), language)
        if start is None or end is None:
            return None
        if start == end:
            parts.append(start)
            continue
        parts.append(
            tpl["range"].format(start=_range_end_form(start, language, True), end=_range_end_form(end, language, False))
        )
    return tpl["and"].join(parts)


def slot_reply(search: dict, language: str, tz_name: str | None = None, caller_name: str | None = None) -> str | None:
    tpl = _T.get(language)
    if tpl is None or not isinstance(search, dict) or not search.get("available"):
        return None
    offers = search.get("voice_offers") or []
    if not offers:
        return None
    date_phrase = spoken_date(search.get("target_date"), language, tz_name)
    spoken = [spoken_time(o.get("time") or o.get("start_time"), language) for o in offers]
    if date_phrase is None or any(s is None for s in spoken):
        return None
    requested_available = search.get("requested_time_available")
    if requested_available is True:
        if caller_name:
            return None
        return tpl["available_ask_name"].format(date=date_phrase, time=spoken[0])
    if requested_available is None:
        ranges = spoken_ranges(
            _ranges_for_request(search.get("free_ranges") or [], search.get("requested_time")), language
        )
        if ranges:
            return tpl["open_ranges"].format(date=date_phrase, ranges=ranges)
    times = tpl["or"].join(spoken)
    if requested_available is False:
        req = spoken_time(search.get("requested_time"), language)
        if req is None:
            return None
        return tpl["alternatives"].format(date=date_phrase, req=req, times=times)
    return tpl["open_times"].format(date=date_phrase, times=times)


def _booking_fields(details: dict, language: str, tz_name: str | None) -> dict | None:
    name = (
        " ".join(str(details.get(k) or "").strip() for k in ("first_name", "last_name")).strip()
        or str(details.get("patient_name") or "").strip()
    )
    date_phrase = spoken_date(details.get("slot_date") or details.get("date"), language, tz_name)
    time_phrase = spoken_time(details.get("slot_time") or details.get("time"), language)
    if not name or date_phrase is None or time_phrase is None:
        return None
    return {
        "name": name,
        "date": date_phrase,
        "time": time_phrase,
        "doc": _doctor_fragment(language, details.get("doctor_name")),
    }


def readback_reply(proposal: dict, language: str, tz_name: str | None = None) -> str | None:
    tpl = _T.get(language)
    if tpl is None or not isinstance(proposal, dict) or proposal.get("booking_mode") == "queue":
        return None
    fields = _booking_fields(proposal, language, tz_name)
    return tpl["readback"].format(**fields) if fields else None


def booked_reply(details: dict, language: str, tz_name: str | None = None) -> str | None:
    tpl = _T.get(language)
    if tpl is None or not isinstance(details, dict) or details.get("booking_mode") == "queue":
        return None
    fields = _booking_fields(details, language, tz_name)
    return tpl["booked"].format(**fields) if fields else None


def booking_failed_reply(language: str) -> str:
    return _T.get(language, _T["en"])["booking_failed"]


def retry_reply(language: str) -> str:
    return _T.get(language, _T["en"])["retry"]


def booking_handoff_reply(language: str) -> str:
    return _T.get(language, _T["en"])["booking_handoff"]


def booking_declined_reply(language: str) -> str:
    return _T.get(language, _T["en"])["booking_declined"]


def ask_patient_name_reply(language: str) -> str:
    return _T.get(language, _T["en"])["ask_patient_name"]


def ask_new_time_reply(language: str) -> str:
    return _T.get(language, _T["en"])["ask_new_time"]


def resume_ask_name_reply(language: str) -> str:
    return _T.get(language, _T["en"])["resume_ask_name"]


def existing_appointment_reply(details: dict, language: str, tz_name: str | None = None) -> str:
    tpl = _T.get(language, _T["en"])
    name = str(details.get("patient_name") or "").strip()
    date_phrase = spoken_date(details.get("slot_date"), language, tz_name) or str(details.get("slot_date") or "")
    time_phrase = spoken_time(details.get("slot_time"), language) or str(details.get("slot_time") or "")
    more_count = int(details.get("more_count") or 0)
    more = tpl["more"].format(count=more_count) if more_count > 0 else ""
    return tpl["existing_appointment"].format(name=name, date=date_phrase, time=time_phrase, more=more)


def keep_existing_reply(details: dict, language: str, tz_name: str | None = None) -> str:
    tpl = _T.get(language, _T["en"])
    date_phrase = spoken_date(details.get("slot_date"), language, tz_name) or str(details.get("slot_date") or "")
    time_phrase = spoken_time(details.get("slot_time"), language) or str(details.get("slot_time") or "")
    return tpl["keep_existing"].format(date=date_phrase, time=time_phrase)


def confirm_move_reply(existing: dict, new_slot: dict, language: str, tz_name: str | None = None) -> str | None:
    tpl = _T.get(language, _T["en"])
    old_date = spoken_date(existing.get("slot_date"), language, tz_name)
    old_time = spoken_time(existing.get("slot_time"), language)
    new_date = spoken_date(new_slot.get("slot_date"), language, tz_name)
    new_time = spoken_time(new_slot.get("slot_time"), language)
    if None in (old_date, old_time, new_date, new_time):
        return None
    return tpl["confirm_move"].format(old_date=old_date, old_time=old_time, date=new_date, time=new_time)


def moved_reply(new_slot: dict, language: str, tz_name: str | None = None) -> str | None:
    tpl = _T.get(language, _T["en"])
    new_date = spoken_date(new_slot.get("slot_date"), language, tz_name)
    new_time = spoken_time(new_slot.get("slot_time"), language)
    if new_date is None or new_time is None:
        return None
    return tpl["moved"].format(date=new_date, time=new_time)
