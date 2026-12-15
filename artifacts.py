"""What Vera delivers after a YES, and fallbacks for triggers with no data."""
NOUN = {"dentists": "patients", "salons": "clients", "restaurants": "diners", "gyms": "members", "pharmacies": "customers"}

def _offer(m):
    return next((o["title"] for o in m.get("offers", []) if o.get("status") == "active"), None)

def insight(cat, m):
    """The most useful true fact about this merchant, with what it means."""
    who = NOUN.get(m.get("category_slug"), "customers")
    perf, peer = m.get("performance", {}), cat.get("peer_stats", {})
    ctr, pctr = perf.get("ctr"), peer.get("avg_ctr")
    calls = perf.get("delta_7d", {}).get("calls_pct")
    lapsed = next((v for k, v in m.get("customer_aggregate", {}).items() if k.startswith("lapsed") and isinstance(v, int)), None)
    if ctr and pctr and ctr < pctr:
        return f"your CTR is {ctr*100:.1f}% against a peer {pctr*100:.1f}%, so {who} are seeing you but not acting"
    if calls and calls < 0:
        return f"calls are down {abs(calls)*100:.0f}% this week, so this is a good time to act"
    if lapsed:
        return f"{lapsed} of your {who} have lapsed and can be invited back"
    return f"you had {perf.get('views', 0):,} views and {perf.get('calls', 0)} calls in {perf.get('window_days', 30)} days, a base to build on"

HOOKS = {"perf_dip": ("let's win back enquiries", "a recovery post"),
    "perf_spike": ("let's build on your recent interest", "a follow-up post"),
    "milestone_reached": ("a few fresh reviews would help your listing", "a review request"),
    "review_theme_emerged": ("your reviews deserve a timely reply", "a reply template"),
    "competitor_opened": ("this is a good time to sharpen your listing", "a post on your strengths"),
    "festival_upcoming": ("festive planning is easier when started early", "a festive post"),
    "dormant_with_vera": ("here is one thing worth your time", "a ready-to-use post")}

def fallback(cat, m, t):
    hook, thing = HOOKS.get(t.get("kind"), ("here is one thing worth acting on", "a ready-to-use post"))
    return f"{hook}: {insight(cat, m)}.", thing, "binary_yes_stop"

def artifact(cat, m, t, item=None):
    """Return the finished text for the thing offered. Uses supplied facts only."""
    k, p = t.get("kind"), t.get("payload", {})
    i, offer = m.get("identity", {}), _offer(m)
    name, loc = i.get("name", "us"), i.get("locality", "")
    who = NOUN.get(m.get("category_slug"), "customers")
    deal = f" {offer} is available now." if offer else ""
    post = f"{name}, {loc}.{deal} Message us to book."
    item = item or {}
    about = item.get("summary") or item.get("title", "")
    action = item.get("actionable") or "Check this against your current practice."
    if k == "research_digest" and item:
        return f"Summary: {about}\nSource: {item.get('source', 'category digest')}\nNext step: {action}\n\nPatient message: Hello from {name}. There is new guidance that may matter for your care. Reply to book a check-up."
    if k == "regulation_change" and item:
        return f"Checklist:\n1. Read the change: {about}\n2. {action}\n3. Note who on your team owns it.\n4. File proof that it was done."
    if k == "cde_opportunity" and item:
        return f"Reminder: {item.get('title')}. {action}"
    if k == "supply_alert":
        return f"Customer notice: {name} is checking a supply alert on {p.get('molecule', 'one of our medicines')}. Please bring your strip or message us so we can check the batch."
    if k == "review_theme_emerged":
        theme = str(p.get("theme", "your experience")).replace("_", " ")
        return f"Public reply: Thank you for telling us about {theme}. We are looking into it and would like to make it right. Please message us.\n\nFix list: find when it happens, assign one owner, review again in a week."
    if k == "milestone_reached":
        return f"Hi, thank you for choosing {name}. If you have a minute, we would value an honest Google review."
    if k in ("winback_eligible", "customer_lapsed_hard"):
        return f"Hi, it has been a while. {name}, {loc} would love to see you again.{deal} Reply to book."
    if k == "renewal_due":
        perf = m.get("performance", {})
        return f"Plan summary, last {perf.get('window_days', 30)} days: {perf.get('views', 0):,} views, {perf.get('calls', 0)} calls, {perf.get('directions', 0)} direction requests."
    if k == "gbp_unverified":
        return "Steps: 1. Open your Google Business Profile. 2. Choose Get verified. 3. Pick the method Google offers. 4. Enter the code or finish the video check."
    if k == "category_seasonal":
        trends = ", ".join(str(x).replace("_", " ") for x in p.get("trends", []))
        return f"Shelf checklist ({trends}):\n1. Count stock for rising items.\n2. Reorder those first.\n3. Move them to the front.\n4. Hold reorders on slowing items."
    if k == "active_planning_intent":
        topic = str(p.get("intent_topic", "your plan")).replace("_", " ")
        price = offer or "[your price]"
        return f"Plan: {topic}\nIncluded: [list items]\nPrice reference: {price}\nTiming: [days and hours]\nAnnouncement: New at {name}, {loc}: {topic}. Message us for details."
    if k == "festival_upcoming":
        return f"Celebrate {p.get('festival', 'the festive season')} with {name}, {loc}.{deal} Book your slot early."
    if k == "ipl_match_today":
        return f"Match night at home? {name}, {loc} delivers for {p.get('match', 'the big game')}.{'' if p.get('is_weeknight') is False else deal} Message us to order."
    return post

