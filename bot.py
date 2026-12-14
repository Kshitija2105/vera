"""Vera bot: compose() plus the 5 HTTP endpoints. Stdlib only. Run: python bot.py"""
import json, os, re, sys, time, urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import RLock
from artifacts import artifact, fallback, insight, extra, NOUN
from conversation_handlers import ConversationState, respond

TABOO = ["guaranteed", "miracle", "100% safe", "best in city", "completely cure"]
CUSTOMER_KINDS = {"recall_due": "your next visit is due", "appointment_tomorrow": "a reminder about your appointment tomorrow",
    "customer_lapsed_soft": "it has been a while since your last visit", "customer_lapsed_hard": "we have missed you",
    "trial_followup": "following up on your trial", "chronic_refill_due": "your refill is coming up",
    "wedding_package_followup": "following up on your wedding prep"}

def human(x):
    return str(x).replace("_", " ")

def pct(x):
    return f"{abs(x) * 100:.0f}%"

def day(iso):
    try:
        d = datetime.fromisoformat(iso[:10]); return f"{d.day} {d:%b}"
    except (ValueError, TypeError):
        return str(iso)

def digest_item(cat, p, kind=None):
    if isinstance(p.get("top_item"), dict): return p["top_item"]
    ids = {p.get("top_item_id"), p.get("digest_item_id"), p.get("alert_id")} - {None}
    items = cat.get("digest", [])
    hit = next((i for i in items if i.get("id") in ids), None)
    return hit or next((i for i in reversed(items) if i.get("kind") == kind), None)

