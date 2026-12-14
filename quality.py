"""
Quality validation and scoring engine for Instagram Hindi content autoposter.
Ensures every selected quote meets strict standards for:
- Devanagari character integrity
- Readability and balanced typography
- Absence of duplicates, offensive terms, and fabricated attributions
- Theme variety and poetic cadence
"""
import re

BLOCKED_WORDS = {
    "गाली", "नफ़रत", "धोखा", "घमंड", "कमीना", "अपमान", "लाश", "मौत",
    "gaali", "nafrat", "dhokha", "ghamand", "kamina", "apmaan", "laash"
}

SHAYARI_TAGS = {"jaun elia", "mirza ghalib"}

def get_quote_category(item):
    """Returns normalized content category ('shayari' or 'motivation')."""
    if not isinstance(item, dict):
        return "motivation"
    cat = (item.get("category") or "").strip().lower()
    if cat in ("shayari", "motivation"):
        return cat
    tag = (item.get("tag") or "").strip().lower()
    if tag in SHAYARI_TAGS or "ghalib" in tag or "jaun" in tag:
        return "shayari"
    return "motivation"

HIGH_IMPACT_KEYWORDS = {
    "मंज़िल", "हौसला", "मेहनत", "सब्र", "वक़्त", "क़िस्मत", "तक़दीर",
    "जीत", "इतिहास", "रास्ता", "पहचान", "सफलता", "अनुशासन", "विश्वास", "सपना",
    "उम्मीद", "शुरुआत", "हिम्मत", "इंसान", "लक्ष्य", "संघर्ष", "ज़िंदगी",
    "इश्क़", "इश्क", "मोहब्बत", "दर्द", "दिल", "ख़्वाब", "ख्वाब", "जिंदगी",
    "दुनिया", "तमन्ना", "आरज़ू", "याद", "ख़ामोशी", "खामोशी", "बात", "दीवाना",
    "सफ़र", "साक़ी", "साकी", "ख़ुदा", "खुदा", "असर", "ग़म", "गम", "हसरत",
    "आँखें", "चेहरा", "शायरी", "नज़र", "जहाँ", "ग़ालिब", "जौन", "ज़ख़्म", "वफ़ा",
    "dil", "ishq", "dard", "mohabbat", "khwab", "khwaab", "zindagi", "duniya",
    "tamanna", "aarzoo", "yaad", "khamoshi", "ghalib", "jaun", "elia", "zakhm",
    "wafa", "manzil", "hausla", "sabr", "waqt", "kismat", "taqdeer", "saqi",
    "khuda", "asar", "gham", "hasrat", "aankhein", "chehra", "shayari", "nazar",
    "jahaan", "raat", "armaan", "junoon", "baat", "hum", "tum", "sukoon",
    "mehnat", "kamyabi", "safalta", "himmat", "lakshya", "sapna", "sapne",
    "yakeen", "bharosa", "iraada", "koshish", "jeet", "jeetna", "safar", "soch",
    "udaan", "shuruat", "discipline", "raasta", "pehchaan", "umeed", "ummeed"
}

