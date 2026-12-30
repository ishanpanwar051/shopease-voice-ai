"""Reproducible, leakage-free synthetic experimental dataset generators with SHA-256 manifests.

IMPORTANT:
The local ShopEase database holds only 3 customers, 3 orders, 2 tickets, and 2 KB docs.
All generated datasets are explicitly labeled `source_type = "synthetic_experimental"`.
They enable rigorous, reproducible ML training, CV, drift simulation, and evaluation
without ever fabricating real customer performance metrics.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT_DIR = Path(__file__).resolve().parents[3]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ml.config import DATASETS_DIR, RANDOM_SEED, ensure_ml_dirs  # noqa: E402


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def generate_churn_dataset(out_path: Path, n_rows: int = 3000, seed: int = RANDOM_SEED) -> dict[str, object]:
    """
    Generate customer churn dataset simulating a 90-day snapshot window predicting
    whether a customer stops purchasing over the *subsequent* 60 days (no leakage).
    Includes ~2% missing values in select numeric columns to test imputation pipelines.
    """
    rng = np.random.default_rng(seed)

    # Realistic skewed e-commerce behavioral features observed strictly before cutoff
    purchase_frequency = rng.poisson(lam=3.6, size=n_rows).clip(0, 24).astype(float)
    avg_order_value = rng.lognormal(mean=7.45, sigma=0.55, size=n_rows).clip(299, 25000)
    total_spend = np.round(np.maximum(0.0, purchase_frequency * avg_order_value * rng.uniform(0.85, 1.15, n_rows)), 2)
    days_since_last_purchase = rng.exponential(scale=48.0, size=n_rows).clip(1, 240).round(0)
    order_cancellations = rng.poisson(lam=0.55, size=n_rows).clip(0, 8).astype(float)
    refund_count = rng.poisson(lam=0.45, size=n_rows).clip(0, 6).astype(float)
    complaint_count = rng.poisson(lam=0.60, size=n_rows).clip(0, 10).astype(float)
    delivery_delays = rng.poisson(lam=0.80, size=n_rows).clip(0, 9).astype(float)
    support_interactions = (
        complaint_count + refund_count + rng.poisson(lam=0.9, size=n_rows)
    ).clip(0, 18).astype(float)
    avg_sentiment_score = rng.normal(loc=0.18, scale=0.48, size=n_rows).clip(-1.0, 1.0)
    # Engagement score (0..100): app opens, reviews, order tracking views
    engagement_score = (
        58.0
        + 4.5 * np.minimum(purchase_frequency, 8)
        - 0.28 * days_since_last_purchase
        + rng.normal(0, 14.0, n_rows)
    ).clip(0, 100).round(1)
    account_age_days = rng.integers(30, 720, size=n_rows).astype(float)

    # True latent churn log-odds + irreducible noise (prevent unrealistic 1.0 AUC)
    logit = (
        -1.95
        + 0.029 * (days_since_last_purchase - 40.0)
        - 0.30 * np.minimum(purchase_frequency, 10)
        - 0.000045 * np.minimum(total_spend, 40000)
        + 0.42 * order_cancellations
        + 0.48 * refund_count
        + 0.36 * complaint_count
        + 0.38 * delivery_delays
        + 0.06 * support_interactions
        - 1.05 * avg_sentiment_score
        - 0.024 * (engagement_score - 50.0)
        + rng.normal(0, 0.95, n_rows)
    )
    prob = 1.0 / (1.0 + np.exp(-logit))
    churned = (rng.random(n_rows) < prob).astype(int)

    # Inject small realistic missingness (~2%) to validate imputation
    miss_days = rng.random(n_rows) < 0.02
    miss_eng = rng.random(n_rows) < 0.025
    miss_sent = rng.random(n_rows) < 0.02

    # Chronological-style snapshot split (60% train / 20% val / 20% test) stratified implicitly by random order
    order_idx = rng.permutation(n_rows)
    split_arr = np.empty(n_rows, dtype=object)
    split_arr[order_idx[: int(0.60 * n_rows)]] = "train"
    split_arr[order_idx[int(0.60 * n_rows) : int(0.80 * n_rows)]] = "val"
    split_arr[order_idx[int(0.80 * n_rows) :]] = "test"

    fieldnames = [
        "customer_key",
        "purchase_frequency",
        "total_spend",
        "days_since_last_purchase",
        "order_cancellations",
        "refund_count",
        "complaint_count",
        "delivery_delays",
        "support_interactions",
        "avg_sentiment_score",
        "engagement_score",
        "account_age_days",
        "churned",
        "split",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for i in range(n_rows):
            writer.writerow(
                {
                    "customer_key": f"SYN-CUST-{i + 1:05d}",
                    "purchase_frequency": int(purchase_frequency[i]),
                    "total_spend": f"{total_spend[i]:.2f}",
                    "days_since_last_purchase": "" if miss_days[i] else int(days_since_last_purchase[i]),
                    "order_cancellations": int(order_cancellations[i]),
                    "refund_count": int(refund_count[i]),
                    "complaint_count": int(complaint_count[i]),
                    "delivery_delays": int(delivery_delays[i]),
                    "support_interactions": int(support_interactions[i]),
                    "avg_sentiment_score": "" if miss_sent[i] else f"{avg_sentiment_score[i]:.3f}",
                    "engagement_score": "" if miss_eng[i] else f"{engagement_score[i]:.1f}",
                    "account_age_days": int(account_age_days[i]),
                    "churned": int(churned[i]),
                    "split": str(split_arr[i]),
                }
            )

    pos_rate = float(churned.mean())
    return {
        "name": "churn",
        "version": "v1",
        "source_type": "synthetic_experimental",
        "row_count": n_rows,
        "positive_rate": round(pos_rate, 4),
        "file_path": str(out_path.relative_to(ROOT_DIR)).replace("\\", "/"),
        "sha256_hash": _sha256_file(out_path),
        "schema": {
            "target": "churned",
            "features": fieldnames[1:-2],
            "split_counts": {
                "train": int((split_arr == "train").sum()),
                "val": int((split_arr == "val").sum()),
                "test": int((split_arr == "test").sum()),
            },
        },
        "notes": "Synthetic e-commerce churn snapshot (seed=42) with realistic noise & ~2% missingness.",
    }


def generate_ticket_priority_dataset(
    out_path: Path, n_rows: int = 2400, seed: int = RANDOM_SEED + 1
) -> dict[str, object]:
    """Generate bilingual EN/Hinglish/Hindi support ticket priority dataset (4 classes)."""
    rng = np.random.default_rng(seed)

    templates = {
        "critical": [
            ("en-IN", "Money deducted twice for order {ord} and no refund received. Escalate immediately!"),
            ("en-IN", "Fraud alert: unauthorized payment charged on my card for {ord}, legal complaint soon."),
            ("en-IN", "Received completely wrong high-value item and courier marked delivered without OTP."),
            ("hi-IN", "Mera {amt} rupaye kat gaya order {ord} me aur abhi tak refund nahi aaya, turant manager se baat karao!"),
            ("hi-IN", "Galat aur toota hua saman mila hai {ord} me, teen baar call kar chuka hun koi sun nahi raha."),
            ("hi-IN", "मेरे कार्ड से दो बार पैसे कट गए हैं ऑर्डर {ord} के लिए, तुरंत रिफंड और कार्रवाई चाहिए।"),
        ],
        "high": [
            ("en-IN", "My order {ord} has been delayed for 5 days and nobody is helping me."),
            ("en-IN", "Received damaged product in {ord}, need urgent replacement before weekend."),
            ("en-IN", "Refund for {ord} is still stuck after 7 days, very frustrated with support."),
            ("hi-IN", "Mera order {ord} 5 din se late hai aur tracking update nahi aa raha, jaldi check karo."),
            ("hi-IN", "Damaged item mila hai {ord} me, mujhe urgent replacement chahiye please."),
            ("hi-IN", "मेरा ऑर्डर {ord} पांच दिन से देरी से चल रहा है, अभी तक कोई मदद नहीं मिली।"),
        ],
        "medium": [
            ("en-IN", "Please reschedule delivery slot of order {ord} to tomorrow evening."),
            ("en-IN", "I want to initiate a standard return for {ord} as the size does not fit."),
            ("en-IN", "Tracking scan for {ord} has not updated since yesterday morning."),
            ("hi-IN", "Kya mera order {ord} kal dopahar ke slot me deliver ho sakta hai?"),
            ("hi-IN", "Order {ord} ka size fit nahi hua, return request dalni hai."),
            ("hi-IN", "कृपया ऑर्डर {ord} की डिलीवरी कल शाम के समय बदल दें।"),
        ],
        "low": [
            ("en-IN", "Can you share the warranty duration and GST invoice for {ord}?"),
            ("en-IN", "Are wireless earbuds good quality for daily calls? Checking reviews."),
            ("en-IN", "Thank you for the fast delivery, just wanted to know return window rules."),
            ("hi-IN", "SonicPods earbuds ki battery life aur warranty kitni hoti hai?"),
            ("hi-IN", "Mujhe order {ord} ka invoice copy email par chahiye."),
            ("hi-IN", "क्या इस प्रोडक्ट पर एक साल की वारंटी और कैश ऑन डिलीवरी मिलती है?"),
        ],
    }

    # Realistic imbalanced class priors
    classes = ["low", "medium", "high", "critical"]
    probs = [0.28, 0.34, 0.25, 0.13]
    order_statuses = ["processing", "in_transit", "delayed", "delivered", "cancelled"]
    refund_statuses = ["none", "pending_approval", "approved", "rejected", "stuck"]

    rows: list[dict[str, object]] = []
    for i in range(n_rows):
        base_cls = str(rng.choice(classes, p=probs))
        lang, tmpl = templates[base_cls][int(rng.integers(0, len(templates[base_cls])))]
        ord_id = f"ORD-{1000 + int(rng.integers(1, 9000))}"
        amt = int(rng.choice([499, 1299, 2499, 3499, 6999, 12999]))
        text = tmpl.format(ord=ord_id, amt=amt)

        if base_cls == "critical":
            sentiment_score = float(rng.uniform(-1.0, -0.45))
            delivery_delay_days = int(rng.choice([0, 3, 5, 7, 10]))
            prev_complaints = int(rng.integers(1, 6))
            refund_status = str(rng.choice(["stuck", "pending_approval", "rejected"], p=[0.45, 0.35, 0.20]))
            order_status = str(rng.choice(["delayed", "delivered", "cancelled"], p=[0.5, 0.35, 0.15]))
            order_value = float(rng.uniform(2000, 18000))
            customer_orders = int(rng.integers(1, 15))
        elif base_cls == "high":
            sentiment_score = float(rng.uniform(-0.85, -0.15))
            delivery_delay_days = int(rng.integers(1, 7))
            prev_complaints = int(rng.integers(0, 4))
            refund_status = str(rng.choice(["pending_approval", "stuck", "none"], p=[0.40, 0.25, 0.35]))
            order_status = str(rng.choice(["delayed", "in_transit", "delivered"], p=[0.55, 0.25, 0.20]))
            order_value = float(rng.uniform(1000, 9000))
            customer_orders = int(rng.integers(1, 12))
        elif base_cls == "medium":
            sentiment_score = float(rng.uniform(-0.35, 0.35))
            delivery_delay_days = int(rng.choice([0, 0, 1, 2]))
            prev_complaints = int(rng.choice([0, 0, 1, 2]))
            refund_status = str(rng.choice(["none", "approved", "pending_approval"], p=[0.65, 0.20, 0.15]))
            order_status = str(rng.choice(["processing", "in_transit", "delivered"], p=[0.35, 0.40, 0.25]))
            order_value = float(rng.uniform(500, 5000))
            customer_orders = int(rng.integers(1, 10))
        else:
            sentiment_score = float(rng.uniform(0.05, 1.0))
            delivery_delay_days = 0
            prev_complaints = int(rng.choice([0, 0, 0, 1]))
            refund_status = "none"
            order_status = str(rng.choice(["processing", "delivered", "in_transit"], p=[0.3, 0.5, 0.2]))
            order_value = float(rng.uniform(299, 4500))
            customer_orders = int(rng.integers(0, 12))

        # Add mild realistic label noise (~6%) so models aren't trivially 1.0
        final_cls = base_cls
        if rng.random() < 0.06:
            neighbors = {
                "low": ["medium"],
                "medium": ["low", "high"],
                "high": ["medium", "critical"],
                "critical": ["high"],
            }
            final_cls = str(rng.choice(neighbors[base_cls]))

        # Validate categorical sets remain canonical
        assert order_status in order_statuses and refund_status in refund_statuses
        rows.append(
            {
                "ticket_key": f"SYN-TKT-{i + 1:05d}",
                "language": lang,
                "message_text": text,
                "sentiment_score": round(sentiment_score, 3),
                "order_status": order_status,
                "refund_status": refund_status,
                "delivery_delay_days": delivery_delay_days,
                "previous_complaints": prev_complaints,
                "order_value": round(order_value, 2),
                "customer_order_count": customer_orders,
                "priority": final_cls,
            }
        )

    order_idx = rng.permutation(n_rows)
    splits = np.empty(n_rows, dtype=object)
    splits[order_idx[: int(0.60 * n_rows)]] = "train"
    splits[order_idx[int(0.60 * n_rows) : int(0.80 * n_rows)]] = "val"
    splits[order_idx[int(0.80 * n_rows) :]] = "test"

    fieldnames = list(rows[0].keys()) + ["split"]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for idx, row in enumerate(rows):
            row["split"] = str(splits[idx])
            writer.writerow(row)

    cls_counts = {c: sum(1 for r in rows if r["priority"] == c) for c in classes}
    return {
        "name": "ticket_priority",
        "version": "v1",
        "source_type": "synthetic_experimental",
        "row_count": n_rows,
        "file_path": str(out_path.relative_to(ROOT_DIR)).replace("\\", "/"),
        "sha256_hash": _sha256_file(out_path),
        "schema": {
            "target": "priority",
            "classes": classes,
            "class_counts": cls_counts,
            "features": fieldnames[1:-2],
        },
        "notes": "Synthetic bilingual (EN/Hinglish/HI) ticket dataset with 6% realistic boundary noise.",
    }


def generate_sentiment_eval_dataset(out_path: Path) -> dict[str, object]:
    """Curated held-out bilingual evaluation set for sentiment, emotion & urgency (never trained on)."""
    samples = [
        # English - Negative / Frustration / Anger
        ("en-IN", "I have been waiting for my order for 5 days. Nobody is helping me.", "negative", "frustration", "high"),
        ("en-IN", "This is unacceptable! Money deducted twice and still no refund.", "negative", "anger", "high"),
        ("en-IN", "Terrible delivery service, my parcel came broken and torn.", "negative", "anger", "high"),
        ("en-IN", "My refund is delayed for over a week. Please solve this urgently.", "negative", "frustration", "high"),
        ("en-IN", "I am very disappointed with the battery life of this smartwatch.", "negative", "frustration", "medium"),
        ("en-IN", "Courier marked delivered without actually giving me the package.", "negative", "anger", "high"),
        ("en-IN", "Support promised a callback yesterday but nobody called back.", "negative", "frustration", "medium"),
        ("en-IN", "Worst shopping experience ever, I want to escalate to a manager.", "negative", "anger", "high"),
        ("en-IN", "The earbuds stopped working after just two days of normal use.", "negative", "frustration", "medium"),
        ("en-IN", "Still stuck in transit with zero tracking updates for three days.", "negative", "frustration", "medium"),
        # English - Neutral
        ("en-IN", "Please tell me the current status of order ORD-1001.", "neutral", "neutral", "low"),
        ("en-IN", "What is your return window for wireless audio products?", "neutral", "neutral", "low"),
        ("en-IN", "Can I change my delivery slot to tomorrow afternoon?", "neutral", "neutral", "low"),
        ("en-IN", "Where can I download the GST invoice for my last purchase?", "neutral", "neutral", "low"),
        ("en-IN", "Does SonicPods Pro include a 12-month manufacturer warranty?", "neutral", "neutral", "low"),
        ("en-IN", "Kindly confirm if cash on delivery is available in Noida.", "neutral", "neutral", "low"),
        ("en-IN", "When was my shipment picked up by BlueDart?", "neutral", "neutral", "low"),
        ("en-IN", "I need to update my delivery address before dispatch.", "neutral", "neutral", "medium"),
        ("en-IN", "Is expedited 24-hour shipping supported for prepaid orders?", "neutral", "neutral", "low"),
        ("en-IN", "Please share the tracking number for my order.", "neutral", "neutral", "low"),
        # English - Positive / Satisfaction
        ("en-IN", "Thank you so much! The delivery arrived early and works great.", "positive", "satisfaction", "low"),
        ("en-IN", "Amazing sound quality on SonicPods Pro, totally worth the price!", "positive", "satisfaction", "low"),
        ("en-IN", "Your support team resolved my refund issue within minutes. Great job!", "positive", "satisfaction", "low"),
        ("en-IN", "Love the build quality and fast charging. Very happy with ShopEase.", "positive", "satisfaction", "low"),
        ("en-IN", "Smooth return pickup and instant confirmation, really appreciate it.", "positive", "satisfaction", "low"),
        ("en-IN", "Packaging was super secure and the watch looks premium.", "positive", "satisfaction", "low"),
        ("en-IN", "Awesome customer care experience, will definitely order again.", "positive", "satisfaction", "low"),
        ("en-IN", "Very helpful assistant, solved my delivery question immediately.", "positive", "satisfaction", "low"),
        ("en-IN", "Fast shipping and crisp keyboard typing feel, five stars!", "positive", "satisfaction", "low"),
        ("en-IN", "Everything matched the description perfectly. Thanks a lot!", "positive", "satisfaction", "low"),
        # Hinglish - Negative / Neutral / Positive
        ("hi-IN", "Mera order 5 din se late hai aur koi madad nahi kar raha hai.", "negative", "frustration", "high"),
        ("hi-IN", "Bahut ghatiya service hai, toota hua product bhej diya aur refund nahi de rahe.", "negative", "anger", "high"),
        ("hi-IN", "Paise do baar kat gaye hain, turant manager se baat karao!", "negative", "anger", "high"),
        ("hi-IN", "Abhi tak tracking update nahi mila, bahut pareshaan ho chuka hoon.", "negative", "frustration", "medium"),
        ("hi-IN", "Return pickup koi karne nahi aaya kal se wait kar raha hoon.", "negative", "frustration", "high"),
        ("hi-IN", "Mera order ORD-1001 abhi kahan pahuncha hai?", "neutral", "neutral", "low"),
        ("hi-IN", "Is product par warranty aur return policy kitne din ki hai?", "neutral", "neutral", "low"),
        ("hi-IN", "Kal dopahar ke slot me delivery shift ho sakti hai kya?", "neutral", "neutral", "low"),
        ("hi-IN", "Invoice copy aur tracking ID bhej dijiye please.", "neutral", "neutral", "low"),
        ("hi-IN", "Kya COD order par bhi refund milta hai?", "neutral", "neutral", "low"),
        ("hi-IN", "Bahut badhiya quality hai, time se delivery mil gayi thank you!", "positive", "satisfaction", "low"),
        ("hi-IN", "Support team ne turant mera kaam kar diya, bahut accha laga.", "positive", "satisfaction", "low"),
        ("hi-IN", "Sound quality ekdum zabardast hai, paisa vasool product.", "positive", "satisfaction", "low"),
        ("hi-IN", "Packaging safe thi aur watch bilkul original mili.", "positive", "satisfaction", "low"),
        ("hi-IN", "Fast delivery ke liye shukriya, dobara zaroor order karunga.", "positive", "satisfaction", "low"),
        # Devanagari Hindi - Negative / Neutral / Positive
        ("hi-IN", "मेरा ऑर्डर पांच दिन से देरी से चल रहा है और कोई मदद नहीं कर रहा।", "negative", "frustration", "high"),
        ("hi-IN", "बहुत खराब सेवा है, मुझे टूटा हुआ सामान मिला और अभी तक रिफंड नहीं आया।", "negative", "anger", "high"),
        ("hi-IN", "मेरे खाते से दो बार पैसे कट गए हैं, तुरंत कार्रवाई करें।", "negative", "anger", "high"),
        ("hi-IN", "तीन दिन से ट्रैकिंग में कोई बदलाव नहीं है, मैं परेशान हूँ।", "negative", "frustration", "medium"),
        ("hi-IN", "मेरा ऑर्डर अभी कहाँ पहुँचा है?", "neutral", "neutral", "low"),
        ("hi-IN", "वापसी और रिफंड की पॉलिसी क्या है?", "neutral", "neutral", "low"),
        ("hi-IN", "क्या कल शाम तक डिलीवरी संभव है?", "neutral", "neutral", "low"),
        ("hi-IN", "इस उत्पाद की वारंटी अवधि कितनी है?", "neutral", "neutral", "low"),
        ("hi-IN", "बहुत अच्छी सेवा और समय पर डिलीवरी, धन्यवाद!", "positive", "satisfaction", "low"),
        ("hi-IN", "प्रोडक्ट की गुणवत्ता शानदार है, मुझे बहुत पसंद आया।", "positive", "satisfaction", "low"),
        ("hi-IN", "सहायता टीम ने मेरी समस्या तुरंत हल कर दी, बहुत बढ़िया अनुभव।", "positive", "satisfaction", "low"),
    ]

    fieldnames = ["sample_id", "language", "text", "sentiment", "emotion", "urgency"]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for idx, (lang, text, sent, emo, urg) in enumerate(samples, start=1):
            writer.writerow(
                {
                    "sample_id": f"SENT-{idx:03d}",
                    "language": lang,
                    "text": text,
                    "sentiment": sent,
                    "emotion": emo,
                    "urgency": urg,
                }
            )

    return {
        "name": "sentiment_eval",
        "version": "v1",
        "source_type": "curated_eval_only",
        "row_count": len(samples),
        "file_path": str(out_path.relative_to(ROOT_DIR)).replace("\\", "/"),
        "sha256_hash": _sha256_file(out_path),
        "schema": {
            "labels": ["sentiment", "emotion", "urgency"],
            "languages": {
                "en-IN": sum(1 for s in samples if s[0] == "en-IN"),
                "hi-IN": sum(1 for s in samples if s[0] == "hi-IN"),
            },
        },
        "notes": "Held-out English, Hinglish, and Devanagari Hindi evaluation benchmark (never used for training).",
    }


def generate_rag_eval_dataset(out_path: Path) -> dict[str, object]:
    """Expanded 28-case bilingual RAG evaluation dataset with gold docs & reference answers."""
    docs = [
        {
            "title": "Return and Refund Policy",
            "doc_type": "policy",
            "content_text": (
                "ShopEase accepts returns within 7 days of delivery for unused items in original packaging. "
                "Refunds are processed back to the original UPI or card payment method within 5 business days "
                "after pickup quality check. Refunds above Rs. 2000 require manager approval before payout."
            ),
        },
        {
            "title": "Express Shipping and Delay SLA",
            "doc_type": "shipping",
            "content_text": (
                "Standard shipping takes 3 to 5 business days across India. Expedited express dispatch within 24 hours "
                "is available only for prepaid metro pin codes before carrier pickup. Delays over 48 hours qualify "
                "for a priority courier support ticket and proactive callback."
            ),
        },
        {
            "title": "Hardware Warranty and Damaged Item Guide",
            "doc_type": "warranty",
            "content_text": (
                "Audio products such as SKU-7749 SonicPods Pro include a 12-month manufacturer hardware warranty. "
                "Smartwatches include a 1-year warranty covering display and charging defects, excluding physical cracks. "
                "For items arriving physically damaged or broken, upload a photo within 48 hours for free replacement."
            ),
        },
        {
            "title": "Order Cancellation Terms",
            "doc_type": "policy",
            "content_text": (
                "Orders can be cancelled free of charge before shipment dispatch. Once the courier picks up the parcel, "
                "cancellation is disabled; customers should refuse doorstep delivery or submit a return request after delivery."
            ),
        },
        {
            "title": "Payment Modes and Failed Transaction Policy",
            "doc_type": "faq",
            "content_text": (
                "ShopEase supports UPI, debit cards, credit cards, net banking, and Cash on Delivery (COD) for orders under Rs. 5000. "
                "If money is deducted twice or a transaction fails while pending, the bank auto-reverses it within 3 to 5 business days. "
                "COD refunds require a verified UPI ID or bank account."
            ),
        },
        {
            "title": "Escalation and Calling Hours Policy",
            "doc_type": "policy",
            "content_text": (
                "Automated outbound calls operate only between 09:00 and 21:00 IST respecting customer opt-out (DND) preferences. "
                "Critical payment disputes, fraud alerts, and repeated low-confidence queries are escalated immediately to human support specialists."
            ),
        },
    ]

    cases = [
        # Return & Refund (5)
        ("How many days do refunds take back to UPI?", "en-IN", ["Return and Refund Policy"], "5 business days original UPI or card payment method"),
        ("What is the return window for unused items?", "en-IN", ["Return and Refund Policy"], "7 days of delivery unused items original packaging"),
        ("paise wapas kitne din me aate hai?", "hi-IN", ["Return and Refund Policy"], "5 business days UPI card refund"),
        ("वापसी और रिफंड की पॉलिसी क्या है?", "hi-IN", ["Return and Refund Policy"], "7 days delivery refund 5 business days"),
        ("Which refunds need manager approval before payout?", "en-IN", ["Return and Refund Policy"], "above Rs. 2000 manager approval"),
        # Shipping & Delay SLA (5)
        ("How long does standard shipping take across India?", "en-IN", ["Express Shipping and Delay SLA"], "3 to 5 business days"),
        ("Can expedited express shipping happen after courier pickup?", "en-IN", ["Express Shipping and Delay SLA"], "only prepaid metro pin codes before carrier pickup"),
        ("What happens when delivery is delayed over 48 hours?", "en-IN", ["Express Shipping and Delay SLA"], "priority courier support ticket proactive callback"),
        ("kya jaldi express delivery COD par milegi?", "hi-IN", ["Express Shipping and Delay SLA"], "only prepaid metro pin codes"),
        ("डिलीवरी में देरी होने पर क्या होता है?", "hi-IN", ["Express Shipping and Delay SLA"], "48 hours priority support ticket"),
        # Warranty & Damage (5)
        ("SKU-7749 hardware warranty duration", "en-IN", ["Hardware Warranty and Damaged Item Guide"], "12-month manufacturer hardware warranty"),
        ("Does smartwatch warranty cover physical cracks?", "en-IN", ["Hardware Warranty and Damaged Item Guide"], "1-year warranty excluding physical cracks"),
        ("How quickly should I report a physically damaged item?", "en-IN", ["Hardware Warranty and Damaged Item Guide"], "upload photo within 48 hours free replacement"),
        ("toota saman mila hai replacement warranty kitni hai", "hi-IN", ["Hardware Warranty and Damaged Item Guide"], "48 hours free replacement 12-month warranty"),
        ("टूटे हुए प्रोडक्ट के लिए क्या करना होगा?", "hi-IN", ["Hardware Warranty and Damaged Item Guide"], "48 hours photo free replacement"),
        # Cancellation (4)
        ("When can I cancel my order free of charge?", "en-IN", ["Order Cancellation Terms"], "before shipment dispatch"),
        ("Can I cancel an order after courier pickup?", "en-IN", ["Order Cancellation Terms"], "cancellation disabled refuse doorstep delivery return request"),
        ("dispatch ke baad order radd ho sakta hai kya?", "hi-IN", ["Order Cancellation Terms"], "refuse doorstep delivery return request"),
        ("ऑर्डर कब रद्द किया जा सकता है?", "hi-IN", ["Order Cancellation Terms"], "before shipment dispatch"),
        # Payments & COD (5)
        ("What is the maximum order value for Cash on Delivery?", "en-IN", ["Payment Modes and Failed Transaction Policy"], "COD orders under Rs. 5000"),
        ("Money deducted twice on a failed transaction, how long for reversal?", "en-IN", ["Payment Modes and Failed Transaction Policy"], "auto-reverses 3 to 5 business days"),
        ("How are COD refunds paid back?", "en-IN", ["Payment Modes and Failed Transaction Policy"], "verified UPI ID or bank account"),
        ("COD order refund kis account me wapas aata hai?", "hi-IN", ["Payment Modes and Failed Transaction Policy"], "verified UPI ID or bank account"),
        ("दो बार पैसे कट गए तो रिफंड कब तक आएगा?", "hi-IN", ["Payment Modes and Failed Transaction Policy"], "3 to 5 business days auto-reverses"),
        # Calling hours & Escalation (4)
        ("What are the allowed outbound calling hours in IST?", "en-IN", ["Escalation and Calling Hours Policy"], "09:00 and 21:00 IST opt-out DND"),
        ("Which issues escalate immediately to human specialists?", "en-IN", ["Escalation and Calling Hours Policy"], "critical payment disputes fraud alerts low-confidence"),
        ("calling hours kya hai aur DND follow hota hai kya?", "hi-IN", ["Escalation and Calling Hours Policy"], "09:00 and 21:00 IST DND"),
        ("गंभीर पेमेंट विवाद होने पर कॉल किसे ट्रांसफर होती है?", "hi-IN", ["Escalation and Calling Hours Policy"], "human support specialists"),
    ]

    payload = {
        "dataset_version": "rag_eval_v2",
        "source_type": "curated_eval_only",
        "docs": docs,
        "cases": [
            {
                "case_id": f"RAG-{idx:03d}",
                "query": q,
                "language": lang,
                "relevant_titles": titles,
                "reference_answer": ref,
            }
            for idx, (q, lang, titles, ref) in enumerate(cases, start=1)
        ],
    }
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "name": "rag_eval",
        "version": "v2",
        "source_type": "curated_eval_only",
        "row_count": len(cases),
        "file_path": str(out_path.relative_to(ROOT_DIR)).replace("\\", "/"),
        "sha256_hash": _sha256_file(out_path),
        "schema": {
            "num_docs": len(docs),
            "num_cases": len(cases),
            "languages": {
                "en-IN": sum(1 for c in cases if c[1] == "en-IN"),
                "hi-IN": sum(1 for c in cases if c[1] == "hi-IN"),
            },
        },
        "notes": "Expanded 28-case bilingual RAG evaluation set (English, Hinglish, Devanagari Hindi).",
    }


def generate_all_datasets() -> dict[str, object]:
    """Generate all reproducible datasets and write SHA-256 manifest."""
    ensure_ml_dirs()
    manifest = {
        "churn_v1": generate_churn_dataset(DATASETS_DIR / "churn_v1.csv"),
        "ticket_priority_v1": generate_ticket_priority_dataset(DATASETS_DIR / "ticket_priority_v1.csv"),
        "sentiment_eval_v1": generate_sentiment_eval_dataset(DATASETS_DIR / "sentiment_eval_v1.csv"),
        "rag_eval_v2": generate_rag_eval_dataset(DATASETS_DIR / "rag_eval_v2.json"),
    }
    manifest_path = DATASETS_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    result = generate_all_datasets()
    print(json.dumps(result, indent=2, ensure_ascii=False))