def merchant_message(cat, m, t):
    """Returns (why_now, offer_of_help, cta_type)."""
    k, p = t.get("kind", ""), t.get("payload", {})
    k = {"category_research_digest_release": "research_digest", "scheduled_recurring": "curious_ask_due"}.get(k, k)
    perf, peer = m.get("performance", {}), cat.get("peer_stats", {})
    agg = m.get("customer_aggregate", {})
    live = [o["title"] for o in m.get("offers", []) if o.get("status") == "active"]
    offer = live[0] if live else None
    loc = m.get("identity", {}).get("locality", "your area")
    stats = f"Last {perf.get('window_days', 30)} days: {perf.get('views', 0):,} views, {perf.get('calls', 0)} calls"
    ctr, pctr = perf.get("ctr"), peer.get("avg_ctr")
    if ctr and pctr:
        stats += f", CTR {ctr*100:.1f}% vs peer {pctr*100:.1f}%"
    use = f"a post around {offer}" if offer else "a Google post"

    if k in ("research_digest", "regulation_change", "cde_opportunity", "supply_alert"):
        it = digest_item(cat, p, {"research_digest": "research", "regulation_change": "compliance", "cde_opportunity": "cde", "supply_alert": "alert"}[k])
        if it:
            why = f"{it.get('title')} ({it.get('source', 'category digest')})."
            if k == "research_digest":
                if it.get("trial_n"): why += f" Trial size: {it['trial_n']:,}."
                if it.get("patient_segment") == "high_risk_adults" and agg.get("high_risk_adult_count"):
                    why += f" You have {agg['high_risk_adult_count']} high-risk adults on your roster."
                return why, "a 3-line summary plus a patient WhatsApp draft", "open_ended"
            if k == "regulation_change":
                why += " " + it.get("summary", "")
                return why, "a short audit checklist for your setup", "binary_yes_stop"
            if k == "cde_opportunity":
                why += f" {day(it.get('date'))}, {it.get('credits', p.get('credits'))} credits, {human(p.get('fee', it.get('actionable', '')))}."
                return why, "a reminder note with the details", "binary_yes_stop"
            why += f" Batches: {', '.join(p.get('affected_batches', []))}. Please check your shelf."
            return why, "a customer notice for anyone on this molecule", "binary_yes_stop"
    if k in ("perf_dip", "perf_spike", "seasonal_perf_dip"):
        metric = p.get("metric") or ("calls" if "calls_pct" in perf.get("delta_7d", {}) else "views")
        delta = p.get("delta_pct", perf.get("delta_7d", {}).get(f"{metric}_pct"))
        fits = delta is not None and not (k == "perf_dip" and delta > 0) and not (k == "perf_spike" and delta < 0)
        if fits:
            why = f"your {metric} are {'up' if delta >= 0 else 'down'} {pct(delta)} over 7 days. {stats}."
            if p.get("is_expected_seasonal"): why += f" This dip is expected for the season ({human(p.get('season_note', ''))})."
            if p.get("likely_driver"): why += f" Likely driver: {human(p['likely_driver'])}."
            return why, use + f" to {'keep' if delta >= 0 else 'win back'} interest from {NOUN.get(m.get('category_slug'), 'customers')}", "binary_yes_stop"
    if k == "renewal_due" and p.get("days_remaining") is not None:
        return f"your {p.get('plan', '')} plan ends in {p['days_remaining']} days (₹{p.get('renewal_amount', 0):,}). {stats}.", "a one-page summary of what the plan delivered", "binary_yes_stop"
    if k == "winback_eligible" and p.get("days_since_expiry"):
        return f"it has been {p['days_since_expiry']} days since your plan expired, and {p.get('lapsed_customers_added_since_expiry', 0)} customers have lapsed since.", "a win-back message for them", "binary_yes_stop"
    if k == "festival_upcoming" and p.get("festival"):
        early = " It is early, so this is for planning." if p.get("days_until", 0) > 60 else ""
        return f"{p['festival']} is on {day(p.get('date'))}, {p.get('days_until')} days away.{early}", f"a {p['festival']} plan" + (f" built on {offer}" if offer else ""), "binary_yes_stop"
    if k == "ipl_match_today" and p.get("match"):
        note = digest_item(cat, {"top_item_id": "d_2026W17_ipl_window"})
        why = f"{p['match']} at {p.get('venue')} on {day(p.get('match_time_iso'))}."
        if p.get("is_weeknight") is False:
            return why, "a delivery-focused match post", "binary_yes_stop"
        if note: why += f" Category note: {note.get('title')}."
        return why, f"a match-day post" + (f" for your {offer}" if offer else ""), "binary_yes_stop"
    if k == "review_theme_emerged" and p.get("theme"):
        return f"\"{human(p['theme'])}\" came up in {p.get('occurrences_30d')} reviews in 30 days. One said: \"{p.get('common_quote', '')}\".", "a calm public reply and a fix checklist", "binary_yes_stop"
    if k == "milestone_reached" and p.get("value_now"):
        return f"you are at {p['value_now']} {human(p['metric']).replace('count', '').strip()}s, just {p['milestone_value'] - p['value_now']} short of {p['milestone_value']}.", "a short review request you can forward to recent customers", "binary_yes_stop"
    if k == "competitor_opened" and p.get("competitor_name"):
        why = f"{p['competitor_name']} opened {p.get('distance_km')} km from you on {day(p.get('opened_date'))}, offering {p.get('their_offer')}."
        if offer: why += f" Yours is {offer}."
        if m.get("category_slug") == "dentists":
            risk = agg.get("high_risk_adult_count")
            if risk: why += f" Your {risk} high-risk adult patients need continuity of care more than a lower price."
            return why, "a patient-education post on your recall and preventive care approach", "binary_yes_stop"
        return why, "a post that leads with your strengths instead of a price cut", "binary_yes_stop"
    if k == "active_planning_intent" and p.get("intent_topic"):
        base = f" priced from your current {offer}" if offer else ""
        return f"picking up your plan for {human(p['intent_topic'])}.", f"a first draft{base}: what's included, timing and the announcement text", "binary_yes_stop"
    if k == "curious_ask_due":
        return f"quick question from {loc}: which service did customers ask for most this week?", "a Google post from your one-line answer", "open_ended"
    if k == "gbp_unverified":
        up = p.get("estimated_uplift_pct")
        why = "your Google profile is still unverified." + (f" Verifying is estimated to lift visibility by about {pct(up)}." if up else "")
        return why, "the verification steps (postcard or phone call)", "binary_yes_stop"
    if k == "category_seasonal" and p.get("trends"):
        tr = ", ".join(human(re.sub(r"_demand_([+-]\d+)", r" demand \1%", x)) for x in p["trends"])
        return f"seasonal shift: {tr}.", "a shelf and reorder checklist", "binary_yes_stop"
    if k == "dormant_with_vera":
        gap = p.get("days_since_last_merchant_message")
        return (f"it's been {gap} days since we spoke. " if gap else "a quick check-in. ") + stats + ".", use, "binary_yes_stop"
    if p.get("placeholder") or not p:
        return fallback(cat, m, t)
    it = digest_item(cat, p)
    facts = f"{it.get('title')} ({it.get('source', 'category digest')})" if it else ", ".join(
        f"{human(x)} {human(y)}" for x, y in p.items()
        if isinstance(y, (str, int, float)) and x not in ("category", "merchant_id", "placeholder") and not x.endswith("_id"))
    return f"heads up on {human(k)}{': ' + facts if facts else ''}. For you: {insight(cat, m)}.", use, "binary_yes_stop"