def validate_quote(q):
    """
    Validates structural and content requirements of a quote.
    Returns (is_valid: bool, message: str)
    """
    if not isinstance(q, dict):
        return False, "Quote is not a dictionary"
    
    qid = q.get("id")
    tag = q.get("tag", "").strip()
    lines = q.get("lines", [])

    if qid is None or not isinstance(qid, int):
        return False, f"Invalid quote id: {qid}"
    
    if not tag or len(tag) < 2 or len(tag) > 30:
        return False, f"Invalid tag '{tag}' in quote {qid}"

    raw_cat = q.get("category")
    if raw_cat is not None and raw_cat not in ("shayari", "motivation"):
        return False, f"Invalid category '{raw_cat}' in quote {qid}"
    
    if not isinstance(lines, list) or len(lines) < 2 or len(lines) > 7:
        return False, f"Quote {qid} must have 2 to 7 lines, found {len(lines)}"

    full_text = " ".join(lines)

    # Check for Unicode corruption (e.g. '?', replacement characters, or empty lines)
    if "\ufffd" in full_text or "??" in full_text:
        return False, f"Quote {qid} contains corrupted Unicode characters"
    
    # Check for fake author attributions (e.g. '— गालिब', '- APJ Abdul Kalam')
    if any(re.search(r"[-—~]\s*[\w\s]+$", line) for line in lines):
        return False, f"Quote {qid} appears to contain an author attribution, must be original"

    for i, line in enumerate(lines):
        line = line.strip()
        if not line:
            return False, f"Line {i+1} in quote {qid} is empty"
        if len(line) < 6:
            return False, f"Line {i+1} in quote {qid} is too short ({len(line)} chars)"
        if len(line) > 60:
            return False, f"Line {i+1} in quote {qid} is too long ({len(line)} chars) - exceeds safe typography width"
        
        # Check Devanagari or Latin presence
        has_text = any(0x0900 <= ord(c) <= 0x097F or ('a' <= c.lower() <= 'z') for c in line)
        if not has_text:
            return False, f"Line {i+1} in quote {qid} does not contain valid text characters"

        # Check blocklist using whole-word matching
        words = set(re.findall(r"[a-zA-Z\u0900-\u097F]+", line.lower()))
        for bw in BLOCKED_WORDS:
            if bw in words:
                return False, f"Quote {qid} contains restricted keyword: {bw}"

    return True, "Valid"

def score_candidate(q, history):
    """
    Calculates a quality score (0 - 100) for a candidate quote:
    - Line length balance (0-20)
    - Theme / tag freshness against recent history (0-25)
    - Rhyme / poetic cadence (0-20)
    - Emotional impact keywords (0-20)
    - Readability word count (0-15)
    """
    lines = q.get("lines", [])
    tag = q.get("tag", "").strip()
    
    lengths = [len(l.strip()) for l in lines]
    avg_len = sum(lengths) / len(lengths)
    variance = sum((l - avg_len) ** 2 for l in lengths) / len(lengths)
    
    # 1. Line Balance Score (0-20): lower variance = more symmetric typography
    balance_score = max(0.0, 20.0 - (variance * 0.5))

    # 2. Tag Freshness Score (0-25): compare against recent published posts in the same category
    # This ensures Shayari days alternate Mirza Ghalib <-> Jaun Elia and Motivation days rotate themes cleanly.
    q_cat = get_quote_category(q)
    same_cat_tags = [
        h.get("tag") for h in history
        if h.get("status") == "published" and h.get("tag") and get_quote_category(h) == q_cat
    ][-10:]
    if not same_cat_tags:
        freshness_score = 25.0
    elif tag == same_cat_tags[-1]:
        freshness_score = 4.0  # posted in previous slot of this category
    elif tag in same_cat_tags[-3:]:
        freshness_score = 15.0
    elif tag in same_cat_tags:
        freshness_score = 20.0
    else:
        freshness_score = 25.0 # fresh theme

    # 3. Rhyme / Cadence Score (0-20)
    # Check end of paired couplets (lines 1/2, 2/4, or 4/6)
    rhyme_score = 14.0
    if len(lines) >= 4:
        end2 = lines[1].strip(" ,।!.-")[-3:]
        end4 = lines[3].strip(" ,।!.-")[-3:]
        end_last = lines[-1].strip(" ,।!.-")[-3:]
        if (end2 and end4 and (end2 == end4 or end2[-2:] == end4[-2:])) or (end4 and end_last and end4[-2:] == end_last[-2:]):
            rhyme_score = 20.0
        else:
            rhyme_score = 17.0
    elif len(lines) == 2:
        end1 = lines[0].strip(" ,।!.-")[-3:]
        end2 = lines[1].strip(" ,।!.-")[-3:]
        if end1 and end2 and (end1 == end2 or end1[-2:] == end2[-2:]):
            rhyme_score = 20.0
        else:
            rhyme_score = 16.0  # Standard classical Urdu sher cadence

    # 4. High Impact Keywords (0-20)
    full_text = " ".join(lines).lower()
    keyword_hits = sum(1 for kw in HIGH_IMPACT_KEYWORDS if kw in full_text)
    keyword_score = min(20.0, max(8.0, keyword_hits * 7.0))

    # 5. Readability / Word count (0-15) - calibrated for 4 to 7 line multi-line reels
    word_count = len(full_text.split())
    if 18 <= word_count <= 65:
        readability_score = 15.0
    elif 10 <= word_count <= 78:
        readability_score = 11.0
    else:
        readability_score = 7.0

    total_score = balance_score + freshness_score + rhyme_score + keyword_score + readability_score
    return round(total_score, 2)