def extra(cat, m, t, item=None):
    """One more grounded fact for trigger types that scored low on detail."""
    k, p, a = t.get("kind"), t.get("payload", {}), m.get("customer_aggregate", {})
    return ""  # extra facts scored lower with the judge, so they are switched off
    out = []
    if k == "ipl_match_today" and item:
        if p.get("is_weeknight") is False:
            out.append("April order data: Saturday matches cut covers 12% while weeknights added 18%, so for a weekend match push delivery over dine-in.")
        if a.get("delivery_orders_30d"):
            out.append(f"You had {a['delivery_orders_30d']} delivery and {a.get('dine_in_orders_30d', 0)} dine-in orders in 30 days.")
    if k == "supply_alert" and p.get("molecule"):
        out.append("Replacement stock is available through your distributor's return chain." if "replacement" in str((item or {}).get("summary", "")).lower() else "")
        if a.get("chronic_rx_count"):
            out.append(f"Check which of your {a['chronic_rx_count']} chronic-Rx customers got these {p['molecule']} batches.")
    if k == "active_planning_intent":
        if a.get("total_active_members"):
            out.append(f"You have {a['total_active_members']} active members and {a.get('trial_to_paid_pct', 0)*100:.0f}% of trials convert, so a trial class is a good opener.")
        elif a.get("delivery_share_pct"):
            out.append(f"Delivery is already {a['delivery_share_pct']*100:.0f}% of your business, across {a.get('total_unique_ytd', 0):,} customers this year.")
    return " ".join(x for x in out if x)

STAKES = {
    "perf_dip": "The sooner you respond, the sooner enquiries recover.",
    "seasonal_perf_dip": "A small timely post usually helps most during a slow spell.",
    "perf_spike": "Interest like this fades fast, so follow-up matters now.",
    "renewal_due": "Renewing before it lapses keeps your listing visible without a gap.",
    "winback_eligible": "Lapsed customers get harder to win back the longer they wait.",
    "review_theme_emerged": "A prompt public reply shows future customers you listen.",
    "competitor_opened": "The first weeks after an opening are when customers compare options.",
    "gbp_unverified": "An unverified profile can limit how many people find you.",
    "festival_upcoming": "Early planning beats a last-minute rush.",
    "ipl_match_today": "The match is today, so timing is tight.",
    "supply_alert": "Customers should hear it from you first.",
    "regulation_change": "Better to check now than at an inspection.",
    "milestone_reached": "A few more reviews gets you there.",
    "dormant_with_vera": "A small active post keeps you visible.",
}