def customer_message(cat, m, t, c):
    k, p = t.get("kind", ""), t.get("payload", {})
    ci, lang = c.get("identity", {}), c.get("identity", {}).get("language_pref", "en")
    hi = lang.startswith("hi")
    name = m.get("identity", {}).get("name", "")
    reason = CUSTOMER_KINDS.get(k, "a quick update")
    if k == "chronic_refill_due" and m.get("category_slug") != "pharmacies":
        reason = "a follow-up may be due"  # trigger does not fit this category
    body = f"{'Namaste' if hi else 'Hi'} {ci.get('name', '')}, {name} here: {reason}."
    last = c.get("relationship", {}).get("last_visit")
    if last and k in ("recall_due", "customer_lapsed_soft", "customer_lapsed_hard"): body += f" Your last visit was on {day(last)}."
    if p.get("service_due"): body += f" Your {human(p['service_due'])} is due around {day(p.get('due_date'))}."
    if p.get("molecule_list") and m.get("category_slug") == "pharmacies":
        body += f" {', '.join(p['molecule_list'])} run out around {day(p.get('stock_runs_out_iso'))}."
        if p.get("delivery_address_saved"): body += " Your delivery address is saved."
    if p.get("wedding_date"): body += f" Wedding date on file: {day(p['wedding_date'])}."
    live = [o["title"] for o in m.get("offers", []) if o.get("status") == "active"]
    if live and k != "appointment_tomorrow": body += f" Current offer: {live[0]}."
    slots = p.get("available_slots") or p.get("next_session_options") or []
    if slots:
        # Format from ISO: the dataset's weekday labels do not always match the date.
        names = [f"{datetime.fromisoformat(s['iso']):%a %d %b, %I:%M %p}" for s in slots[:2]]
        body += " " + " ".join(f"Reply {i} for {n}." for i, n in enumerate(names, 1))
        body += " Ya apna time batayein." if hi else " Or tell us a time that suits you."
        return body, "multi_choice_slot"
    body += " Confirm karne ke liye YES reply karein, ya STOP." if hi else " Reply YES to confirm, or STOP to opt out."
    return body, "binary_yes_stop"

