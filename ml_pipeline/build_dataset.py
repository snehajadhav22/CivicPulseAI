"""
CivicPulse Synthetic Multilingual Dataset Generator, Validator & Leakage-Free Splitter (Phase 4 - Step 2).

Generates clearly labelled synthetic records (is_synthetic=True) across:
- Languages: en, hi, mr
- Cities: Mumbai, Pune, Nashik (matching DEFAULT_CITIES bounds)
- Categories: Garbage and Sanitation, Roads and Potholes, Water Supply and Leakage, Streetlights, Drainage
- Priority: Low, Medium, High (assigned deterministically via PRIORITY_RUBRIC)

Zero personal information is included. All outputs are written to data/.
"""

import math
import random
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ml_pipeline.preprocessing import (  # noqa: E402
    ALLOWED_PRIORITIES,
    CORE_CATEGORIES,
    EMAIL_PATTERN,
    PHONE_PATTERN,
    SUPPORTED_LANGUAGES,
    assign_priority_from_rubric,
    preprocess_complaint,
)

DATA_SOURCE_TAG = "civicpulse_synthetic_v1"

CITY_GEO_CONFIG = {
    "Mumbai": {
        "localities": [
            ("Andheri West", 19.1364, 72.8296),
            ("Dadar East", 19.0178, 72.8478),
            ("Bandra", 19.0596, 72.8295),
            ("Borivali", 19.2307, 72.8567),
            ("Kurla", 19.0726, 72.8845),
        ],
        "hi_localities": ["अंधेरी वेस्ट", "दादर ईस्ट", "बांद्रा", "बोरीवली", "कुर्ला"],
        "mr_localities": ["अंधेरी पश्चिम", "दादर पूर्व", "वांद्रे", "बोरिवली", "कुर्ला"],
    },
    "Pune": {
        "localities": [
            ("Kothrud", 18.5074, 73.8077),
            ("Shivajinagar", 18.5308, 73.8475),
            ("Baner", 18.5590, 73.7868),
            ("Hadapsar", 18.5089, 73.9259),
            ("Wakad", 18.5987, 73.7688),
        ],
        "hi_localities": ["कोथरूड", "शिवाजीनगर", "बानेर", "हडपसर", "वाकड"],
        "mr_localities": ["कोथरूड", "शिवाजीनगर", "बाणेर", "हडपसर", "वाकड"],
    },
    "Nashik": {
        "localities": [
            ("Panchavati", 20.0085, 73.7922),
            ("College Road", 20.0024, 73.7628),
            ("Gangapur Road", 20.0112, 73.7495),
            ("Nashik Road", 19.9547, 73.8401),
            ("Satpur", 19.9942, 73.7324),
        ],
        "hi_localities": ["पंचवटी", "कॉलेज रोड", "गंगापुर रोड", "नाशिक रोड", "सातपुर"],
        "mr_localities": ["पंचवटी", "कॉलेज रोड", "गंगापूर रोड", "नाशिक रोड", "सातपूर"],
    },
}