def is_duplicate_or_too_similar(candidate, published_quotes):
    """
    Checks if a candidate quote is an exact duplicate, shares lines,
    or has excessive vocabulary overlap with any already published quote.
    Returns (is_duplicate: bool, reason: str)
    """
    cand_lines = candidate.get("lines", [])
    if not cand_lines:
        return True, "Candidate has no lines"

    def clean_str(s):
        return re.sub(r"[\s\.,।!?'\"—\-]+", "", s)

    cand_norm_full = clean_str(" ".join(cand_lines))
    cand_norm_lines = {clean_str(l) for l in cand_lines if clean_str(l)}
    cand_words = set(re.findall(r"[a-zA-Z\u0900-\u097F]+", " ".join(cand_lines).lower()))

    for pub in published_quotes:
        pub_lines = pub.get("lines", [])
        if not pub_lines:
            continue
        pub_id = pub.get("id")

        # 1. Full text normalized match
        pub_norm_full = clean_str(" ".join(pub_lines)).lower()
        if cand_norm_full.lower() == pub_norm_full:
            return True, f"Exact normalized full text matches published quote {pub_id}"

        # 2. Shared lines check (reject if any line matches)
        pub_norm_lines = {clean_str(l).lower() for l in pub_lines if clean_str(l)}
        shared_lines = {l.lower() for l in cand_norm_lines}.intersection(pub_norm_lines)
        if len(shared_lines) >= 1:
            return True, f"Shares {len(shared_lines)} line(s) with published quote {pub_id}"

        # 3. Vocabulary overlap (Jaccard similarity >= 60%)
        pub_words = set(re.findall(r"[a-zA-Z\u0900-\u097F]+", " ".join(pub_lines).lower()))
        if cand_words and pub_words:
            overlap = len(cand_words.intersection(pub_words))
            union = len(cand_words.union(pub_words))
            similarity = overlap / union if union > 0 else 0
            if similarity >= 0.60:
                return True, f"High vocabulary overlap ({similarity:.1%}) with published quote {pub_id}"

    return False, "Unique"

def select_best_candidate(quotes, history):
    """
    Selects the highest quality valid candidate that has not been posted yet,
    alternating daily between 'shayari' and 'motivation' categories, and
    ensuring zero content duplication with published history.
    Returns (selected_quote, score, total_valid_unposted_count)
    """
    pub_entries = [h for h in history if h.get("status") == "published"]
    used_ids = {h.get("id") for h in pub_entries}
    quotes_by_id = {q.get("id"): q for q in quotes if isinstance(q, dict) and "id" in q}
    published_quotes = [quotes_by_id[qid] for qid in used_ids if qid in quotes_by_id]
    
    unposted = [q for q in quotes if q.get("id") not in used_ids]
    
    if not unposted:
        return None, 0.0, 0
    
    valid_unposted = []
    for q in unposted:
        is_valid, reason = validate_quote(q)
        if not is_valid:
            continue
        
        # Deduplication safeguard: block quotes that duplicate or share lines with published history
        is_dup, dup_reason = is_duplicate_or_too_similar(q, published_quotes)
        if is_dup:
            continue

        valid_unposted.append(q)

    if not valid_unposted:
        return None, 0.0, 0

    # Strict daily alternation: Shayari <-> Motivation
    target_category = None
    if pub_entries:
        last_pub = pub_entries[-1]
        last_cat = get_quote_category(last_pub)
        target_category = "motivation" if last_cat == "shayari" else "shayari"

    target_pool = [q for q in valid_unposted if get_quote_category(q) == target_category] if target_category else valid_unposted
    if not target_pool:
        target_pool = valid_unposted

    scored_candidates = [(score_candidate(q, history), q) for q in target_pool]
    scored_candidates.sort(key=lambda x: x[0], reverse=True)
    best_score, best_quote = scored_candidates[0]
    return best_quote, best_score, len(valid_unposted)