def llm_polish(draft, cat):
    """Optional rewrite. Rejected if it adds a number or taboo word, or fails."""
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key: return draft
    prompt = (f"Rewrite this WhatsApp message to be tighter and more natural. Tone: {cat.get('voice', {}).get('tone')}. "
              "Keep every fact, the language mix and the closing call to action. Add no facts. Return only the message.\n\n" + draft)
    req = urllib.request.Request("https://api.anthropic.com/v1/messages",
        data=json.dumps({"model": os.getenv("LLM_MODEL", "claude-sonnet-4-6"), "max_tokens": 500, "temperature": 0,
                         "messages": [{"role": "user", "content": prompt}]}).encode(),
        headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        out = json.load(urllib.request.urlopen(req, timeout=8))["content"][0]["text"].strip()
    except Exception:
        return draft
    nums = lambda s: set(re.findall(r"\d+", s))
    ok = out and nums(out) == nums(draft) and not any(w in out.lower() and w not in draft.lower() for w in TABOO)
    return out if ok else draft

_cache = {}

def compose(category: dict, merchant: dict, trigger: dict, customer: dict | None = None) -> dict:
    ck = json.dumps([category, merchant, trigger, customer], sort_keys=True)
    if ck in _cache: return dict(_cache[ck])
    ident = merchant.get("identity", {})
    if customer:
        body, cta = customer_message(category, merchant, trigger, customer)
        sender = "merchant_on_behalf"
    else:
        why, help_, cta = merchant_message(category, merchant, trigger)
        more = extra(category, merchant, trigger, digest_item(category, trigger.get("payload", {}), "seasonal" if trigger.get("kind") == "ipl_match_today" else None))
        if more: why = f"{why} {more}"
        owner = ident.get("owner_first_name")
        hello = (f"Dr. {owner.removeprefix('Dr. ')}" if merchant.get("category_slug") == "dentists" else f"Hi {owner.removeprefix('Dr. ')}") if owner else f"Hi {ident.get('name', '')} team"
        hi = "hi" in ident.get("languages", [])
        if cta == "open_ended":
            close = f"Bas reply karein. I'll prepare {help_}." if hi else f"Reply and I'll prepare {help_}."
        else:
            close = f"Want {help_}? Reply YES, main ready kar doongi, ya STOP." if hi else f"Want {help_}? Reply YES or STOP."
        body, sender = f"{hello}, {why} {close}", "vera"
    body = llm_polish(body, category)
    result = {"body": body, "cta": cta, "send_as": sender,
              "suppression_key": trigger.get("suppression_key") or f"{trigger.get('kind')}:{merchant.get('merchant_id')}",
              "rationale": f"{trigger.get('kind')} trigger (urgency {trigger.get('urgency')}) for {ident.get('name')}; uses only supplied context, with one next step."}
    _cache[ck] = result
    return dict(result)

def may_contact(customer):
    return bool(customer.get("consent", {}).get("scope")) and customer.get("preferences", {}).get("reminder_opt_in", True)

# ---------------- HTTP server ----------------
START, LOCK = time.time(), RLock()
CTX, CONVS, SENT, MERCHANTS = {}, {}, set(), {}

def get(scope, cid):
    return CTX.get((scope, cid), {}).get("payload")

def on_context(b):
    scope, cid, ver = b.get("scope"), b.get("context_id"), b.get("version")
    if scope not in ("category", "merchant", "customer", "trigger") or not cid or not isinstance(ver, int) or not isinstance(b.get("payload"), dict):
        return 400, {"accepted": False, "reason": "invalid_scope" if cid else "malformed", "details": "bad scope, id, version or payload"}
    cur = CTX.get((scope, cid))
    if cur and cur["version"] >= ver:
        return 409, {"accepted": False, "reason": "stale_version", "current_version": cur["version"]}
    CTX[(scope, cid)] = {"version": ver, "payload": b["payload"]}
    return 200, {"accepted": True, "ack_id": f"ack_{cid}_v{ver}", "stored_at": datetime.now(timezone.utc).isoformat()}

def on_tick(b):
    triggers = [(tid, get("trigger", tid)) for tid in b.get("available_triggers", [])]
    actions, used = [], set()
    for tid, t in sorted((x for x in triggers if x[1]), key=lambda x: -x[1].get("urgency", 1)):
        mid = t.get("merchant_id") or t.get("payload", {}).get("merchant_id")
        m, cid = get("merchant", mid), t.get("customer_id")
        cat = m and get("category", m.get("category_slug"))
        cust = get("customer", cid) if cid else None
        flags = MERCHANTS.setdefault((mid, cid), {})
        if not cat or mid in used or flags.get("opted_out") or MERCHANTS.get((mid, None), {}).get("opted_out") or (cid and (not cust or not may_contact(cust))):
            continue
        out = compose(cat, m, t, cust)
        key = (mid, cid, out["suppression_key"])
        if key in SENT: continue
        SENT.add(key); used.add(mid)
        conv = f"conv_{mid}_{tid}"
        CONVS[conv] = ConversationState(m, cust, t, [("bot", out["body"])], flags,
                                       artifact=artifact(cat, m, t, digest_item(cat, t.get("payload", {}))))
        actions.append({"conversation_id": conv, "merchant_id": mid, "customer_id": cid, "trigger_id": tid,
                        "template_name": f"vera_{t.get('kind')}_v1", "template_params": [m.get("identity", {}).get("name", ""), out["body"]], **out})
        if len(actions) == 20: break
    return 200, {"actions": actions}

def on_reply(b):
    cid, mid = b.get("conversation_id"), b.get("merchant_id")
    if cid not in CONVS:
        CONVS[cid] = ConversationState(get("merchant", mid) or {}, get("customer", b.get("customer_id")), {}, [], MERCHANTS.setdefault((mid, b.get("customer_id")), {}))
    return 200, respond(CONVS[cid], b.get("message", ""))

class Handler(BaseHTTPRequestHandler):
    def send(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        if self.path == "/v1/healthz":
            counts = {s: sum(k[0] == s for k in list(CTX)) for s in ("category", "merchant", "customer", "trigger")}
            return self.send(200, {"status": "ok", "uptime_seconds": int(time.time() - START), "contexts_loaded": counts})
        if self.path == "/v1/metadata":
            return self.send(200, {"team_name": os.getenv("TEAM_NAME", "CHANGE ME"), "team_members": [os.getenv("TEAM_MEMBER", "CHANGE ME")],
                "model": os.getenv("LLM_MODEL", "claude-sonnet-4-6") if os.getenv("ANTHROPIC_API_KEY") else "rule-based",
                "approach": "grounded per-trigger composer with optional validated LLM rewrite",
                "contact_email": os.getenv("CONTACT_EMAIL", "CHANGE ME"), "version": "1.0.0", "submitted_at": "2026-12-14T00:00:00Z"})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if self.path == "/v1/teardown":
                with LOCK:
                    for store in (CTX, CONVS, SENT, MERCHANTS, _cache): store.clear()
                return self.send(200, {"ok": True})
            fn = {"/v1/context": on_context, "/v1/tick": on_tick, "/v1/reply": on_reply}.get(self.path)
            if not fn: return self.send(404, {"error": "not found"})
            with LOCK: code, out = fn(body)
            self.send(code, out)
        except Exception as e:
            print("error:", repr(e), file=sys.stderr)
            self.send(400, {"accepted": False, "reason": "malformed", "details": type(e).__name__})

if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", 8080))), Handler).serve_forever()