# Structured civic templates per (category, rubric tier) with multilingual natural phrasing
SCENARIO_SPECS = {
    "Garbage and Sanitation": {
        "High": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=True, major_disruption=True, duration_days=5, minor_only=False),
            "en": [
                "Rotting biomedical and wet garbage pile overflowing onto the road near",
                "Blocked sanitation dumpster leaking foul leachate near school gate at",
                "Severe uncollected waste heap attracting stray dogs and mosquitoes near hospital at",
                "Decomposing slaughterhouse and market refuse blocking footpath passage near",
                "Toxic smoking garbage mound burning beside residential colony wall at",
                "Spilled municipal compactor waste breeding flies outside clinic entrance near",
            ],
            "hi": [
                "अस्पताल और स्कूल के पास सड़ते हुए कचरे का बड़ा ढेर सड़क पर फैल गया है, स्थान:",
                "मुख्य कचरा पेटी भरकर गंदा पानी बह रहा है और संक्रमण का खतरा बढ़ गया है, स्थान:",
                "पांच दिनों से कचरा न उठने के कारण भारी बदबू और मच्छरों का प्रकोप फैल रहा है, स्थान:",
                "बाजार का सड़ा हुआ जैविक कचरा पैदल मार्ग रोककर गंभीर बीमारी फैला रहा है, स्थान:",
                "आवासीय बस्ती की दीवार के पास कचरे के ढेर में जहरीला धुआं उठ रहा है, स्थान:",
                "क्लिनिक के प्रवेश द्वार के बाहर कॉम्पैक्टर से गिरे कचरे पर मक्खियां भिनभिना रही हैं, स्थान:",
            ],
            "mr": [
                "रुग्णालय आणि शाळेजवळ सडलेल्या कचऱ्याचा मोठा ढीग रस्त्यावर पसरला असून आरोग्यास धोका आहे, ठिकाण:",
                "कचरा कुंडी तुडुंब भरून दुर्गंधीयुक्त पाणी वाहत आहे आणि संसर्गाचा धोका निर्माण झाला आहे, ठिकाण:",
                "पाच दिवसांपासून कचरा उचलला नसल्याने तीव्र दुर्गंधी व डासांचा प्रादुर्भाव वाढला आहे, ठिकाण:",
                "बाजारपेठेतील कुजलेला ओला कचरा पदपथावर पसरून रोगराईची भीती निर्माण झाली आहे, ठिकाण:",
                "वसाहतीच्या भिंतीजवळ साचलेल्या कचऱ्याच्या ढिगाऱ्याला आग लागून विषारी धूर पसरत आहे, ठिकाण:",
                "दवाखान्याच्या प्रवेशद्वाराबाहेर कचरा गाडीतून सांडलेल्या कचऱ्यामुळे माशा व अस्वच्छता पसरली आहे, ठिकाण:",
            ],
        },
        "Medium": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=False, major_disruption=False, duration_days=3, minor_only=False),
            "en": [
                "Community waste bin has remained uncollected for three days near",
                "Garbage collection vehicle missed the morning pickup route around",
                "Overflowing dry and wet litter bins need municipal clearance at",
                "Segregated household waste bags piling up beside collection kiosk at",
                "Irregular afternoon sweeping leaving mixed market refuse along lane near",
                "Temporary debris and garden waste awaiting ward van removal at",
            ],
            "hi": [
                "पिछले तीन दिनों से सार्वजनिक कचरा डिब्बा खाली नहीं किया गया है, स्थान:",
                "मोहल्ले में कचरा गाड़ी न आने से कूड़ा जमा हो गया है, स्थान:",
                "बाजार के पास कचरा पेटी भरने से आसपास गंदगी फैल रही है, स्थान:",
                "कचरा संग्रह केंद्र के बाहर घरेलू कचरे के थैले लगातार जमा हो रहे हैं, स्थान:",
                "नियमित झाड़ू न लगने के कारण गली के किनारे मिला-जुला कूड़ा बिखरा है, स्थान:",
                "बगीचे की कटाई और सूखा मलबा कई दिनों से उठाने का इंतजार कर रहा है, स्थान:",
            ],
            "mr": [
                "गेल्या तीन दिवसांपासून सार्वजनिक कचरा कुंडी रिकामी केलेली नाही, ठिकाण:",
                "कचरा गाडी वेळेवर न आल्यामुळे परिसरात कचरा साचला आहे, ठिकाण:",
                "चौकाजवळील कचरा कुंडी भरल्यामुळे रस्त्याच्या कडेला कचरा पडला आहे, ठिकाण:",
                "कचरा संकलन केंद्राजवळ घरगुती कचऱ्याच्या पिशव्या साचून राहिल्या आहेत, ठिकाण:",
                "दुपारची साफसफाई न झाल्याने गल्लीच्या कडेला मिश्र कचरा पडून आहे, ठिकाण:",
                "बागेतील झाडांच्या फांद्या व सुका पालापाचोळा उचलण्यास विलंब होत आहे, ठिकाण:",
            ],
        },
        "Low": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=False, major_disruption=False, duration_days=1, minor_only=True),
            "en": [
                "Small dry leaf and paper litter pile needs routine sweeping along",
                "Damaged side-lane dustbin lid should be repaired near",
                "Light roadside packaging litter noticed near corner bench at",
                "Faded recycling instruction sticker on public bin needs replacement at",
                "Scattered dry twigs near park boundary wall awaiting routine cleanup at",
                "Slightly tilted plastic street bin requires re-anchoring near",
            ],
            "hi": [
                "गली के कोने में सूखे पत्तों और कागज का छोटा ढेर साफ करने की आवश्यकता है, स्थान:",
                "शांत गली में टूटी हुई कचरा पेटी का ढक्कन बदलने की जरूरत है, स्थान:",
                "पार्क के किनारे हल्का कचरा जमा है जिसे नियमित सफाई में हटाया जा सकता है, स्थान:",
                "सार्वजनिक डिब्बे पर गीले-सूखे कचरे का पुराना स्टिकर बदलने का अनुरोध है, स्थान:",
                "उद्यान की बाहरी दीवार के पास सूखी टहनियां नियमित सफाई में समेटनी हैं, स्थान:",
                "कोने में रखा प्लास्टिक कचरा डिब्बा थोड़ा झुक गया है जिसे सीधा करना है, स्थान:",
            ],
            "mr": [
                "गल्लीच्या कोपऱ्यात सुक्या पानांचा व कागदाचा छोटा ढीग नियमित झाडकाम करून साफ करावा, ठिकाण:",
                "लहान रस्त्यावरील कचरा पेटीचे झाकण तुटले असून दुरुस्ती आवश्यक आहे, ठिकाण:",
                "उद्यानाजवळ थोडा सुका कचरा साचला असून साफसफाईची विनंती आहे, ठिकाण:",
                "सार्वजनिक कचरा पेटीवरील ओला-सुका वर्गीकरण फलक पुसट झाला आहे, ठिकाण:",
                "मैदानाच्या कडेला वाळलेल्या फांद्या नियमित स्वच्छतेत काढून टाकाव्यात, ठिकाण:",
                "फुटपाथवरील प्लास्टिक कचरा पेटीचा आधार सैल झाला असून घट्ट बसवावा, ठिकाण:",
            ],
        },
    },
    "Roads and Potholes": {
        "High": {
            "flags": dict(immediate_safety_risk=True, public_health_hazard=False, major_disruption=True, duration_days=4, minor_only=False),
            "en": [
                "Deep crater-like pothole and caved-in asphalt causing two-wheeler skids at",
                "Collapsed road edge creating an immediate accident hazard near junction at",
                "Dangerous water-filled deep trench across main traffic lane at",
                "Sunken utility culvert leaving sharp broken concrete slab across carriageway at",
                "Severe road subsidence cracking bridge approach lane during heavy rush at",
                "Exposed iron reinforcement bars jutting from shattered road surface at",
            ],
            "hi": [
                "मुख्य सड़क पर गहरा गड्ढा और धंसा हुआ डामर होने से दोपहिया वाहन फिसल रहे हैं, स्थान:",
                "चौराहे के पास सड़क का हिस्सा टूटने से गंभीर दुर्घटना का खतरा बना हुआ है, स्थान:",
                "तेज यातायात वाली लेन में गहरा गड्ढा वाहन चालकों के लिए खतरनाक साबित हो रहा है, स्थान:",
                "भूमिगत पाइप के ऊपर कंक्रीट स्लैब टूटकर मुख्य मार्ग पर नुकीला गड्ढा बन गया है, स्थान:",
                "पुल के प्रवेश मार्ग पर सड़क धंसने से यातायात को तत्काल खतरा उत्पन्न हो गया है, स्थान:",
                "टूटी सड़क से निकले लोहे के सरिये वाहनों के टायर और यात्रियों को चोट पहुंचा रहे हैं, स्थान:",
            ],
            "mr": [
                "मुख्य रस्त्यावर खोल खड्डा पडल्यामुळे दुचाकी घसरून अपघात होण्याचा गंभीर धोका आहे, ठिकाण:",
                "चौकाजवळ रस्त्याची कड खचल्यामुळे वाहनांसाठी तातडीचा धोका निर्माण झाला आहे, ठिकाण:",
                "पाण्याने भरलेल्या खोल खड्ड्यामुळे मुख्य मार्गावर वाहन चालवणे अत्यंत धोकादायक झाले आहे, ठिकाण:",
                "मुख्य रस्त्यावरील काँक्रीट स्लॅब खचल्यामुळे मोठ्या अपघाताची शक्यता निर्माण झाली आहे, ठिकाण:",
                "उड्डाणपुलाच्या उतारावर डांबरी रस्ता खोलवर बसल्याने वाहतूक धोक्यात आली आहे, ठिकाण:",
                "फुटलेल्या सिमेंट रस्त्यातून लोखंडी सळ्या बाहेर आल्या असून वाहनचालकांना इजा होत आहे, ठिकाण:",
            ],
        },
        "Medium": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=False, major_disruption=False, duration_days=5, minor_only=False),
            "en": [
                "Multiple rough potholes slowing evening bus and auto traffic near",
                "Broken speed breaker and uneven road patches causing congestion around",
                "Damaged tar road stretch with loose gravel needs resurfacing at",
                "Unleveled trench backfill from cable laying bumpy for five days at",
                "Worn-out intersection surface creating dust and slow braking near",
                "Crumbled concrete joint along busy turning radius needing patching at",
            ],
            "hi": [
                "सड़क पर कई गड्ढों के कारण शाम के समय यातायात जाम लग रहा है, स्थान:",
                "टूटे हुए स्पीड ब्रेकर और उबड़-खाबड़ सड़क से वाहन धीमे चल रहे हैं, स्थान:",
                "खराब डामर और उखड़ी गिट्टी के कारण सड़क की मरम्मत जरूरी है, स्थान:",
                "केबल बिछाने के बाद सड़क ठीक से समतल न करने से पांच दिनों से धक्के लग रहे हैं, स्थान:",
                "मोड़ के पास ऊपरी परत उखड़ने से धूल उड़ रही है और वाहन अटक रहे हैं, स्थान:",
                "कंक्रीट सड़क के जोड़ टूटने से चौराहे पर यातायात बाधित हो रहा है, स्थान:",
            ],
            "mr": [
                "रस्त्यावरील अनेक खड्ड्यांमुळे संध्याकाळी वाहतूक कोंडी होत आहे, ठिकाण:",
                "तुटलेला गतिरोधक आणि खराब रस्त्यामुळे वाहनचालकांना त्रास होत आहे, ठिकाण:",
                "डांबरी रस्ता उखडल्याने तातडीने डांबरीकरण व डागडुजी करणे आवश्यक आहे, ठिकाण:",
                "केबल कामासाठी खोदलेला चर व्यवस्थित न बुजवल्यामुळे रस्ता असमतल झाला आहे, ठिकाण:",
                "वळणाजवळ रस्त्याचा पृष्ठभाग खडबडीत झाल्याने वाहनांचा वेग मंदावला आहे, ठिकाण:",
                "काँक्रीट रस्त्याचे सांधे निखळल्याने गाड्यांना मोठे धक्के बसत आहेत, ठिकाण:",
            ],
        },
        "Low": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=False, major_disruption=False, duration_days=2, minor_only=True),
            "en": [
                "Minor footpath paver block displacement needs leveling near",
                "Small hairline asphalt crack along quiet residential lane at",
                "Slightly faded zebra crossing paint and kerb stone gap near",
                "Loose roadside reflector stud on inner street divider at",
                "Thin surface peeling near gate ramp requiring routine touch-up at",
                "Chipped concrete kerb edge near residential parking bay at",
            ],
            "hi": [
                "शांत गली के फुटपाथ के कुछ पेवर ब्लॉक उखड़ गए हैं जिन्हें समतल करना है, स्थान:",
                "आंतरिक सड़क के किनारे हल्की दरार की सामान्य मरम्मत करवानी है, स्थान:",
                "कर्ब स्टोन और पैदल पट्टी के रंग की नियमित मरम्मत आवश्यक है, स्थान:",
                "भीतरी लेन के डिवाइडर पर लगा एक रिफ्लेक्टर ढीला हो गया है, स्थान:",
                "गेट रैंप के पास डामर की ऊपरी परत हल्की उतरी है जिसे ठीक करना है, स्थान:",
                "पार्किंग किनारे फुटपाथ की छोटी पट्टी का सिरा मामूली टूट गया है, स्थान:",
            ],
            "mr": [
                "आतील गल्लीतील पदपथाचे काही पेव्हर ब्लॉक सैल झाले असून दुरुस्ती करावी, ठिकाण:",
                "लहान रस्त्याच्या कडेला किरकोळ भेग पडली असून नियमित दुरुस्तीची गरज आहे, ठिकाण:",
                "पादचारी मार्गावरील पांढरे पट्टे पुसट झाल्याने रंगरंगोटी करण्याची विनंती आहे, ठिकाण:",
                "अंतर्गत रस्त्यावरील दुभाजकाचा एक रिफ्लेक्टर निखळला असून पुन्हा बसवावा, ठिकाण:",
                "प्रवेशद्वाराजवळील डांबरी थर थोडा निघाला असून किरकोळ दुरुस्ती आवश्यक आहे, ठिकाण:",
                "पार्किंग शेजारील कडेचा सिमेंटचा दगड थोडा कोपऱ्यातून तुटला आहे, ठिकाण:",
            ],
        },
    },
    "Water Supply and Leakage": {
        "High": {
            "flags": dict(immediate_safety_risk=True, public_health_hazard=True, major_disruption=True, duration_days=2, minor_only=False),
            "en": [
                "Major drinking-water main pipeline burst flooding street and cutting ward supply at",
                "Broken supply pipe mixing muddy drainage water into drinking tap lines near",
                "High-pressure underground water main rupture eroding road base at",
                "Ruptured overhead tank feeder valve gushing torrents across main chowk at",
                "Severely contaminated yellow foul-smelling tap supply affecting entire colony near",
                "Collapsed trunk water line leaving hundreds of homes without drinking water at",
            ],
            "hi": [
                "मुख्य पेयजल पाइपलाइन फटने से सड़क पर भारी पानी भर गया है और आपूर्ति बंद है, स्थान:",
                "पाइपलाइन टूटने से पीने के पानी में गंदा पानी मिलकर स्वास्थ्य संकट पैदा हो गया है, स्थान:",
                "तेज दबाव से भूमिगत जल पाइप टूटने के कारण सड़क धंसने का खतरा है, स्थान:",
                "टंकी की मुख्य सप्लाई लाइन का वॉल्व टूटने से सड़क पर तेज धारा बह रही है, स्थान:",
                "पूरी कॉलोनी के नलों में बदबूदार और गंदा पानी आने से बीमारी का खतरा बढ़ गया है, स्थान:",
                "प्रमुख वितरण लाइन धंसने से सैकड़ों घरों में पेयजल संकट उत्पन्न हो गया है, स्थान:",
            ],
            "mr": [
                "मुख्य पिण्याच्या पाण्याची जलवाहिनी फुटल्यामुळे रस्त्यावर पाणी साचून पुरवठा खंडित झाला आहे, ठिकाण:",
                "गळतीमुळे पिण्याच्या पाण्यात गढूळ पाणी मिसळत असून आरोग्यास गंभीर धोका निर्माण झाला आहे, ठिकाण:",
                "मोठ्या दाबाची जलवाहिनी फुटल्याने रस्ता खचण्याचा धोका निर्माण झाला आहे, ठिकाण:",
                "पाण्याच्या टाकीची मुख्य फीडर लाइन फुटून चौकात मोठ्या प्रमाणावर पाणी पसरले आहे, ठिकाण:",
                "संपूर्ण वसाहतीतील नळांना दुर्गंधीयुक्त पिवळसर पाणी येत असल्याने आजाराची भीती आहे, ठिकाण:",
                "प्रमुख जलवाहिनी तुटल्याने शेकडो कुटुंबांचा पिण्याच्या पाण्याचा पुरवठा बंद झाला आहे, ठिकाण:",
            ],
        },
        "Medium": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=False, major_disruption=False, duration_days=3, minor_only=False),
            "en": [
                "Continuous valve joint water leak wasting clean water along road near",
                "Irregular municipal water supply timing affecting apartments at",
                "Leaking roadside distribution pipe causing slippery pavement around",
                "Corroded street hydrant leaking steady stream into side gutter near",
                "Insufficient water pressure reaching upper-floor taps for three days at",
                "Damaged sluice gate seal pooling clean drinking water near",
            ],
            "hi": [
                "सड़क किनारे वॉल्व जॉइंट से लगातार साफ पानी बहकर बर्बाद हो रहा है, स्थान:",
                "पिछले तीन दिनों से अनियमित जल आपूर्ति के कारण निवासियों को परेशानी हो रही है, स्थान:",
                "वितरण पाइप में रिसाव के कारण फुटपाथ पर फिसलन बनी हुई है, स्थान:",
                "जंग लगे सड़क हाइड्रेंट से लगातार पानी नाली में बहकर बर्बाद हो रहा है, स्थान:",
                "पिछले तीन दिनों से कम दबाव के कारण ऊपरी मंजिलों तक पानी नहीं पहुंच पा रहा, स्थान:",
                "स्लुइस गेट की सील खराब होने से सड़क के किनारे साफ पानी जमा हो रहा है, स्थान:",
            ],
            "mr": [
                "रस्त्याकडेच्या व्हॉल्व्ह जॉइंटमधून सतत स्वच्छ पाणी गळती होऊन वाया जात आहे, ठिकाण:",
                "गेल्या तीन दिवसांपासून अनियमित पाणीपुरवठ्यामुळे नागरिकांना त्रास होत आहे, ठिकाण:",
                "जलवाहिनीच्या गळतीमुळे पदपथावर सतत पाणी साचून निसरडे झाले आहे, ठिकाण:",
                "गंजलेल्या जलस्तंभातून सतत स्वच्छ पाण्याची धार गटारात वाहून जात आहे, ठिकाण:",
                "कमी दाबामुळे तीन दिवसांपासून वरच्या मजल्यावरील घरांमध्ये पाणी चढत नाही, ठिकाण:",
                "व्हॉल्व्ह चेंबरमधील सील खराब झाल्याने स्वच्छ पाणी रस्त्याच्या बाजूला साचत आहे, ठिकाण:",
            ],
        },
        "Low": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=False, major_disruption=False, duration_days=1, minor_only=True),
            "en": [
                "Slow dripping air-release valve near public park corner at",
                "Slightly low morning tap pressure observed in side lane near",
                "Loose water meter chamber lid needs tightening at",
                "Minor seepage around public standpost tap washer near",
                "Slightly noisy check valve in morning supply line at",
                "Routine descaling requested for roadside drinking fountain tap at",
            ],
            "hi": [
                "पार्क के कोने में एयर वॉल्व से हल्की बूंद-बूंद टपकन हो रही है, स्थान:",
                "सुबह की सप्लाई में पानी का दबाव थोड़ा कम महसूस हो रहा है, स्थान:",
                "पानी मीटर चैंबर का ढक्कन थोड़ा ढीला है जिसे कसना जरूरी है, स्थान:",
                "सार्वजनिक नल के वॉशर से हल्का रिसाव हो रहा है जिसे बदलना है, स्थान:",
                "सुबह पानी आने के समय चेक वॉल्व से हल्की आवाज आ रही है, स्थान:",
                "सड़क किनारे प्याऊ के नल की नियमित सफाई व जांच की आवश्यकता है, स्थान:",
            ],
            "mr": [
                "उद्यानाच्या कोपऱ्यावर एअर व्हॉल्व्हमधून मंद गतीची गळती सुरू आहे, ठिकाण:",
                "सकाळच्या पाणीपुरवठ्यात पाण्याचा दाब थोडा कमी जाणवत आहे, ठिकाण:",
                "पाणी मीटर चेंबरचे झाकण सैल झाले असून नियमित पाहणीत दुरुस्त करावे, ठिकाण:",
                "सार्वजनिक नळाच्या वॉशरमधून थोडी गळती होत असून बदलण्याची गरज आहे, ठिकाण:",
                "सकाळच्या पुरवठ्याच्या वेळी चेक व्हॉल्व्हमधून थोडा आवाज येत आहे, ठिकाण:",
                "पादचारी मार्गावरील पिण्याच्या पाण्याच्या नळाची नियमित देखभाल आवश्यक आहे, ठिकाण:",
            ],
        },
    },
    "Streetlights": {
        "High": {
            "flags": dict(immediate_safety_risk=True, public_health_hazard=False, major_disruption=True, duration_days=3, minor_only=False),
            "en": [
                "Exposed sparking electric cable on broken streetlight pole posing shock danger at",
                "Entire row of highway junction streetlights blacked out causing severe night hazard at",
                "Tilted streetlight pole damaged after collision risking collapse onto pedestrians at",
                "Short-circuiting feeder pillar box emitting smoke along busy footpath at",
                "Dangling live overhead streetlight wire hanging low above traffic near",
                "Pitch-dark blind curve after complete lighting grid failure causing near-crashes at",
            ],
            "hi": [
                "टूटे हुए स्ट्रीटलाइट खंभे से खुले बिजली तार में चिंगारी निकल रही है और करंट का खतरा है, स्थान:",
                "व्यस्त मुख्य चौराहे के सभी स्ट्रीटलाइट बंद होने से रात में दुर्घटना का गंभीर खतरा है, स्थान:",
                "झुका हुआ बिजली का खंभा पैदल चलने वालों के ऊपर गिरने का तत्काल खतरा बना हुआ है, स्थान:",
                "फुटपाथ पर लगे फीडर पिलर बॉक्स में शॉर्ट सर्किट से धुआं निकल रहा है, स्थान:",
                "टूटा हुआ करंट वाला स्ट्रीटलाइट तार सड़क पर नीचे लटककर खतरा पैदा कर रहा है, स्थान:",
                "बिजली ग्रिड फेल होने से तीखे मोड़ पर घना अंधेरा छाने से टक्कर का डर बना है, स्थान:",
            ],
            "mr": [
                "तुटलेल्या पथदिव्याच्या खांबावरील उघड्या तारांमधून ठिणग्या उडत असून शॉक बसण्याचा धोका आहे, ठिकाण:",
                "मुख्य चौकातील सर्व पथदिवे बंद असल्याने रात्रीच्या वेळी अपघाताचा गंभीर धोका निर्माण झाला आहे, ठिकाण:",
                "वाकलेला पथदिव्याचा खांब पादचाऱ्यांवर कोसळण्याचा तातडीचा धोका आहे, ठिकाण:",
                "पदपथावरील वीज वितरण पेटीत शॉर्ट सर्किट होऊन धूर येत असल्याने तातडीची मदत हवी आहे, ठिकाण:",
                "जिवंत वीज तार तुटून रस्त्यावरून खाली लोंबकळत असल्याने जीवितहानीचा धोका आहे, ठिकाण:",
                "तीव्र वळणावरील सर्व पथदिवे बंद पडल्याने रात्री वाहने धडकण्याचा गंभीर धोका आहे, ठिकाण:",
            ],
        },
        "Medium": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=False, major_disruption=False, duration_days=4, minor_only=False),
            "en": [
                "Four consecutive LED streetlights have been non-functional after sunset at",
                "Streetlight timer switch failing so street stays dark every evening near",
                "Broken lamp fixtures leaving bus stop road poorly lit around",
                "Tripped phase circuit keeping one side of market lane unlit for four nights at",
                "Dimmed aged sodium lamps making pedestrian crossing hard to spot near",
                "Faulty relay switch turning off park perimeter lamps too early at",
            ],
            "hi": [
                "शाम ढलने के बाद लगातार चार एलईडी स्ट्रीटलाइट कई दिनों से नहीं जल रही हैं, स्थान:",
                "स्ट्रीटलाइट टाइमर खराब होने के कारण रोज शाम सड़क पर अंधेरा रहता है, स्थान:",
                "बस स्टॉप के पास लाइट खराब होने से यात्रियों को रात में असुविधा होती है, स्थान:",
                "फेज ट्रिप होने के कारण बाजार गली के एक हिस्से में चार रातों से अंधेरा छाया है, स्थान:",
                "पुरानी पीली लाइटें बहुत धुंधली जलने से पैदल पार करना मुश्किल हो रहा है, स्थान:",
                "रिले स्विच में खराबी के कारण पार्क के चारों ओर की लाइटें जल्दी बंद हो जाती हैं, स्थान:",
            ],
            "mr": [
                "संध्याकाळनंतर सलग चार एलईडी पथदिवे गेल्या चार दिवसांपासून बंद आहेत, ठिकाण:",
                "पथदिव्याचा टायमर स्विच बिघडल्याने रोज संध्याकाळी रस्त्यावर अंधार राहतो, ठिकाण:",
                "बस थांब्याजवळील दिवे बंद असल्याने रात्री प्रवाशांना अडचण होत आहे, ठिकाण:",
                "फेज बिघाडामुळे बाजार गल्लीच्या एका बाजूचे दिवे चार रात्रीपासून बंद आहेत, ठिकाण:",
                "जुने दिवे खूप मंद जळत असल्याने संध्याकाळी पादचाऱ्यांना रस्ता दिसत नाही, ठिकाण:",
                "रिले स्विचमधील दोषामुळे उद्यानाभोवतीचे पथदिवे रात्री लवकर बंद पडत आहेत, ठिकाण:",
            ],
        },
        "Low": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=False, major_disruption=False, duration_days=1, minor_only=True),
            "en": [
                "Single inner-lane LED bulb flickering intermittently near gate at",
                "Dust-covered streetlight glass shield reducing brightness slightly at",
                "One residential pole staying on briefly during early morning hours at",
                "Tree branch partially shading one footpath lamp fixture near",
                "Missing bolt on decorative lamp base cover along quiet lane at",
                "Minor alignment tilt on one side-street luminaire head near",
            ],
            "hi": [
                "भीतरी गली का एक एलईडी बल्ब बीच-बीच में टिमटिमा रहा है, स्थान:",
                "खंभे के लैंप कवर पर धूल जमने से रोशनी थोड़ी कम लग रही है, स्थान:",
                "एक स्ट्रीटलाइट सुबह देर तक जलती रहती है जिसके स्विच की जांच करनी है, स्थान:",
                "पेड़ की टहनी बढ़ने से फुटपाथ की एक लाइट की रोशनी हल्की ढक गई है, स्थान:",
                "शांत गली में खंभे के निचले कवर का एक पेंच गायब है, स्थान:",
                "किनारे की गली में एक लैंप हेड थोड़ा तिरछा हो गया है जिसे सीधा करना है, स्थान:",
            ],
            "mr": [
                "आतील गल्लीतील एक एलईडी दिवा अधूनमधून लुकलुकत आहे, ठिकाण:",
                "दिव्याच्या काचेवर धूळ साचल्यामुळे प्रकाश थोडा मंद झाला आहे, ठिकाण:",
                "एका खांबावरील दिवा सकाळी उशिरापर्यंत सुरू राहतो त्याची तपासणी करावी, ठिकाण:",
                "झाडाच्या फांद्या वाढल्याने पदपथावरील एका दिव्याचा प्रकाश थोडा अडला आहे, ठिकाण:",
                "अंतर्गत गल्लीतील खांबाच्या झाकणाचा एक स्क्रू निसटला असून बसवणे गरजेचे आहे, ठिकाण:",
                "बाजूच्या रस्त्यावरील एका दिव्याचा कोन थोडा झुकला असून सरळ करावा, ठिकाण:",
            ],
        },
    },
    "Drainage": {
        "High": {
            "flags": dict(immediate_safety_risk=True, public_health_hazard=True, major_disruption=True, duration_days=3, minor_only=False),
            "en": [
                "Open uncovered manhole and overflowing raw sewage on pedestrian walkway at",
                "Collapsed stormwater chamber flooding homes and risking falls near",
                "Severe sewage backflow spreading foul water onto busy market road at",
                "Broken roadside culvert exposing deep unguarded drain pit beside traffic at",
                "Burst underground sewer main gushing black sludge into ground-floor shops at",
                "Flooded school approach blocked by knee-deep stagnant drain water at",
            ],
            "hi": [
                "फुटपाथ पर खुला बिना ढक्कन वाला मैनहोल और बहता सीवर पानी जानलेवा खतरा बन गया है, स्थान:",
                "धंसी हुई ड्रेनेज चैंबर के कारण घरों के पास गंदा पानी भर रहा है, स्थान:",
                "भीड़भाड़ वाले बाजार की सड़क पर सीवर का गंदा पानी बहकर स्वास्थ्य संकट बढ़ा रहा है, स्थान:",
                "सड़क किनारे टूटी पुलिया से गहरा खुला गड्ढा यात्रियों के लिए भारी खतरा बन गया है, स्थान:",
                "भूमिगत सीवर लाइन फटने से दुकानों के अंदर काला बदबूदार कीचड़ घुस रहा है, स्थान:",
                "स्कूल मार्ग पर घुटनों तक गंदा नाली का पानी भरने से आवागमन ठप हो गया है, स्थान:",
            ],
            "mr": [
                "पदपथावर उघडे मॅनहोल आणि वाहणारे सांडपाणी नागरिकांसाठी जीवघेणा धोका ठरत आहे, ठिकाण:",
                "खचलेल्या ड्रेनेज चेंबरमुळे घरांजवळ सांडपाणी साचून पडण्याचा धोका निर्माण झाला आहे, ठिकाण:",
                "बाजारपेठेतील मुख्य रस्त्यावर सांडपाणी तुंबून पसरल्याने आरोग्याचा गंभीर प्रश्न निर्माण झाला आहे, ठिकाण:",
                "रस्त्याकडेची मोरी तुटल्याने खोल उघडा खड्डा पडून अपघाताचा मोठा धोका आहे, ठिकाण:",
                "भूमिगत मलनिस्सारण वाहिनी फुटून दुकानांमध्ये काळे घाण पाणी शिरत आहे, ठिकाण:",
                "शाळेच्या रस्त्यावर गुडघाभर सांडपाणी साचल्याने विद्यार्थी व नागरिकांचा जीव धोक्यात आहे, ठिकाण:",
            ],
        },
        "Medium": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=False, major_disruption=False, duration_days=3, minor_only=False),
            "en": [
                "Clogged stormwater drain grate causing ankle-deep waterlogging near",
                "Silted roadside gutter overflowing during peak hours around",
                "Blocked drainage line emitting foul odor outside shops at",
                "Cracked manhole cover frame leaking sullage onto residential lane at",
                "Obstructed cross-drain pipe stagnating rainwater along bus bay near",
                "Overflowing colony septic vent pipe causing persistent dampness at",
            ],
            "hi": [
                "कूड़े से नाली की जाली बंद होने के कारण सड़क पर पानी जमा हो रहा है, स्थान:",
                "गाद भरने से सड़क किनारे का नाला ओवरफ्लो होकर यातायात रोक रहा है, स्थान:",
                "दुकानों के बाहर नाली जाम होने से बदबू और जलजमाव हो रहा है, स्थान:",
                "मैनहोल के टूटे फ्रेम से आवासीय गली में लगातार गंदा पानी रिस रहा है, स्थान:",
                "क्रॉस-ड्रेन पाइप अवरुद्ध होने से बस बे के पास बारिश का पानी रुक रहा है, स्थान:",
                "कॉलोनी की मुख्य नाली चोक होने से आसपास लगातार सीलन और दुर्गंध फैल रही है, स्थान:",
            ],
            "mr": [
                "कचऱ्यामुळे पावसाळी गटाराची जाळी तुंबली असून रस्त्यावर पाणी साचत आहे, ठिकाण:",
                "गाळ साचल्याने रस्त्याकडेची गटार तुडुंब भरून वाहत आहे, ठिकाण:",
                "दुकानांसमोर ड्रेनेज लाइन तुंबल्यामुळे दुर्गंधी व पाणी साचण्याची समस्या आहे, ठिकाण:",
                "मॅनहोलची चौकट तुटल्याने गल्लीत सातत्याने सांडपाणी पाझरत आहे, ठिकाण:",
                "रस्त्याखालचा निचरा पाइप अडल्याने बस थांब्याजवळ पाणी तुंबून राहते, ठिकाण:",
                "वसाहतीतील सांडपाणी वाहिनी अडकल्याने परिसरात सतत ओलावा व दुर्गंधी पसरली आहे, ठिकाण:",
            ],
        },
        "Low": {
            "flags": dict(immediate_safety_risk=False, public_health_hazard=False, major_disruption=False, duration_days=1, minor_only=True),
            "en": [
                "Loose metal drain grate rattling loudly when vehicles pass near",
                "Pre-monsoon preventive desilting requested for clean side channel at",
                "Minor silt buildup in corner storm inlet without overflow at",
                "Slightly sunken gutter slab needing minor mortar leveling near",
                "Dry fallen leaves collecting over corner catch-basin mesh at",
                "Missing bolt on inspection chamber lid along quiet lane at",
            ],
            "hi": [
                "वाहन गुजरने पर नाली का ढीला लोहे का ढक्कन आवाज कर रहा है, स्थान:",
                "मानसून से पहले नाली की नियमित सफाई और गाद निकालने का अनुरोध है, स्थान:",
                "कोने के स्टॉर्म इनलेट में हल्की मिट्टी जमा है जिसे साफ करना है, स्थान:",
                "गटर स्लैब का एक किनारा थोड़ा धंसा है जिसे सीमेंट से बराबर करना है, स्थान:",
                "कोने की नाली की जाली पर सूखे पत्ते अटक गए हैं जिन्हें हटाना है, स्थान:",
                "शांत गली के निरीक्षण चैंबर के ढक्कन का एक पेंच ढीला हो गया है, स्थान:",
            ],
            "mr": [
                "वाहन गेल्यावर गटाराची सैल झालेली लोखंडी जाळी मोठ्याने आवाज करत आहे, ठिकाण:",
                "पावसाळ्यापूर्वी नियमित स्वच्छतेसाठी बाजूच्या नालीतील गाळ काढण्याची विनंती आहे, ठिकाण:",
                "कोपऱ्यावरील चेंबरमध्ये थोडा गाळ साचला असून पाणी तुंबण्यापूर्वी स्वच्छ करावा, ठिकाण:",
                "गटाराची एक फरशी थोडी खाली बसली असून सिमेंटने सपाट करणे गरजेचे आहे, ठिकाण:",
                "कोपऱ्यातील पावसाळी जाळीवर सुकलेली पाने अडकली असून नियमित सफाईत काढावीत, ठिकाण:",
                "अंतर्गत गल्लीतील तपासणी चेंबरच्या झाकणाचा नट निसटला असून बसवावा, ठिकाण:",
            ],
        },
    },
}

CONTEXT_DETAILS = {
    "en": [
        ("near the main bus stop", "affecting morning commuters"),
        ("outside the municipal market gate", "creating trouble for senior citizens"),
        ("close to the crossroad signal", "noticed since yesterday"),
        ("beside the residential society entrance", "reported by neighborhood residents"),
        ("opposite the community park", "worsening during evening rush hour"),
        ("near the railway overbridge approach", "requiring prompt municipal crew inspection"),
        ("along the school zone footpath", "creating inconvenience for pedestrians"),
        ("next to the petrol pump corner", "disrupting daily movement"),
        ("behind the ward clinic lane", "requiring clean repair work"),
        ("near the corner medical shop", "observed repeatedly this week"),
    ],
    "hi": [
        ("मुख्य बस स्टॉप के पास", "जिससे सुबह के यात्रियों को परेशानी हो रही है"),
        ("नगर बाजार गेट के बाहर", "जो बुजुर्ग नागरिकों के लिए कठिन स्थिति बना रहा है"),
        ("चौराहे के सिग्नल के करीब", "जिसे कल से लगातार देखा जा रहा है"),
        ("आवासीय सोसाइटी प्रवेश द्वार के पास", "जिसकी सूचना स्थानीय निवासियों ने दी है"),
        ("सामुदायिक पार्क के सामने", "जो शाम की भीड़ में और बढ़ रहा है"),
        ("रेलवे ओवरब्रिज मार्ग के निकट", "जिसके लिए नगर दल की त्वरित जांच आवश्यक है"),
        ("स्कूल क्षेत्र के फुटपाथ किनारे", "जो पैदल चलने वालों के लिए असुविधा पैदा कर रहा है"),
        ("पेट्रोल पंप मोड़ के बगल में", "जो दैनिक आवाजाही को बाधित कर रहा है"),
        ("वार्ड क्लिनिक गली के पीछे", "जहां उचित मरम्मत कार्य की जरूरत है"),
        ("मेडिकल स्टोर कोने के पास", "जो इस सप्ताह कई बार देखा गया है"),
    ],
    "mr": [
        ("मुख्य बस थांब्याजवळ", "ज्यामुळे सकाळच्या प्रवाशांना त्रास होत आहे"),
        ("महानगर बाजार प्रवेशद्वाराबाहेर", "जे ज्येष्ठ नागरिकांसाठी अडचणीचे ठरत आहे"),
        ("चौकातील सिग्नलजवळ", "जे कालपासून सतत दिसून येत आहे"),
        ("गृहनिर्माण सोसायटीच्या गेटजवळ", "ज्याची तक्रार स्थानिक रहिवाशांनी केली आहे"),
        ("सार्वजनिक उद्यानासमोर", "जे संध्याकाळच्या गर्दीत अधिक वाढत आहे"),
        ("रेल्वे उड्डाणपुलाच्या मार्गाजवळ", "ज्यासाठी महानगरपालिकेच्या पथकाची तपासणी आवश्यक आहे"),
        ("शाळा परिसरातील पदपथावर", "ज्यामुळे पादचाऱ्यांची गैरसोय होत आहे"),
        ("पेट्रोल पंप कोपऱ्याशेजारी", "जे दैनंदिन वाहतुकीस अडथळा आणत आहे"),
        ("प्रभाग दवाखाना गल्लीमागे", "जिथे योग्य दुरुस्ती कामाची गरज आहे"),
        ("कोपऱ्यावरील औषध दुकानाजवळ", "जे या आठवड्यात वारंवार दिसले आहे"),
    ],
}

PARAPHRASE_PREFIX = {
    "en": ["Urgent civic report:", "Citizen update:", "Ward maintenance notice:", "Local issue alert:"],
    "hi": ["नागरिक शिकायत:", "वार्ड सूचना:", "स्थानीय समस्या रिपोर्ट:", "कृपया ध्यान दें:"],
    "mr": ["नागरिक तक्रार:", "प्रभाग सूचना:", "स्थानिक समस्या नोंद:", "कृपया दखल घ्या:"],
}


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def build_synthetic_complaints(records_per_cell: int = 90, seed: int = 42) -> pd.DataFrame:
    """
    Build a balanced synthetic multilingual dataset across 5 categories x 3 languages x 3 cities.
    Default 90 per cell -> 4,050 completely unique complaint records labelled is_synthetic=True,
    evenly distributed across 6 phrasing stems per (category, priority, language) for grouped splitting.
    """
    rng = random.Random(seed)
    base_time = datetime(2026, 11, 1, 8, 0, tzinfo=timezone.utc)
    seen_descriptions: set[str] = set()
    rows: list[dict] = []
    idx_counter = 1

    # Deterministic priority tier cycle per cell (30 High, 30 Medium, 30 Low per 90 items)
    tier_cycle = (["High", "Medium", "Low"] * ((records_per_cell // 3) + 1))[:records_per_cell]

    for category in CORE_CATEGORIES:
        for language in SUPPORTED_LANGUAGES:
            for city in ("Mumbai", "Pune", "Nashik"):
                geo_cfg = CITY_GEO_CONFIG[city]
                localities = geo_cfg["localities"]
                local_names = (
                    geo_cfg["hi_localities"]
                    if language == "hi"
                    else geo_cfg["mr_localities"]
                    if language == "mr"
                    else [loc[0] for loc in localities]
                )
                tier_counts = {"High": 0, "Medium": 0, "Low": 0}

                for i in range(records_per_cell):
                    tier = tier_cycle[i]
                    tier_pos = tier_counts[tier]
                    tier_counts[tier] += 1

                    spec = SCENARIO_SPECS[category][tier]
                    priority, rule_reason = assign_priority_from_rubric(category, **spec["flags"])

                    loc_idx = (i + len(category) + len(city)) % len(localities)
                    en_loc, base_lat, base_lon = localities[loc_idx]
                    loc_label = local_names[loc_idx]

                    stems = spec[language]
                    stem_idx = tier_pos % len(stems)
                    stem = stems[stem_idx]
                    template_group_id = f"{category}|{tier}|stem{stem_idx}"

                    contexts = CONTEXT_DETAILS[language]
                    prefixes = PARAPHRASE_PREFIX[language]

                    # Keep stem_idx fixed per template_group_id and vary context/prefix/ward for uniqueness
                    for attempt in range(50):
                        ctx_where, ctx_impact = contexts[(i * 3 + attempt + loc_idx) % len(contexts)]
                        prefix = prefixes[(i + attempt // len(contexts)) % len(prefixes)]
                        ward_num = ((i * 7 + attempt + len(city)) % 24) + 1

                        if language == "en":
                            desc = (
                                f"{prefix} {stem} {en_loc} (Ward {ward_num}), {ctx_where}, {ctx_impact}."
                            )
                        elif language == "hi":
                            desc = (
                                f"{prefix} {stem} {loc_label} (वार्ड {ward_num}), {ctx_where}, {ctx_impact}।"
                            )
                        else:
                            desc = (
                                f"{prefix} {stem} {loc_label} (प्रभाग {ward_num}), {ctx_where}, {ctx_impact}."
                            )

                        norm_desc = desc.strip()
                        if norm_desc not in seen_descriptions:
                            seen_descriptions.add(norm_desc)
                            break
                    else:
                        raise RuntimeError("Could not produce unique synthetic description.")

                    lat = round(base_lat + rng.uniform(-0.008, 0.008), 6)
                    lon = round(base_lon + rng.uniform(-0.008, 0.008), 6)
                    submitted_at = (
                        base_time + timedelta(hours=idx_counter % 900, minutes=rng.randint(0, 59))
                    ).strftime("%Y-%m-%d %H:%M:%S")

                    rows.append(
                        {
                            "complaint_id": f"SYN-CP-{idx_counter:05d}",
                            "description": norm_desc,
                            "language": language,
                            "city": city,
                            "locality": en_loc,
                            "latitude": lat,
                            "longitude": lon,
                            "category": category,
                            "priority": priority,
                            "priority_rule_reason": rule_reason,
                            "template_group_id": template_group_id,
                            "submitted_at": submitted_at,
                            "is_synthetic": True,
                            "data_source": DATA_SOURCE_TAG,
                        }
                    )
                    idx_counter += 1

    return pd.DataFrame(rows)


def create_leakage_free_splits(
    complaints_df: pd.DataFrame,
    seed: int = 42,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Create stem-grouped 4:1:1 (~66.7% train / 16.7% val / 16.7% test) splits via
    StratifiedGroupKFold on template_group_id so zero phrasing stems leak across splits.
    """
    strat_key = complaints_df["category"] + "|" + complaints_df["priority"]
    groups = complaints_df["template_group_id"]

    sgkf = StratifiedGroupKFold(n_splits=6, shuffle=True, random_state=seed)
    fold_indices = [test_idx for _, test_idx in sgkf.split(complaints_df, strat_key, groups)]

    val_idx = fold_indices[0]
    test_idx = fold_indices[1]
    train_idx = [idx for fold in fold_indices[2:] for idx in fold]

    train_df = complaints_df.iloc[train_idx].reset_index(drop=True)
    val_df = complaints_df.iloc[val_idx].reset_index(drop=True)
    test_df = complaints_df.iloc[test_idx].reset_index(drop=True)
    return train_df, val_df, test_df


def _build_pairs_within_pool(
    pool_df: pd.DataFrame,
    split_name: str,
    target_pairs: int,
    start_pair_num: int,
    seed: int,
) -> list[dict]:
    """
    Build positive & hard-negative duplicate pairs strictly within one split pool
    so complaint IDs and descriptions never cross train/val/test boundaries.
    """
    rng = random.Random(seed)
    records = pool_df.to_dict("records")
    by_city_cat: dict[tuple[str, str], list[dict]] = {}
    by_cat: dict[str, list[dict]] = {}
    for rec in records:
        by_city_cat.setdefault((rec["city"], rec["category"]), []).append(rec)
        by_cat.setdefault(rec["category"], []).append(rec)

    pairs: list[dict] = []
    used_complaints: set[str] = set()
    pair_num = start_pair_num

    # 1. Positive same-city + same-category nearby pairs (with realistic slight GPS/time offset)
    pos_target = target_pairs // 3
    for (city, cat), group in by_city_cat.items():
        if len(pairs) >= pos_target:
            break
        for i in range(0, len(group) - 1, 2):
            if len(pairs) >= pos_target:
                break
            c1, c2 = group[i], group[i + 1]
            if c1["complaint_id"] in used_complaints or c2["complaint_id"] in used_complaints:
                continue
            used_complaints.update([c1["complaint_id"], c2["complaint_id"]])
            # Keep simulated nearby pair inside 15..220 meters and 0.5..12 hours
            dist_m = round(rng.uniform(15.0, 220.0), 1)
            time_h = round(rng.uniform(0.5, 12.0), 1)
            pairs.append(
                {
                    "pair_id": f"SYN-DUP-{pair_num:05d}",
                    "split": split_name,
                    "complaint_id_1": c1["complaint_id"],
                    "complaint_id_2": c2["complaint_id"],
                    "description_1": c1["description"],
                    "description_2": c2["description"],
                    "language_1": c1["language"],
                    "language_2": c2["language"],
                    "city_1": c1["city"],
                    "city_2": c2["city"],
                    "locality_1": c1["locality"],
                    "locality_2": c2["locality"],
                    "distance_meters": dist_m,
                    "time_diff_hours": time_h,
                    "same_category": True,
                    "same_city": True,
                    "is_duplicate": 1,
                    "pair_type": "same_issue_nearby",
                    "is_synthetic": True,
                    "data_source": DATA_SOURCE_TAG,
                }
            )
            pair_num += 1

    # 2. Hard negative: same category across DIFFERENT cities (never auto-merge across cities!)
    diff_city_target = (target_pairs * 2) // 3
    for cat, group in by_cat.items():
        if len(pairs) >= diff_city_target:
            break
        mum = [r for r in group if r["city"] == "Mumbai" and r["complaint_id"] not in used_complaints]
        pun = [r for r in group if r["city"] == "Pune" and r["complaint_id"] not in used_complaints]
        nsk = [r for r in group if r["city"] == "Nashik" and r["complaint_id"] not in used_complaints]
        cross_lists = [(mum, pun), (pun, nsk), (mum, nsk)]
        for left, right in cross_lists:
            for c1, c2 in zip(left, right):
                if len(pairs) >= diff_city_target:
                    break
                used_complaints.update([c1["complaint_id"], c2["complaint_id"]])
                dist_m = round(_haversine_meters(c1["latitude"], c1["longitude"], c2["latitude"], c2["longitude"]), 1)
                pairs.append(
                    {
                        "pair_id": f"SYN-DUP-{pair_num:05d}",
                        "split": split_name,
                        "complaint_id_1": c1["complaint_id"],
                        "complaint_id_2": c2["complaint_id"],
                        "description_1": c1["description"],
                        "description_2": c2["description"],
                        "language_1": c1["language"],
                        "language_2": c2["language"],
                        "city_1": c1["city"],
                        "city_2": c2["city"],
                        "locality_1": c1["locality"],
                        "locality_2": c2["locality"],
                        "distance_meters": dist_m,
                        "time_diff_hours": round(rng.uniform(1.0, 48.0), 1),
                        "same_category": True,
                        "same_city": False,
                        "is_duplicate": 0,
                        "pair_type": "different_city_similar_text",
                        "is_synthetic": True,
                        "data_source": DATA_SOURCE_TAG,
                    }
                )
                pair_num += 1

    # 3. Negative: same city, different category
    remaining = [r for r in records if r["complaint_id"] not in used_complaints]
    by_city_rem: dict[str, list[dict]] = {}
    for rec in remaining:
        by_city_rem.setdefault(rec["city"], []).append(rec)

    for city, group in by_city_rem.items():
        if len(pairs) >= target_pairs:
            break
        rng.shuffle(group)
        for i in range(0, len(group) - 1, 2):
            if len(pairs) >= target_pairs:
                break
            c1, c2 = group[i], group[i + 1]
            if c1["category"] == c2["category"]:
                continue
            used_complaints.update([c1["complaint_id"], c2["complaint_id"]])
            dist_m = round(rng.uniform(30.0, 800.0), 1)
            pairs.append(
                {
                    "pair_id": f"SYN-DUP-{pair_num:05d}",
                    "split": split_name,
                    "complaint_id_1": c1["complaint_id"],
                    "complaint_id_2": c2["complaint_id"],
                    "description_1": c1["description"],
                    "description_2": c2["description"],
                    "language_1": c1["language"],
                    "language_2": c2["language"],
                    "city_1": c1["city"],
                    "city_2": c2["city"],
                    "locality_1": c1["locality"],
                    "locality_2": c2["locality"],
                    "distance_meters": dist_m,
                    "time_diff_hours": round(rng.uniform(0.5, 24.0), 1),
                    "same_category": False,
                    "same_city": True,
                    "is_duplicate": 0,
                    "pair_type": "nearby_different_issue",
                    "is_synthetic": True,
                    "data_source": DATA_SOURCE_TAG,
                }
            )
            pair_num += 1

    return pairs


def validate_complaints_dataframe(df: pd.DataFrame) -> dict:
    """Validate missing values, duplicates, labels, coordinates, PII, and synthetic markers."""
    required_cols = [
        "complaint_id", "description", "language", "city", "locality",
        "latitude", "longitude", "category", "priority", "priority_rule_reason",
        "template_group_id", "submitted_at", "is_synthetic", "data_source",
    ]
    missing_cols = [col for col in required_cols if col not in df.columns]
    if missing_cols:
        raise ValueError(f"Missing required complaint dataset columns: {missing_cols}")

    if df.empty:
        raise ValueError("Complaints dataset is empty.")

    if df[required_cols].isna().any().any():
        raise ValueError("Complaints dataset contains null/missing values.")

    if df["complaint_id"].duplicated().any():
        raise ValueError("Complaints dataset contains duplicate complaint_id entries.")

    if df["description"].duplicated().any():
        raise ValueError("Complaints dataset contains duplicate descriptions.")

    bad_langs = set(df["language"].unique()) - set(SUPPORTED_LANGUAGES)
    if bad_langs:
        raise ValueError(f"Invalid language labels: {bad_langs}")

    bad_cats = set(df["category"].unique()) - set(CORE_CATEGORIES)
    if bad_cats:
        raise ValueError(f"Invalid category labels: {bad_cats}")

    bad_priorities = set(df["priority"].unique()) - set(ALLOWED_PRIORITIES)
    if bad_priorities:
        raise ValueError(f"Invalid priority labels: {bad_priorities}")

    bad_cities = set(df["city"].unique()) - set(CITY_GEO_CONFIG.keys())
    if bad_cities:
        raise ValueError(f"Invalid city labels: {bad_cities}")

    if not bool((df["is_synthetic"] == True).all()):  # noqa: E712
        raise ValueError("All generated rows must have is_synthetic=True.")

    for desc in df["description"]:
        if EMAIL_PATTERN.search(desc) or PHONE_PATTERN.search(desc):
            raise ValueError("Potential PII pattern found inside dataset description.")

    return {
        "total_rows": len(df),
        "by_language": df["language"].value_counts().to_dict(),
        "by_category": df["category"].value_counts().to_dict(),
        "by_city": df["city"].value_counts().to_dict(),
        "by_priority": df["priority"].value_counts().to_dict(),
    }


def validate_duplicate_pairs_dataframe(df: pd.DataFrame) -> dict:
    """Validate duplicate pairs integrity, non-negative distance/time, and cross-city policy."""
    required_cols = [
        "pair_id", "split", "complaint_id_1", "complaint_id_2",
        "description_1", "description_2", "city_1", "city_2",
        "distance_meters", "time_diff_hours", "is_duplicate", "is_synthetic",
    ]
    missing = [col for col in required_cols if col not in df.columns]
    if missing:
        raise ValueError(f"Missing duplicate pairs columns: {missing}")

    if df.empty or df[required_cols].isna().any().any():
        raise ValueError("Duplicate pairs dataset contains missing/empty values.")

    if df["pair_id"].duplicated().any():
        raise ValueError("Duplicate pair_id values found.")

    if not set(df["is_duplicate"].unique()).issubset({0, 1}):
        raise ValueError("is_duplicate must contain only 0 and 1.")

    if (df["distance_meters"] < 0).any() or (df["time_diff_hours"] < 0).any():
        raise ValueError("Distance or time difference cannot be negative.")

    if ((df["is_duplicate"] == 1) & (df["city_1"] != df["city_2"])).any():
        raise ValueError("Cross-city pairs must never be labeled as is_duplicate=1.")

    if not bool((df["is_synthetic"] == True).all()):  # noqa: E712
        raise ValueError("All duplicate pair rows must have is_synthetic=True.")

    return {
        "total_pairs": len(df),
        "is_duplicate_counts": df["is_duplicate"].value_counts().to_dict(),
        "by_pair_type": df["pair_type"].value_counts().to_dict(),
    }


def _extract_stem_from_description(description: str, language: str) -> str:
    """Return the matched phrasing stem from SCENARIO_SPECS inside a generated description."""
    for cat_specs in SCENARIO_SPECS.values():
        for tier_spec in cat_specs.values():
            for stem in tier_spec[language]:
                if stem in description:
                    return f"{language}:{stem}"
    raise ValueError(f"Could not resolve phrasing stem for description: {description!r}")


def verify_no_split_leakage(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    dup_train_df: pd.DataFrame,
    dup_val_df: pd.DataFrame,
    dup_test_df: pd.DataFrame,
) -> None:
    """
    Assert strictly zero complaint_id, normalized description, template_group_id,
    phrasing-stem, or duplicate-pair complaint ID overlap across splits.
    """
    sets_ids = [
        set(train_df["complaint_id"]),
        set(val_df["complaint_id"]),
        set(test_df["complaint_id"]),
    ]
    assert not (sets_ids[0] & sets_ids[1])
    assert not (sets_ids[0] & sets_ids[2])
    assert not (sets_ids[1] & sets_ids[2])

    group_sets = [
        set(train_df["template_group_id"]),
        set(val_df["template_group_id"]),
        set(test_df["template_group_id"]),
    ]
    assert not (group_sets[0] & group_sets[1])
    assert not (group_sets[0] & group_sets[2])
    assert not (group_sets[1] & group_sets[2])

    stem_sets = [
        {_extract_stem_from_description(row["description"], row["language"]) for _, row in train_df.iterrows()},
        {_extract_stem_from_description(row["description"], row["language"]) for _, row in val_df.iterrows()},
        {_extract_stem_from_description(row["description"], row["language"]) for _, row in test_df.iterrows()},
    ]
    assert not (stem_sets[0] & stem_sets[1])
    assert not (stem_sets[0] & stem_sets[2])
    assert not (stem_sets[1] & stem_sets[2])

    norm_sets = [
        {preprocess_complaint(t, remove_stopwords=False)["cleaned_text"] for t in train_df["description"]},
        {preprocess_complaint(t, remove_stopwords=False)["cleaned_text"] for t in val_df["description"]},
        {preprocess_complaint(t, remove_stopwords=False)["cleaned_text"] for t in test_df["description"]},
    ]
    assert not (norm_sets[0] & norm_sets[1])
    assert not (norm_sets[0] & norm_sets[2])
    assert not (norm_sets[1] & norm_sets[2])

    pair_id_pools = [
        set(dup_train_df["complaint_id_1"]) | set(dup_train_df["complaint_id_2"]),
        set(dup_val_df["complaint_id_1"]) | set(dup_val_df["complaint_id_2"]),
        set(dup_test_df["complaint_id_1"]) | set(dup_test_df["complaint_id_2"]),
    ]
    assert not (pair_id_pools[0] & pair_id_pools[1])
    assert not (pair_id_pools[0] & pair_id_pools[2])
    assert not (pair_id_pools[1] & pair_id_pools[2])


def generate_and_save_datasets(output_dir: Path | None = None) -> dict:
    """Generate, validate, split, and save all Phase 4 Step 2 CSV artifacts."""
    target_dir = output_dir or (ROOT_DIR / "data")
    target_dir.mkdir(parents=True, exist_ok=True)

    complaints_df = build_synthetic_complaints(records_per_cell=90, seed=42)
    comp_summary = validate_complaints_dataframe(complaints_df)

    train_df, val_df, test_df = create_leakage_free_splits(complaints_df, seed=42)

    train_pairs = _build_pairs_within_pool(train_df, "train", target_pairs=600, start_pair_num=1, seed=101)
    val_pairs = _build_pairs_within_pool(val_df, "val", target_pairs=150, start_pair_num=len(train_pairs) + 1, seed=202)
    test_pairs = _build_pairs_within_pool(test_df, "test", target_pairs=150, start_pair_num=len(train_pairs) + len(val_pairs) + 1, seed=303)

    dup_train_df = pd.DataFrame(train_pairs)
    dup_val_df = pd.DataFrame(val_pairs)
    dup_test_df = pd.DataFrame(test_pairs)
    dup_all_df = pd.concat([dup_train_df, dup_val_df, dup_test_df], ignore_index=True)

    dup_summary = validate_duplicate_pairs_dataframe(dup_all_df)
    verify_no_split_leakage(train_df, val_df, test_df, dup_train_df, dup_val_df, dup_test_df)

    complaints_df.to_csv(target_dir / "civicpulse_complaints_dataset.csv", index=False, encoding="utf-8-sig")
    train_df.to_csv(target_dir / "complaints_train.csv", index=False, encoding="utf-8-sig")
    val_df.to_csv(target_dir / "complaints_val.csv", index=False, encoding="utf-8-sig")
    test_df.to_csv(target_dir / "complaints_test.csv", index=False, encoding="utf-8-sig")

    dup_all_df.to_csv(target_dir / "civicpulse_duplicate_pairs.csv", index=False, encoding="utf-8-sig")
    dup_train_df.to_csv(target_dir / "duplicate_pairs_train.csv", index=False, encoding="utf-8-sig")
    dup_val_df.to_csv(target_dir / "duplicate_pairs_val.csv", index=False, encoding="utf-8-sig")
    dup_test_df.to_csv(target_dir / "duplicate_pairs_test.csv", index=False, encoding="utf-8-sig")

    return {
        "complaints": comp_summary,
        "splits": {"train": len(train_df), "val": len(val_df), "test": len(test_df)},
        "duplicate_pairs": dup_summary,
    }


if __name__ == "__main__":
    summary = generate_and_save_datasets()
    print("[OK] Synthetic CivicPulse datasets created and validated:")
    print("Complaints:", summary["complaints"])
    print("Complaint splits:", summary["splits"])
    print("Duplicate pairs:", summary["duplicate_pairs"])
